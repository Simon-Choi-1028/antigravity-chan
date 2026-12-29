"""Render crisp anti-aliased Fubuki Live2D WebGL thumbnails, tray icon, and Windows .ico."""
from __future__ import annotations

import base64
import http.server
import io
import json
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
WEB_DIR = APP_DIR / "web"
MODELS_DIR = ROOT / "models"


class _StaticHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def translate_path(self, path: str) -> str:
        clean = urllib.parse.unquote(urllib.parse.urlparse(path).path)
        if clean in ("/", "/index.html"):
            return str(WEB_DIR / "index.html")
        if clean in ("/live2d_ctrl.js", "/fubuki_voice.js", "/toon3d.js", "/vrm3d.js", "/mmd3d.js", "/pixel_rig.js", "/sd_rig.js", "/facial_filter.js"):
            return str(WEB_DIR / clean.lstrip("/"))
        if clean.startswith("/vendor/"):
            return str(WEB_DIR / clean.lstrip("/"))
        if clean.startswith("/models/"):
            return str(MODELS_DIR / clean[len("/models/"):])
        return str(WEB_DIR / "__missing__")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_POST(self) -> None:
        ln = int(self.headers.get("Content-Length", "0") or 0)
        if ln > 0:
            self.rfile.read(ln)
        raw = b'{"ok":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        clean = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if clean == "/api/models":
            raw = (MODELS_DIR / "registry.json").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if clean.endswith(".mp3"):
            self.send_error(404)
            return
        super().do_GET()


