"""
6-View Clay/Textured Turnaround, Expression QA, Joint Telemetry & Blind A/B Harness.

Implements the objective QA workflow from the AI character production guide:
  1. 6-view turnaround contact sheets (Front, 3/4-L, Left, Back, Right, 3/4-R) in both
     matte grey CLAY mode (honest silhouette audit) and textured anime cel-shaded mode.
  2. Close-up facial expression & motion QA strip (Normal, Blink, Smile+Blush, AA, OU, Dance).
  3. Joint trajectory, clavicle lift, foot-contact grounding error & jerk telemetry JSON.
  4. Blind randomized A/B comparison generator (`blind_ab_sheet.png` + `answer_key.json`)
     so model iterations are judged without filename/version bias.

Examples:
  python tools/qa_6view_ab.py --model antigravity-3d --out-dir /tmp/qa_out
  python tools/qa_6view_ab.py --blind-ab old_turnaround.png new_turnaround.png --out-dir /tmp/ab_out
"""
from __future__ import annotations

import argparse
import base64
import http.server
import io
import json
import math
import os
import random
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))


SIX_VIEWS: list[tuple[str, float]] = [
    ("Front (0 deg)", 0.0),
    ("3/4 Left (+45 deg)", math.radians(45)),
    ("Left (+90 deg)", math.radians(90)),
    ("Back (180 deg)", math.radians(180)),
    ("Right (-90 deg)", math.radians(-90)),
    ("3/4 Right (-45 deg)", math.radians(-45)),
]


def _install_pyside6_stub_if_missing() -> None:
    try:
        import PySide6  # noqa: F401
        return
    except ImportError:
        pass

    class _FakeSignal:
        def __init__(self, *args, **kwargs) -> None:
            self._slots: list = []

        def connect(self, fn) -> None:
            self._slots.append(fn)

        def emit(self, *args, **kwargs) -> None:
            for fn in list(self._slots):
                fn(*args, **kwargs)

    class _Dummy:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __getattr__(self, _name: str):
            return _Dummy()

    qtcore = types.ModuleType("PySide6.QtCore")
    qtcore.QObject = _Dummy
    qtcore.QPoint = _Dummy
    qtcore.Qt = _Dummy()
    qtcore.QTimer = _Dummy
    qtcore.QUrl = _Dummy
    qtcore.Signal = _FakeSignal

    qtgui = types.ModuleType("PySide6.QtGui")
    for nm in ("QAction", "QActionGroup", "QCursor", "QGuiApplication", "QIcon", "QPixmap"):
        setattr(qtgui, nm, _Dummy)

    qtwebcore = types.ModuleType("PySide6.QtWebEngineCore")
    qtwebcore.QWebEnginePage = _Dummy
    qtwebwidgets = types.ModuleType("PySide6.QtWebEngineWidgets")
    qtwebwidgets.QWebEngineView = _Dummy
    qtwidgets = types.ModuleType("PySide6.QtWidgets")
    for nm in ("QApplication", "QMainWindow", "QMenu", "QSystemTrayIcon"):
        setattr(qtwidgets, nm, _Dummy)

    root_mod = types.ModuleType("PySide6")
    root_mod.QtCore = qtcore
    root_mod.QtGui = qtgui
    root_mod.QtWebEngineCore = qtwebcore
    root_mod.QtWebEngineWidgets = qtwebwidgets
    root_mod.QtWidgets = qtwidgets
    sys.modules["PySide6"] = root_mod
    sys.modules["PySide6.QtCore"] = qtcore
    sys.modules["PySide6.QtGui"] = qtgui
    sys.modules["PySide6.QtWebEngineCore"] = qtwebcore
    sys.modules["PySide6.QtWebEngineWidgets"] = qtwebwidgets
    sys.modules["PySide6.QtWidgets"] = qtwidgets


class _CDPClient:
    """Minimal stdlib-only Chrome DevTools Protocol websocket client."""

    def __init__(self, ws_url: str) -> None:
        u = urllib.parse.urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=60)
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
            chunk = self.sock.recv(4096)
            if not chunk:
                raise EOFError("CDP handshake closed")
            buf += chunk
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

    def _send_frame(self, opcode: int, raw: bytes) -> None:
        mask = os.urandom(4)
        hdr = bytearray([0x80 | opcode])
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
        chunks: list[bytes] = []
        while True:
            b0, b1 = self._recv_exact(2)
            fin = (b0 & 0x80) != 0
            op = b0 & 0x0F
            ln = b1 & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", self._recv_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if (b1 & 0x80) else None
            data = self._recv_exact(ln)
            if mask:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if op == 8:
                raise EOFError("CDP closed")
            if op == 9:
                self._send_frame(0xA, data)
                continue
            if op == 10:
                continue
            chunks.append(data)
            if fin:
                return b"".join(chunks).decode("utf-8")

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        cid = self._id
        self._send_frame(0x1, json.dumps({"id": cid, "method": method, "params": params or {}}).encode("utf-8"))
        while True:
            obj = json.loads(self._recv_msg())
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(obj["error"])
                return obj.get("result", {})

    def eval_js(self, expr: str, await_promise: bool = False):
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": await_promise, "returnByValue": True},
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def _decode_data_url(data_url: str) -> Image.Image:
    _, b64 = data_url.split(",", 1)
    return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA")


def _compose_grid(
    tiles: list[tuple[str, Image.Image]],
    cols: int,
    *,
    bg_rgb: tuple[int, int, int] = (24, 30, 46),
    header_h: int = 28,
    pad: int = 12,
) -> Image.Image:
    if not tiles:
        raise ValueError("No tiles to compose.")
    tw, th = tiles[0][1].size
    rows = math.ceil(len(tiles) / cols)
    sheet_w = cols * tw + (cols + 1) * pad
    sheet_h = rows * (th + header_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (sheet_w, sheet_h), bg_rgb)
    draw = ImageDraw.Draw(sheet)

    for idx, (label, img) in enumerate(tiles):
        r = idx // cols
        c = idx % cols
        x = pad + c * (tw + pad)
        y = pad + r * (th + header_h + pad)
        # Subtle tile backdrop
        draw.rectangle([x, y, x + tw - 1, y + th + header_h - 1], fill=(35, 43, 64), outline=(72, 86, 118))
        draw.rectangle([x, y, x + tw - 1, y + header_h - 1], fill=(20, 26, 40))
        draw.text((x + 8, y + 8), label, fill=(226, 232, 240))
        tile_rgb = Image.new("RGB", (tw, th), (46, 56, 78))
        tile_rgb.paste(img, (0, 0), img if img.mode == "RGBA" else None)
        sheet.paste(tile_rgb, (x, y + header_h))
    return sheet