class _CDP:
    def __init__(self, ws_url: str) -> None:
        u = urllib.parse.urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=60)
        import os
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {u.path} HTTP/1.1\r\n"
            f"Host: {u.hostname}:{u.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.extra = buf.split(b"\r\n\r\n", 1)[1]
        self._id = 0

    def _recv_exact(self, n: int) -> bytes:
        while len(self.extra) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError("CDP socket closed")
            self.extra += chunk
        out = self.extra[:n]
        self.extra = self.extra[n:]
        return out

    def _send(self, payload: dict) -> None:
        import os
        raw = json.dumps(payload).encode("utf-8")
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        ln = len(raw)
        if ln < 126:
            hdr.append(0x80 | ln)
        elif ln < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", ln))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", ln))
        hdr.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(raw))
        self.sock.sendall(bytes(hdr) + masked)

    def _recv_msg(self) -> str:
        chunks = []
        while True:
            b0, b1 = self._recv_exact(2)
            op = b0 & 0x0F
            ln = b1 & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", self._recv_exact(8))[0]
            data = self._recv_exact(ln)
            if op == 8:
                raise EOFError("CDP closed")
            if op in (9, 10):
                continue
            chunks.append(data)
            if b0 & 0x80:
                return b"".join(chunks).decode("utf-8")

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        cid = self._id
        self._send({"id": cid, "method": method, "params": params or {}})
        while True:
            obj = json.loads(self._recv_msg())
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(obj["error"])
                return obj.get("result", {})

    def eval_js(self, expr: str, await_promise: bool = False):
        res = self.call("Runtime.evaluate", {"expression": expr, "awaitPromise": await_promise, "returnByValue": True})
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS error: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def _crop_to_thumb(im: Image.Image, tw: int = 320, th: int = 200) -> Image.Image:
    im = im.convert("RGBA")
    bbox = im.getbbox()
    if not bbox:
        return Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    l, t, r, b = bbox
    # Trim bottom slightly if there are tiny antialiased bottom artifacts from scissor line
    crop = im.crop((l, t, r, b))
    cw, ch = crop.size
    pad_top = int(ch * 0.03)
    pad_side = int(cw * 0.04)
    sc = min((tw - 2 * 10) / max(1, cw + pad_side), (th - 8) / max(1, ch + pad_top))
    nw = max(1, int(round(cw * sc)))
    nh = max(1, int(round(ch * sc)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    ox = (tw - nw) // 2
    oy = th - nh
    out.alpha_composite(resized, (ox, oy))
    return out


def _crop_to_icon(im: Image.Image, size: int = 256) -> Image.Image:
    im = im.convert("RGBA")
    bbox = im.getbbox()
    if not bbox:
        return Image.new("RGBA", (size, size), (0, 0, 0, 0))
    l, t, r, b = bbox
    bw, bh = r - l, b - t
    # Focus square tightly around face + fox ears (upper 78% of rendered bust)
    sq = int(round(max(bw * 0.96, bh * 0.80)))
    cx = (l + r) / 2.0
    cy = t + sq * 0.49
    x0 = max(0, int(round(cx - sq / 2.0)))
    y0 = max(0, int(round(cy - sq / 2.0)))
    x1 = min(im.width, x0 + sq)
    y1 = min(im.height, y0 + sq)
    # Pad onto square canvas so face never distorts if near frame border
    canvas = Image.new("RGBA", (sq, sq), (0, 0, 0, 0))
    sub = im.crop((x0, y0, x1, y1))
    px = int(round((sq - sub.width) / 2.0))
    py = int(round(sq - sub.height)) if y0 == 0 else int(round((sq - sub.height) / 2.0))
    canvas.alpha_composite(sub, (px, max(0, py)))
    # Add gentle circular/rounded sky-cyan glow badge backing so dark & light taskbars both pop!
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    from PIL import ImageDraw
    draw = ImageDraw.Draw(bg)
    draw.rounded_rectangle((6, 6, size - 6, size - 6), radius=54, fill=(15, 23, 42, 240), outline=(56, 189, 248, 255), width=8)
    face_sz = int(size * 0.90)
    face = canvas.resize((face_sz, face_sz), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle((10, 10, size - 10, size - 10), radius=50, fill=255)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.alpha_composite(face, ((size - face_sz) // 2, size - face_sz - 6))
    clipped_face = Image.composite(layer, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask)
    bg.alpha_composite(clipped_face)
    return bg


def main() -> int:
    reg = json.loads((MODELS_DIR / "registry.json").read_text(encoding="utf-8"))
    models = reg["models"]

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StaticHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    tmp_prof = tempfile.mkdtemp(prefix="ag_icons_")
    proc = subprocess.Popen(
        [
            "google-chrome",
            "--headless=new",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--enable-webgl",
            "--ignore-gpu-blocklist",
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--window-size=640,560",
            "--remote-debugging-port=0",
            f"--user-data-dir={tmp_prof}",
            f"http://127.0.0.1:{port}/index.html",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    ws = None
    try:
        dt_port = None
        deadline = time.time() + 15
        while time.time() < deadline:
            pf = Path(tmp_prof) / "DevToolsActivePort"
            if pf.exists():
                lines = pf.read_text().splitlines()
                if lines:
                    dt_port = int(lines[0])
                    break
            time.sleep(0.1)
        if dt_port is None:
            raise RuntimeError("DevToolsActivePort missing")
        targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dt_port}/json/list", timeout=5).read())
        page = next(t for t in targets if t.get("type") == "page")
        ws = _CDP(page["webSocketDebuggerUrl"])
        ws.call("Runtime.enable")
        ws.call("Emulation.setDeviceMetricsOverride", {"width": 640, "height": 560, "deviceScaleFactor": 2, "mobile": False})
        for _ in range(80):
            if ws.eval_js("Boolean(window.__MASCOT_READY__)"):
                break
            time.sleep(0.15)
        else:
            raise RuntimeError("index.html did not become ready")

        raw_renders: dict[str, Image.Image] = {}
        for m in models:
            mid = m["id"]
            payload = {
                "model": m,
                "mood": "happy",
                "motion": "taskbar_bust_lean",
                "framing_mode": "bust",
                "bubble_side": "left",
                "anchor": "bottom",
                "greeting": "",
                "summary": "",
                "duration_ms": 0,
                "play_voice": False,
            }
            ws.eval_js(f"window.showMascot({json.dumps(payload)})", await_promise=True)
            time.sleep(0.45)
            data_url = ws.eval_js(
                """(() => {
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    l.clipBottomCssPx = 0;
                    l.setPointer(0, -0.05);
                    for (let i = 0; i < 16; i++) l._flushModelUpdate(l.currentModel, 16);
                    l.app.renderer.render(l.app.stage);
                    return document.getElementById('live2d-canvas').toDataURL('image/png');
                })()"""
            )
            im = Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1]))).convert("RGBA")
            raw_renders[mid] = im
            thumb = _crop_to_thumb(im, 320, 200)
            out_thumb = MODELS_DIR / mid / "thumb.png"
            thumb.save(out_thumb, optimize=True)
            print(f"[OK] Saved {out_thumb} ({thumb.size}, {im.size} source)")

        # Build crisp tray icon + multi-size Windows app icon from base Shirakami Fubuki
        icon_im = _crop_to_icon(raw_renders["fubuki-live2d"], 256)
        icon_png = MODELS_DIR / "fubuki-live2d" / "icon.png"
        icon_im.save(icon_png, optimize=True)
        print(f"[OK] Saved {icon_png}")

        ico_path = ROOT / "installer" / "app_icon.ico"
        icon_im.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        print(f"[OK] Saved {ico_path}")
        return 0
    finally:
        if ws is not None:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp_prof, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