def create_blind_ab_comparison(
    img_a_path: Path,
    img_b_path: Path,
    out_dir: Path,
    *,
    seed: int | None = None,
) -> dict[str, Any]:
    """
    Create a randomized blind A/B visual comparison sheet and a separate answer key JSON (Ch 6).
    Labels on the image are strictly 'Candidate A' and 'Candidate B' with no source names.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    im1 = Image.open(img_a_path).convert("RGBA")
    im2 = Image.open(img_b_path).convert("RGBA")
    target_h = max(im1.height, im2.height)

    def _fit_h(im: Image.Image) -> Image.Image:
        if im.height == target_h:
            return im
        new_w = max(1, round(im.width * (target_h / im.height)))
        return im.resize((new_w, target_h), Image.Resampling.LANCZOS)

    im1 = _fit_h(im1)
    im2 = _fit_h(im2)
    target_w = max(im1.width, im2.width)

    def _pad_to(im: Image.Image) -> Image.Image:
        canvas = Image.new("RGBA", (target_w, target_h), (46, 56, 78, 255))
        canvas.paste(im, ((target_w - im.width) // 2, 0), im)
        return canvas

    pair = [
        {"source": str(img_a_path), "image": _pad_to(im1)},
        {"source": str(img_b_path), "image": _pad_to(im2)},
    ]
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    if rng.choice([True, False]):
        pair.reverse()

    sheet = _compose_grid(
        [("Candidate A", pair[0]["image"]), ("Candidate B", pair[1]["image"])],
        cols=2,
        bg_rgb=(18, 22, 34),
        header_h=32,
        pad=16,
    )
    sheet_path = out_dir / "blind_ab_sheet.png"
    sheet.save(sheet_path)

    key = {
        "sheet": str(sheet_path),
        "blind_id": secrets.token_hex(4) if seed is None else f"seed_{seed}",
        "mapping": {
            "Candidate A": pair[0]["source"],
            "Candidate B": pair[1]["source"],
        },
    }
    key_path = out_dir / "answer_key.json"
    key_path.write_text(json.dumps(key, indent=2, ensure_ascii=False), encoding="utf-8")
    return key


def _compute_motion_stats(samples: list[dict[str, Any]]) -> dict[str, Any]:
    if not samples:
        return {"samples": 0}
    foot_vals = [abs(float(s.get("footFloatY", s.get("footMinY", 0.0)))) for s in samples]
    clav_l = [float(s.get("clavicleL", 0.0)) for s in samples]
    clav_r = [float(s.get("clavicleR", 0.0)) for s in samples]
    yaws = [float(s.get("headYaw", 0.0)) for s in samples]
    # Second finite difference (discrete acceleration/jerk indicator)
    diffs2 = [abs(yaws[i + 2] - 2 * yaws[i + 1] + yaws[i]) for i in range(max(0, len(yaws) - 2))]
    jerk_rms = math.sqrt(sum(d * d for d in diffs2) / max(len(diffs2), 1)) if diffs2 else 0.0
    return {
        "samples": len(samples),
        "maxFootFloatY": round(max(foot_vals), 5),
        "meanFootFloatY": round(sum(foot_vals) / len(foot_vals), 5),
        "clavicleLRange": [round(min(clav_l), 4), round(max(clav_l), 4)],
        "clavicleRRange": [round(min(clav_r), 4), round(max(clav_r), 4)],
        "headYawJerkRMS": round(jerk_rms, 5),
    }


def _find_chrome() -> str:
    for cand in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(cand)
        if found:
            return found
    raise FileNotFoundError("Could not find google-chrome or chromium on PATH.")


def run_model_qa(model_id: str, out_dir: Path, *, skip_turnaround: bool = False) -> dict[str, Any]:
    _install_pyside6_stub_if_missing()
    import mascot_app

    reg = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))
    by_id = {m["id"]: m for m in reg.get("models", [])}
    if model_id not in by_id:
        raise SystemExit(f"[ERROR] Unknown model id '{model_id}'. Available: {sorted(by_id)}")
    model_spec = by_id[model_id]
    if str(model_spec.get("kind", "")).lower() not in ("toon3d", "3d"):
        raise SystemExit(f"[ERROR] Model '{model_id}' is kind='{model_spec.get('kind')}', expected toon3d/3d.")

    out_dir.mkdir(parents=True, exist_ok=True)
    sigs = mascot_app.BridgeSignals()
    old_sig = mascot_app.LocalMascotHTTPHandler.signals
    old_gm = mascot_app.LocalMascotHTTPHandler.get_models
    mascot_app.LocalMascotHTTPHandler.signals = sigs
    mascot_app.LocalMascotHTTPHandler.get_models = staticmethod(lambda: reg.get("models", []))

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    tmp_prof = tempfile.mkdtemp(prefix="ag_qa6v_")
    chrome = _find_chrome()
    proc = subprocess.Popen(
        [
            chrome,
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

    ws: _CDPClient | None = None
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
            raise RuntimeError("Headless Chrome failed to write DevToolsActivePort.")

        targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dt_port}/json/list", timeout=5).read())
        page = next(t for t in targets if t.get("type") == "page")
        ws = _CDPClient(page["webSocketDebuggerUrl"])
        ws.call("Runtime.enable")
        for _ in range(80):
            if ws.eval_js("Boolean(window.__MASCOT_READY__)"):
                break
            time.sleep(0.15)
        else:
            raise RuntimeError("Mascot page did not become ready.")

        def _show(framing: str, pose: str = "stand") -> None:
            payload = {
                "model": model_spec,
                "mood": "happy",
                "motion": "taskbar_walk" if framing == "full" else "taskbar_bust_lean",
                "pose": pose,
                "framing_mode": framing,
                "bubble_side": "left",
                "anchor": "bottom",
                "greeting": "QA",
                "summary": "QA Capture",
                "duration_ms": 0,
            }
            ws.eval_js(f"window.showMascot({json.dumps(payload, ensure_ascii=False)})", await_promise=True)
            time.sleep(0.25)

        def _capture_canvas() -> Image.Image:
            ws.eval_js(
                """(() => {
                    const c = window.__DEBUG_CTRLS__.toon3dCtrl;
                    c._step(0.016);
                    c.renderer.render(c.scene, c.camera);
                })()"""
            )
            data_url = ws.eval_js("document.getElementById('toon3d-canvas').toDataURL('image/png')")
            return _decode_data_url(data_url)

        outputs: dict[str, Any] = {"model": model_id, "files": {}}

        if not skip_turnaround:
            _show("full", "stand")
            ws.eval_js("window.__DEBUG_CTRLS__.toon3dCtrl.setExpressionOverride({ blink: 0, smile: 0, blush: 0, mouthOpen: 0, mouthWidth: 0.8, panic: 0 })")

            # 1a. Clay 6-view sheet (matte neutral grey for pure silhouette inspection)
            ws.eval_js("window.__DEBUG_CTRLS__.toon3dCtrl.setClayMode(true)")
            clay_tiles = []
            for label, yaw in SIX_VIEWS:
                ws.eval_js(f"window.__DEBUG_CTRLS__.toon3dCtrl.setViewYaw({yaw:.6f})")
                clay_tiles.append((label, _capture_canvas()))
            clay_path = out_dir / f"{model_id}_turnaround_clay.png"
            _compose_grid(clay_tiles, cols=3).save(clay_path)
            outputs["files"]["turnaround_clay"] = str(clay_path)

            # 1b. Textured Anime Toon 6-view sheet
            ws.eval_js("window.__DEBUG_CTRLS__.toon3dCtrl.setClayMode(false)")
            tex_tiles = []
            for label, yaw in SIX_VIEWS:
                ws.eval_js(f"window.__DEBUG_CTRLS__.toon3dCtrl.setViewYaw({yaw:.6f})")
                tex_tiles.append((label, _capture_canvas()))
            tex_path = out_dir / f"{model_id}_turnaround_textured.png"
            _compose_grid(tex_tiles, cols=3).save(tex_path)
            outputs["files"]["turnaround_textured"] = str(tex_path)

        # 2. Close-up Facial Expression QA Strip (bust framing) + Dance Pose (full framing)
        _show("bust", "stand")
        ws.eval_js(
            """(() => {
                const c = window.__DEBUG_CTRLS__.toon3dCtrl;
                c.setClayMode(false);
                c.setViewYaw(0);
                // Frame the face cleanly so eye blink, ^ ^ smile, cheek blush and vowel mouth are crystal clear
                c.camera.fov = 18;
                c.camera.position.set(0, 1.52, 1.48);
                c.camera.lookAt(0, 1.48, 0);
                c.camera.updateProjectionMatrix();
            })()"""
        )
        expr_specs = [
            ("Normal", {"blink": 0, "smile": 0, "blush": 0, "mouthOpen": 0, "mouthWidth": 0.8, "panic": 0}),
            ("Blink", {"blink": 1.0, "smile": 0, "blush": 0, "mouthOpen": 0, "mouthWidth": 0.8, "panic": 0}),
            ("Smile + Blush", {"blink": 0, "smile": 1.0, "blush": 0.9, "mouthOpen": 0, "mouthWidth": 1.0, "panic": 0}),
            ("Vowel AA", {"blink": 0, "smile": 0, "blush": 0.15, "mouthOpen": 0.95, "mouthWidth": 0.92, "panic": 0}),
            ("Vowel OU", {"blink": 0, "smile": 0, "blush": 0.15, "mouthOpen": 0.72, "mouthWidth": 0.36, "panic": 0}),
            ("Panic", {"blink": 0, "smile": 0, "blush": 0, "mouthOpen": 0.85, "mouthWidth": 0.55, "panic": 1.0}),
        ]
        expr_tiles = []
        for label, opts in expr_specs:
            ws.eval_js(f"window.__DEBUG_CTRLS__.toon3dCtrl.setExpressionOverride({json.dumps(opts)})")
            expr_tiles.append((label, _capture_canvas()))
        expr_path = out_dir / f"{model_id}_expressions.png"
        _compose_grid(expr_tiles, cols=3).save(expr_path)
        outputs["files"]["expressions"] = str(expr_path)

        # 3. Motion & Joint Trajectory Telemetry Audit (walk + dance stress-test, Ch 8)
        _show("full", "walk")
        ws.eval_js("window.__DEBUG_CTRLS__.toon3dCtrl.setExpressionOverride(null); window.__DEBUG_CTRLS__.toon3dCtrl.setViewYaw(0.18);")
        walk_samples = ws.eval_js(
            """(() => {
                const c = window.__DEBUG_CTRLS__.toon3dCtrl;
                c.setPose('walk');
                const out = [];
                for (let i = 0; i < 24; i++) {
                    c._step(0.05);
                    if (window.__TOON3D_TELEMETRY__) out.push({ ...window.__TOON3D_TELEMETRY__ });
                }
                return out;
            })()"""
        )

        dance_samples = ws.eval_js(
            """(() => {
                const c = window.__DEBUG_CTRLS__.toon3dCtrl;
                c.setPose('dance');
                const out = [];
                for (let i = 0; i < 24; i++) {
                    c._step(0.05);
                    if (window.__TOON3D_TELEMETRY__) out.push({ ...window.__TOON3D_TELEMETRY__ });
                }
                c.renderer.render(c.scene, c.camera);
                return out;
            })()"""
        )
        dance_img = _decode_data_url(ws.eval_js("document.getElementById('toon3d-canvas').toDataURL('image/png')"))
        dance_path = out_dir / f"{model_id}_dance.png"
        _compose_grid([("Dance Stress-Test", dance_img)], cols=1).save(dance_path)
        outputs["files"]["dance"] = str(dance_path)

        report = {
            "model": model_id,
            "walk": _compute_motion_stats(walk_samples or []),
            "dance": _compute_motion_stats(dance_samples or []),
        }
        report_path = out_dir / f"{model_id}_telemetry.json"
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        outputs["files"]["telemetry"] = str(report_path)
        outputs["telemetry"] = report
        return outputs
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
        mascot_app.LocalMascotHTTPHandler.signals = old_sig
        mascot_app.LocalMascotHTTPHandler.get_models = old_gm


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="6-view clay/textured turnaround, expression QA & blind A/B harness")
    p.add_argument("--model", help="3D model id from models/registry.json (e.g. antigravity-3d)")
    p.add_argument("--blind-ab", nargs=2, metavar=("IMG_1", "IMG_2"), help="Generate randomized blind A/B sheet from two images")
    p.add_argument("--out-dir", required=True, help="Output directory for generated QA sheets and reports")
    p.add_argument("--seed", type=int, default=None, help="Optional RNG seed for deterministic blind A/B testing")
    p.add_argument("--skip-turnaround", action="store_true", help="Skip 6-view turnaround and only capture expressions + dance telemetry")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.out_dir)
    if args.blind_ab:
        res = create_blind_ab_comparison(Path(args.blind_ab[0]), Path(args.blind_ab[1]), out_dir, seed=args.seed)
    elif args.model:
        res = run_model_qa(args.model, out_dir, skip_turnaround=args.skip_turnaround)
    else:
        raise SystemExit("[ERROR] Specify either --model <id> or --blind-ab <img1> <img2>.")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
