"""Automated verification suite for Antigravity-chan (unit + HTTP security + headless Chrome WebGL E2E)."""
from __future__ import annotations

import base64
import http.server
import io
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))
if str(ROOT / "hooks") not in sys.path:
    sys.path.insert(0, str(ROOT / "hooks"))


def _install_pyside6_stub_if_missing() -> None:
    try:
        import PySide6  # noqa: F401
        return
    except ImportError:
        pass

    class _FakeSignal:
        def __init__(self, *args, **kwargs) -> None:
            self._slots: list = []

        def connect(self, fn, *args, **kwargs) -> None:
            self._slots.append(fn)

        def emit(self, *args, **kwargs) -> None:
            for fn in list(self._slots):
                fn(*args, **kwargs)

    class _FakeQObject:
        def __init__(self, *args, **kwargs) -> None:
            pass

    class _FakeQPoint:
        def __init__(self, x: int = 0, y: int = 0) -> None:
            self._x = x
            self._y = y

        def x(self) -> int:
            return self._x

        def y(self) -> int:
            return self._y

    class _Dummy:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __getattr__(self, _name: str):
            return _Dummy()

    qtcore = types.ModuleType("PySide6.QtCore")
    qtcore.QObject = _FakeQObject
    qtcore.QPoint = _FakeQPoint
    qtcore.Qt = _Dummy()
    qtcore.QTimer = _Dummy
    qtcore.QUrl = _Dummy
    qtcore.Signal = _FakeSignal
    qtcore.Property = lambda _t, fget=None, fset=None, *a, **kw: property(fget, fset)
    for nm in ("QEasingCurve", "QPointF", "QPropertyAnimation", "QRectF", "QSize"):
        setattr(qtcore, nm, _Dummy)

    qtgui = types.ModuleType("PySide6.QtGui")
    for nm in (
        "QAction",
        "QActionGroup",
        "QColor",
        "QCursor",
        "QGuiApplication",
        "QIcon",
        "QPainter",
        "QPainterPath",
        "QPen",
        "QPixmap",
    ):
        setattr(qtgui, nm, _Dummy)

    qtwebcore = types.ModuleType("PySide6.QtWebEngineCore")
    qtwebcore.QWebEnginePage = _Dummy

    qtwebwidgets = types.ModuleType("PySide6.QtWebEngineWidgets")
    qtwebwidgets.QWebEngineView = _Dummy

    qtwidgets = types.ModuleType("PySide6.QtWidgets")
    for nm in (
        "QAbstractButton",
        "QApplication",
        "QCheckBox",
        "QComboBox",
        "QFrame",
        "QGridLayout",
        "QHBoxLayout",
        "QLabel",
        "QLineEdit",
        "QMainWindow",
        "QMenu",
        "QMessageBox",
        "QPushButton",
        "QScrollArea",
        "QSizePolicy",
        "QSlider",
        "QSpinBox",
        "QStackedWidget",
        "QSystemTrayIcon",
        "QTabWidget",
        "QVBoxLayout",
        "QWidget",
    ):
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


_install_pyside6_stub_if_missing()


def _connect_direct(sig, fn) -> None:
    """Connect Qt signals with DirectConnection when real PySide6 is loaded without an active event loop."""
    from PySide6 import QtCore
    if getattr(QtCore.Signal, "__name__", "") != "_FakeSignal":
        sig.connect(fn, QtCore.Qt.ConnectionType.DirectConnection)
    else:
        sig.connect(fn)


import antigravity_stop_hook as stop_hook  # noqa: E402
import install_hook  # noqa: E402
import mascot_app  # noqa: E402
import notification_watcher as nw  # noqa: E402


class _SimpleCDPClient:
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
        self.events: list[dict] = []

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
            self.events.append(obj)

    def eval_js(self, expr: str, await_promise: bool = False):
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": await_promise, "returnByValue": True},
        )
        if "exceptionDetails" in res:
            raise AssertionError(f"JS exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


class TestStopHookAndInstaller(unittest.TestCase):
    def test_clean_markdown_korean_and_versions(self) -> None:
        s1 = stop_hook.clean_markdown("1. 로그인 버그를 수정했습니다. 추가 테스트 완료.")
        self.assertEqual(s1, "로그인 버그를 수정했습니다.")

        s2 = stop_hook.clean_markdown("기존보다 2배 빠르게 주요 기능을 개선했습니다.")
        self.assertEqual(s2, "기존보다 2배 빠르게 주요 기능을 개선했습니다.")

        s3 = stop_hook.clean_markdown("필요 없는 에셋을 제거했어요! 다음 작업 진행합니다.")
        self.assertEqual(s3, "필요 없는 에셋을 제거했어요!")

        s4 = stop_hook.clean_markdown("v1.0.0 릴리스를 배포했습니다.")
        self.assertEqual(s4, "v1.0.0 릴리스를 배포했습니다.")

    def test_extract_latest_summary_codex_input_messages(self) -> None:
        out_direct = stop_hook.extract_latest_summary(
            {"last_assistant_message": "Claude 작업 끝났습니다. 다음 확인."},
            "Claude Code",
            "",
        )
        self.assertEqual(out_direct, "Claude 작업 끝났습니다.")

        out_codex = stop_hook.extract_latest_summary(
            {"last-assistant-message": "Codex 수정 완료했습니다."},
            "Codex",
            "",
        )
        self.assertEqual(out_codex, "Codex 수정 완료했습니다.")

        out_fallback = stop_hook.extract_latest_summary(
            {"input-messages": ["이전 요청", "테스트 스위트 작성"]},
            "Codex",
            "",
        )
        self.assertIn("테스트 스위트 작성", out_fallback)

    def test_install_codex_single_and_multiline_toml(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            codex_dir = Path(td)
            cfg = codex_dir / "config.toml"
            hooks_cfg = codex_dir / "hooks.json"
            with mock.patch.object(install_hook, "CODEX_DIR", codex_dir), mock.patch.object(
                install_hook, "CODEX_CONFIG_TOML", cfg
            ), mock.patch.object(install_hook, "CODEX_HOOKS_JSON", hooks_cfg):
                # Single-line notify
                cfg.write_text('model = "o4-mini"\nnotify = ["old.exe"]\n\n[mcp]\nenabled = true\n', encoding="utf-8")
                install_hook.install_codex(Path("/usr/bin/python3"))
                parsed = tomllib.loads(cfg.read_text(encoding="utf-8"))
                self.assertEqual(parsed["model"], "o4-mini")
                self.assertTrue(parsed["mcp"]["enabled"])
                self.assertEqual(parsed["notify"][-2:], ["--agent", "Codex"])

                # Multi-line notify with bracket inside string & trailing comment
                cfg.write_text(
                    'model = "gpt-5"\n'
                    'notify = [\n'
                    '  "C:\\\\old\\\\cmd.exe", # [keep ignoring]\n'
                    '  "--arg=[1]",\n'
                    ']\n'
                    'approval_policy = "on-request"\n\n'
                    '[features]\n'
                    'enabled = true\n',
                    encoding="utf-8",
                )
                install_hook.install_codex(Path("/usr/bin/python3"))
                parsed2 = tomllib.loads(cfg.read_text(encoding="utf-8"))
                self.assertEqual(parsed2["model"], "gpt-5")
                self.assertEqual(parsed2["approval_policy"], "on-request")
                self.assertTrue(parsed2["features"]["enabled"])
                self.assertEqual(parsed2["notify"][-2:], ["--agent", "Codex"])


class TestNotificationWatcher(unittest.TestCase):
    def test_classify_toast_precision(self) -> None:
        # Must NOT false-match arbitrary .line apps as LINE messenger
        c_cli = nw.classify_toast("com.example.command.line", "CLI", ["Done"], "", "")
        self.assertEqual(c_cli, ("other_apps", "CLI", None))
        # Real LINE desktop matches messengers
        c_line = nw.classify_toast("JP.NAVER.LINE.Desktop", "LINE", ["안녕"], "", "")
        self.assertIsNotNone(c_line)
        self.assertEqual(c_line[0], "messengers")

        # Body text mentioning AI terms inside unrelated apps must stay mail_calendar (never AI agent)
        c_out = nw.classify_toast(
            "com.microsoft.outlook",
            "Outlook",
            ["Review OpenAI invoice"],
            "",
            "<toast><text>Move the cursor and ask Claude</text></toast>",
        )
        self.assertEqual(c_out, ("mail_calendar", "Outlook", None))
        # Copilot promo nags & empty silent toasts are ignored
        self.assertIsNone(
            nw.classify_toast("Microsoft.Copilot_8wekyb3d8bbwe", "Copilot", ["Try Copilot"], "", "")
        )
        self.assertIsNone(nw.classify_toast("com.example.silent", "Silent", [], "", ""))

        # Universal categories (browsers, dev_tools, media_games, system)
        self.assertEqual(nw.classify_toast("Google.Chrome", "Chrome", ["Download finished"], "", "https://example.com")[0], "browsers")
        self.assertEqual(nw.classify_toast("Microsoft.VisualStudioCode", "VS Code", ["Build finished"], "", "")[0], "dev_tools")
        self.assertEqual(nw.classify_toast("Valve.Steam", "Steam", ["Update complete"], "", "")[0], "media_games")
        self.assertEqual(nw.classify_toast("Windows.Defender.SecurityCenter", "Security", ["Scan done"], "", "")[0], "system")

        # Real AI agent apps & browser AI domains DO match
        self.assertEqual(nw.classify_toast("Anthropic.ClaudeCode", "Claude Code", ["Done"], "", "")[0], "claude")
        self.assertEqual(nw.classify_toast("OpenAI.Codex", "Codex", ["Done"], "", "")[0], "codex")
        self.assertEqual(nw.classify_toast("com.cursor.editor", "Cursor", ["Finished"], "", "")[0], "antigravity")
        self.assertEqual(nw.classify_toast("Google.Chrome", "Chrome", ["Reply ready"], "", "https://claude.ai/chat/1")[0], "claude")
        self.assertEqual(nw.classify_toast("Microsoft.Edge", "Edge", ["Done"], "", "https://chatgpt.com/c/1")[0], "codex")
        self.assertEqual(nw.classify_toast("Google.Chrome", "Chrome", ["Done"], "", "https://gemini.google.com/app")[0], "antigravity")

        # Error mood detection
        self.assertEqual(nw.detect_toast_mood(["Build failed: fatal error"], "dev_tools", None), "panic")

    def test_wpn_burst_coalescing(self) -> None:
        import sqlite3

        with tempfile.TemporaryDirectory() as td:
            wpn_dir = Path(td)
            db_path = wpn_dir / "wpndatabase.db"
            con = sqlite3.connect(str(db_path))
            con.execute("CREATE TABLE Notification ([Order] INTEGER, HandlerId INTEGER, Type TEXT, Payload TEXT)")
            con.execute("CREATE TABLE NotificationHandler (RecordId INTEGER, PrimaryId TEXT)")
            con.execute("CREATE TABLE HandlerAssets (HandlerId INTEGER, AssetKey TEXT, AssetValue TEXT)")
            con.execute("INSERT INTO NotificationHandler VALUES (1, 'Discord.Desktop')")
            con.execute("INSERT INTO HandlerAssets VALUES (1, 'DisplayName', 'Discord')")
            con.execute("INSERT INTO Notification VALUES (1, 1, 'toast', '<toast><visual><binding><text>Alice</text><text>msg0</text></binding></visual></toast>')")
            con.commit()
            con.close()

            received: list[dict] = []
            watcher = nw.WindowsNotificationWatcher(on_notify=received.append, is_source_enabled=lambda _k: True)
            watcher.wpn_dir = wpn_dir
            watcher.wpn_db = db_path
            watcher.wpn_wal = wpn_dir / "wpndatabase.db-wal"

            watcher._poll_wpn_db(seed_only=True)
            self.assertEqual(received, [])

            con = sqlite3.connect(str(db_path))
            for idx in (2, 3, 4):
                con.execute(
                    "INSERT INTO Notification VALUES (?, 1, 'toast', ?)",
                    (idx, f'<toast><visual><binding><text>Alice</text><text>msg{idx}</text></binding></visual></toast>'),
                )
            con.commit()
            con.close()

            watcher._poll_wpn_db(seed_only=False)
            self.assertEqual(len(received), 1)
            self.assertIn("msg4", received[0]["summary"])
            self.assertIn("(외 2건)", received[0]["summary"])


class TestSecurityAndCustomModels(unittest.TestCase):
    def test_resolve_case_insensitive_blocks_prefix_and_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base = root / "models"
            sibling = root / "models_secret"
            base.mkdir()
            sibling.mkdir()
            (base / "ok.txt").write_text("ok", encoding="utf-8")
            (sibling / "secret.txt").write_text("nope", encoding="utf-8")

            self.assertIsNotNone(mascot_app._resolve_case_insensitive(base, "OK.TXT"))
            self.assertIsNone(mascot_app._resolve_case_insensitive(base, "../models_secret/secret.txt"))
            self.assertIsNone(mascot_app._resolve_case_insensitive(base, "..\\models_secret\\secret.txt"))

    def test_http_origin_protection(self) -> None:
        sigs = mascot_app.BridgeSignals()
        events: list[tuple[str, dict]] = []
        _connect_direct(sigs.notify_received, lambda p: events.append(("notify", p)))
        _connect_direct(sigs.sync_state_received, lambda p: events.append(("sync_state", p)))
        _connect_direct(sigs.quit_requested, lambda: events.append(("quit", {})))

        old_sig = mascot_app.LocalMascotHTTPHandler.signals
        old_gs = mascot_app.LocalMascotHTTPHandler.get_settings
        old_gm = mascot_app.LocalMascotHTTPHandler.get_models
        mascot_app.LocalMascotHTTPHandler.signals = sigs
        mascot_app.LocalMascotHTTPHandler.get_settings = staticmethod(lambda: {"sources": dict(mascot_app.DEFAULT_SOURCES)})
        mascot_app.LocalMascotHTTPHandler.get_models = staticmethod(lambda: [])

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def req(method: str, path: str, body: bytes | None = None, origin: str | None = None):
                headers = {"Content-Type": "application/json"} if body is not None else {}
                if origin is not None:
                    headers["Origin"] = origin
                r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, headers=headers, method=method)
                try:
                    with urllib.request.urlopen(r, timeout=3) as resp:
                        return resp.status, dict(resp.headers), resp.read()
                except urllib.error.HTTPError as e:
                    return e.code, dict(e.headers), e.read()

            # Cross-origin blocked
            for path in ("/notify", "/api/settings", "/api/move?dx=10&dy=10", "/api/sync_state", "/api/quit"):
                st, _h, _b = req("POST", path, b"{}", origin="https://evil.example")
                self.assertEqual(st, 403, f"Expected 403 for evil Origin on {path}")
            st_get, _h, _b = req("GET", "/api/settings", origin="https://evil.example")
            self.assertEqual(st_get, 403)
            self.assertEqual(events, [])

            # Origin-less CLI allowed
            st_cli, hdr_cli, _b = req("POST", "/notify", b'{"summary":"hi"}')
            self.assertEqual(st_cli, 200)
            self.assertNotIn("Access-Control-Allow-Origin", hdr_cli)

            # Same-origin localhost allowed and echoed (never '*')
            local_origin = f"http://127.0.0.1:{port}"
            st_loc, hdr_loc, _b = req("POST", "/api/sync_state", b'{"walk_pose":"stand"}', origin=local_origin)
            self.assertEqual(st_loc, 200)
            self.assertEqual(hdr_loc.get("Access-Control-Allow-Origin"), local_origin)
            self.assertEqual([k for k, _ in events], ["notify", "sync_state"])
        finally:
            srv.shutdown()
            srv.server_close()
            mascot_app.LocalMascotHTTPHandler.signals = old_sig
            mascot_app.LocalMascotHTTPHandler.get_settings = old_gs
            mascot_app.LocalMascotHTTPHandler.get_models = old_gm

    def test_pure_fubuki_only_ignores_leftover_folders_and_non_fubuki_purged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_root = Path(td)
            fake_models = fake_root / "models"
            fake_models.mkdir()
            reg = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))
            fake_reg = fake_models / "registry.json"
            fake_reg.write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")

            # Recreate the 3 Fubuki model3 targets + leftover unindexed folders from older installs
            for m in reg["models"]:
                m3 = fake_root / str(m["model3"]).lstrip("/")
                m3.parent.mkdir(parents=True, exist_ok=True)
                m3.write_text("{}", encoding="utf-8")
            for leftover, fname, payload in (
                ("antigravity-3d", "walk.glb", b"glTF"),
                ("hisui-tenya", "happy.png", b"\x89PNG"),
                ("cust-l2d", "a.model3.json", b"{}"),
                ("cust-vrm", "c.vrm", b"glTF"),
                ("cust-mmd", "b.pmx", b"PMX "),
            ):
                d = fake_models / leftover
                d.mkdir(parents=True, exist_ok=True)
                (d / fname).write_bytes(payload)

            with mock.patch.object(mascot_app, "ROOT_DIR", fake_root), mock.patch.object(
                mascot_app, "REGISTRY_PATH", fake_reg
            ):
                loaded_ids = [m["id"] for m in mascot_app.load_models()]
            self.assertEqual(loaded_ids, ["fubuki-live2d", "fubuki-glasses-live2d", "fubuki-kurokami-live2d"])

        purged_paths = (
            "app/web/mmd3d.js",
            "app/web/vrm3d.js",
            "app/web/toon3d.js",
            "app/web/pixel_rig.js",
            "app/web/sd_rig.js",
            "app/web/check_white.svg",
            "app/web/vendor/three.module.min.js",
            "app/web/vendor/three-vrm.module.min.js",
            "app/web/vendor/GLTFLoader.js",
            "app/web/vendor/MMDLoader.js",
            "models/shared_hands",
            "models/fubuki-live2d/grip_hands.png",
            "models/fubuki-kurokami-live2d/grip_hands.png",
            "tools/generate_3d_character.py",
            "tools/blender_rig_pipeline.py",
            "tools/qa_6view_ab.py",
            "tools/live_desktop_computer_use_qa.py",
            "docs/AI_CHARACTER_WORKFLOW.md",
        )
        for rel in purged_paths:
            self.assertFalse((ROOT / rel).exists(), f"Non-Fubuki file should be deleted: {rel}")

        self.assertTrue((ROOT / "models" / "fubuki-live2d" / "hand_left.png").is_file())
        self.assertTrue((ROOT / "models" / "fubuki-live2d" / "hand_right.png").is_file())

        iss_text = (ROOT / "installer" / "AntigravityChan.iss").read_text(encoding="utf-8")
        self.assertIn("[InstallDelete]", iss_text)
        for target in (
            r"{app}\_internal\models",
            r"{app}\models",
            r"{app}\_internal\app\web",
            r"{app}\app\web",
            r"{app}\custom_models",
        ):
            self.assertIn(target, iss_text, f"Missing [InstallDelete] entry for {target}")

    def test_only_3_fubuki_builtin_models_and_thumbs(self) -> None:
        reg = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))
        ids = [m["id"] for m in reg["models"]]
        self.assertEqual(ids, ["fubuki-live2d", "fubuki-glasses-live2d", "fubuki-kurokami-live2d"])
        for m in reg["models"]:
            self.assertIn(m.get("variant"), ("shirakami", "glasses", "kurokami"))
            self.assertIn(m.get("voiceProfile"), ("shirakami", "glasses", "kurokami"))
            greets = m.get("greetings") or {}
            for mood_key in ("happy", "explain", "question", "panic"):
                self.assertTrue(greets.get(mood_key), f"{m['id']} missing greetings[{mood_key}]")
            tp = ROOT / "models" / m["id"] / "thumb.png"
            self.assertTrue(tp.exists(), f"Missing {tp}")
            with Image.open(tp) as im:
                self.assertEqual(im.mode, "RGBA", m["id"])
                self.assertEqual(im.size, (320, 200), m["id"])
                self.assertIsNotNone(im.getbbox(), f"Empty alpha box on {m['id']}")
        for gone in (
            "antigravity-3d", "antigravity-a", "antigravity-b",
            "claude-3d", "claude-a", "claude-b",
            "codex-3d", "codex-a", "codex-b", "hisui-tenya",
        ):
            self.assertFalse((ROOT / "models" / gone).exists(), f"Deleted model dir still exists: {gone}")
        self.assertFalse((ROOT / "assets").exists(), "Legacy assets/ dir should be removed")
        self.assertEqual(
            [m["id"] for m in mascot_app.load_models()],
            ["fubuki-live2d", "fubuki-glasses-live2d", "fubuki-kurokami-live2d"],
        )

        # Verify ArtMeshMouthClose white oval was removed while dark smile arc stays intact
        for tex_model in ("fubuki-live2d", "fubuki-kurokami-live2d"):
            tex_p = ROOT / "models" / tex_model / "Live 2D.4096" / "texture_00.png"
            with Image.open(tex_p) as im:
                rgba = im.convert("RGBA")
                self.assertEqual(rgba.getpixel((3292, 482))[3], 0, f"White pill corner not transparent in {tex_model}")
                self.assertEqual(rgba.getpixel((3287, 476))[3], 0, f"Perimeter not transparent in {tex_model}")
                dark_line_px = sum(
                    1
                    for y in range(485, 499)
                    for x in range(3320, 3356)
                    if rgba.getpixel((x, y))[3] >= 120 and sum(rgba.getpixel((x, y))[:3]) < 450
                )
                self.assertGreater(dark_line_px, 20, f"Smile line lost in {tex_model}: {dark_line_px}")


class TestFubukiVoiceAndTuning(unittest.TestCase):
    def test_voice_manifest_and_mp3_integrity(self) -> None:
        import hashlib

        vdir = ROOT / "models" / "voices"
        manifest_path = vdir / "voices.json"
        self.assertTrue(manifest_path.is_file(), "Missing models/voices/voices.json")
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(data.get("version"), "1.4.0")
        clips = data.get("clips") or []
        self.assertEqual(len(clips), 42)

        by_clip_id = {c["id"]: c for c in clips}
        self.assertEqual(by_clip_id["ohayou"]["file"], "f-077.mp3")
        self.assertEqual(by_clip_id["oyasumi"]["file"], "f-054.mp3")
        self.assertEqual(by_clip_id["kitaze"]["file"], "f-119.mp3")
        for forbidden_cat in ("explain", "info", "message"):
            self.assertNotIn(forbidden_cat, by_clip_id["math_class"].get("categories") or [])

        seen_buckets: set[tuple[str, str]] = set()
        for c in clips:
            self.assertNotEqual(c.get("file"), "f-064.mp3", "Loud horror scream f-064.mp3 must stay excluded")
            mp = vdir / c["file"]
            self.assertTrue(mp.is_file(), f"Missing voice file {mp}")
            raw = mp.read_bytes()
            self.assertGreater(len(raw), 4096, f"Voice file too small: {mp}")
            self.assertTrue(
                raw[:3] == b"ID3" or (raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0),
                f"Invalid MP3 header on {mp}",
            )
            if c.get("sha256"):
                self.assertEqual(hashlib.sha256(raw).hexdigest(), c["sha256"], f"SHA-256 mismatch for {mp}")
            for prof in c.get("profiles") or []:
                for cat in c.get("categories") or []:
                    seen_buckets.add((prof, cat))

        for prof in ("shirakami", "glasses", "kurokami"):
            for cat in ("message", "complete", "timer", "focus_start", "info", "greeting", "question", "panic", "pet", "tap", "happy", "explain"):
                self.assertIn((prof, cat), seen_buckets, f"Missing voice coverage for {prof}/{cat}")

    def test_classify_voice_category_and_scaled_geometry(self) -> None:
        cv = mascot_app.classify_voice_category
        self.assertEqual(cv({"voice_category": "greeting"}, "messengers", "happy", False), "greeting")
        self.assertEqual(cv({}, "messengers", "happy", True), "question")
        self.assertEqual(cv({}, "messengers", "panic", False), "panic")
        self.assertEqual(cv({"summary": "뽀모도로 집중 시작"}, "timers", "happy", False), "focus_start")
        self.assertEqual(cv({"summary": "타이머 취소"}, "timers", "explain", False), "info")
        self.assertEqual(cv({"summary": "10분 타이머 완료"}, "timers", "happy", False), "timer")
        for s in ("messengers", "phone_link", "mail_calendar", "browsers", "media_games", "other_apps"):
            self.assertEqual(cv({}, s, "happy", False), "message", s)
        for s in ("cli_webhook", "dev_tools", "ai_agents", "antigravity", "codex", "claude", "pc_monitor"):
            self.assertEqual(cv({}, s, "happy", False), "complete", s)
        self.assertEqual(cv({"source_label": "방해 금지", "summary": "방해 금지를 켰어요"}, "system", "explain", False), "focus_start")
        self.assertEqual(cv({"source_label": "방해 금지", "summary": "방해 금지를 껐어요"}, "system", "explain", False), "info")

        csg = mascot_app.compute_scaled_geometry
        self.assertEqual(csg(60, False, False), (0.6, 216, 496, 250, 6))
        self.assertGreaterEqual(csg(60, False, True)[3], 360)
        self.assertEqual(csg(100, False, False), (1.0, 360, 640, 384, 10))
        self.assertEqual(csg(100, True, False), (1.0, 360, 640, 564, 10))
        self.assertEqual(csg(150, False, False), (1.5, 540, 820, 564, 15))
        self.assertEqual(csg(150, True, False), (1.5, 540, 820, 834, 15))
        self.assertEqual(csg(20, False, False)[0], 0.6)
        self.assertEqual(csg(250, False, False)[0], 1.5)

    def test_display_monitor_enumeration_and_selection(self) -> None:
        class _Rect:
            def __init__(self, l: int, t: int, w: int, h: int) -> None:
                self._l, self._t, self._w, self._h = l, t, w, h

            def left(self) -> int:
                return self._l

            def top(self) -> int:
                return self._t

            def width(self) -> int:
                return self._w

            def height(self) -> int:
                return self._h

        class _Scr:
            def __init__(self, name: str, l: int, t: int, w: int, h: int, dpr: float = 1.0) -> None:
                self._name = name
                self._geo = _Rect(l, t, w, h)
                self._dpr = dpr

            def name(self) -> str:
                return self._name

            def geometry(self) -> _Rect:
                return self._geo

            def devicePixelRatio(self) -> float:
                return self._dpr

        # 1) Standard 2-monitor setup
        s1 = _Scr(r"\\.\DISPLAY1", 0, 0, 1920, 1080)
        s2 = _Scr(r"\\.\DISPLAY2", 1920, 0, 2560, 1440)
        w1 = [{"device": r"\\.\DISPLAY1", "rect": (0, 0, 1920, 1080), "is_primary": True}, {"device": r"\\.\DISPLAY2", "rect": (1920, 0, 4480, 1440), "is_primary": False}]
        mons = mascot_app.list_display_monitors(screens=[s2, s1], primary=s1, win32_monitors=w1)
        self.assertEqual([m["id"] for m in mons], ["display:1", "display:2"])
        self.assertIn("주 디스플레이", mons[0]["label"])
        self.assertNotIn("주 디스플레이", mons[1]["label"])
        self.assertEqual(mascot_app.resolve_target_screens("display:2", mons), [s2])
        self.assertEqual(mascot_app.resolve_target_screens("all", mons), [s1, s2])

        # 2) Swapped primary (Display 2 is primary)
        w2 = [{"device": r"\\.\DISPLAY1", "rect": (0, 0, 1920, 1080), "is_primary": False}, {"device": r"\\.\DISPLAY2", "rect": (1920, 0, 4480, 1440), "is_primary": True}]
        mons_sw = mascot_app.list_display_monitors(screens=[s1, s2], primary=s2, win32_monitors=w2)
        self.assertEqual([m["id"] for m in mons_sw], ["display:1", "display:2"])
        self.assertFalse(mons_sw[0]["is_primary"])
        self.assertTrue(mons_sw[1]["is_primary"])
        self.assertIn("주 디스플레이", mons_sw[1]["label"])
        self.assertEqual(mascot_app.normalize_monitor_mode("primary", mons_sw), "display:2")
        self.assertEqual(mascot_app.resolve_target_screens("display:3", mons_sw), [s2])

        # 3) Non-contiguous DISPLAY1 + DISPLAY4 -> sequential display:1 / display:2
        s4 = _Scr(r"\\.\DISPLAY4", -1920, 0, 1920, 1080)
        w4 = [{"device": r"\\.\DISPLAY1", "rect": (0, 0, 1920, 1080), "is_primary": True}, {"device": r"\\.\DISPLAY4", "rect": (-1920, 0, 0, 1080), "is_primary": False}]
        mons_nc = mascot_app.list_display_monitors(screens=[s4, s1], primary=s1, win32_monitors=w4)
        self.assertEqual([m["id"] for m in mons_nc], ["display:1", "display:2"])
        self.assertEqual(mons_nc[1]["device"], r"\\.\DISPLAY4")

    def test_http_serves_mp3_and_fubuki_voice_js(self) -> None:
        vdir = ROOT / "models" / "voices"
        first_mp3 = sorted(vdir.glob("*.mp3"))[0].name
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/fubuki_voice.js", timeout=3) as r_js:
                self.assertEqual(r_js.status, 200)
                self.assertIn("javascript", r_js.headers.get("Content-Type", "").lower())
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/models/voices/{first_mp3}", timeout=3) as r_mp3:
                self.assertEqual(r_mp3.status, 200)
                self.assertEqual(r_mp3.headers.get("Content-Type"), "audio/mpeg")
                self.assertGreater(len(r_mp3.read()), 4096)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/halo.png", timeout=3)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_accessory_catalog_slots_and_png_assets(self) -> None:
        cat = mascot_app.load_accessory_catalog()
        self.assertEqual(cat.get("version"), mascot_app.APP_VERSION)
        items = cat.get("accessories") or []
        presets = cat.get("presets") or []
        self.assertEqual(len(items), 12)
        self.assertEqual(len(presets), 3)

        for a in items:
            rel = str(a["url"]).lstrip("/")
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing accessory asset: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.mode, "RGBA", p.name)
                self.assertEqual(im.getpixel((0, 0))[3], 0, f"Corner not transparent: {p.name}")
                self.assertIsNotNone(im.getbbox(), f"Empty accessory bbox: {p.name}")
                if a["id"] == "fox_whiskers":
                    self.assertEqual(im.getpixel((180, 55))[3], 0, "fox_whiskers center must remain transparent")

        # Slot deduplication (later item in same slot replaces earlier)
        norm = mascot_app.normalize_accessories(
            ["fubuking_crown", "head_sukonbu", "kitsune_mask", "oruyan_shoulder", "fox_burger"], cat
        )
        self.assertNotIn("fubuking_crown", norm)
        self.assertEqual(set(norm), {"head_sukonbu", "kitsune_mask", "oruyan_shoulder", "fox_burger"})

        # Toggle & swap semantics across 8 distinct slots
        cur = mascot_app.toggle_accessory_id([], "fubuking_crown", cat)
        self.assertEqual(cur, ["fubuking_crown"])
        cur = mascot_app.toggle_accessory_id(cur, "head_sukonbu", cat)
        self.assertEqual(cur, ["head_sukonbu"])
        cur = mascot_app.toggle_accessory_id(cur, "head_sukonbu", cat)
        self.assertEqual(cur, [])
        all8 = mascot_app.normalize_accessories(
            ["fubuking_crown", "neon_shades", "kitsune_mask", "fox_whiskers", "gamer_mic", "suzu_bell", "oruyan_shoulder", "fox_burger"],
            cat,
        )
        self.assertEqual(len(all8), 8)

        # GET /api/accessories allows localhost and blocks cross-origin
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/accessories", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(body.get("accessories") or []), 12)
            bad_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/accessories",
                headers={"Origin": "https://evil.example"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad_req, timeout=3)
            self.assertEqual(ctx.exception.code, 403)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_model_routing_and_legacy_migration(self) -> None:
        reg_models = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))["models"]
        dummy = types.SimpleNamespace(models=reg_models, last_model_id=None, settings={})

        # Pinned Fubuki model stays pinned regardless of persona
        dummy.settings = {"model_mode": "fubuki-kurokami-live2d", "framing_mode": "bust", "motion_mode": "random"}
        picked = mascot_app.MascotOverlayWindow._pick_model(dummy, None, persona="claude", framing_mode="bust", requested_motion=None)
        self.assertEqual(picked["id"], "fubuki-kurokami-live2d")

        # Deleted legacy model_mode falls back cleanly to one of the 3 Fubuki models
        dummy.settings = {"model_mode": "hisui-tenya", "framing_mode": "bust", "motion_mode": "random"}
        picked_fb = mascot_app.MascotOverlayWindow._pick_model(dummy, None, persona="antigravity", framing_mode="bust", requested_motion=None)
        self.assertIn(picked_fb["id"], {"fubuki-live2d", "fubuki-glasses-live2d", "fubuki-kurokami-live2d"})

        # Legacy taskbar_walk maps cleanly to taskbar_bust_lean for Live2D
        mo = mascot_app.MascotOverlayWindow._pick_motion(dummy, "taskbar_walk", picked_fb)
        self.assertEqual(mo, "taskbar_bust_lean")

        # _load_settings defaults + migration of taskbar_walk, model_mode, monitor_mode, mascot_scale, voice_volume
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "settings.json"
            with mock.patch.object(mascot_app, "SETTINGS_PATH", sp):
                dflt = mascot_app.MascotOverlayWindow._load_settings(dummy)
                self.assertEqual(dflt["framing_mode"], "bust")
                self.assertTrue(dflt["voice_enabled"])
                self.assertEqual(dflt["voice_volume"], 75)
                self.assertEqual(dflt["mascot_scale"], 100)
                self.assertEqual(dflt["monitor_mode"], "display:1")

                sp.write_text(
                    json.dumps(
                        {
                            "motion_mode": "taskbar_walk",
                            "model_mode": "hisui-tenya",
                            "monitor_mode": "primary",
                            "mascot_scale": 210,
                            "voice_volume": 140,
                        }
                    ),
                    encoding="utf-8",
                )
                mig = mascot_app.MascotOverlayWindow._load_settings(dummy)
                self.assertEqual(mig["motion_mode"], "random")
                self.assertEqual(mig["model_mode"], "random")
                self.assertEqual(mig["monitor_mode"], "display:1")
                self.assertEqual(mig["mascot_scale"], 150)
                self.assertEqual(mig["voice_volume"], 100)


class TestHeadlessChromeWebGLE2E(unittest.TestCase):
    def test_e2e_rendering_hitmap_timers_and_live2d_reset(self) -> None:
        hitmaps: list[dict] = []
        sync_states: list[dict] = []
        dismiss_count = 0
        js_errors: list[str] = []

        sigs = mascot_app.BridgeSignals()
        _connect_direct(sigs.hitmap_received, hitmaps.append)
        _connect_direct(sigs.sync_state_received, sync_states.append)

        def _on_dismiss():
            nonlocal dismiss_count
            dismiss_count += 1

        _connect_direct(sigs.dismiss_requested, _on_dismiss)

        old_sig = mascot_app.LocalMascotHTTPHandler.signals
        old_gm = mascot_app.LocalMascotHTTPHandler.get_models
        mascot_app.LocalMascotHTTPHandler.signals = sigs
        reg_models = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))["models"]
        mascot_app.LocalMascotHTTPHandler.get_models = staticmethod(lambda: reg_models)

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        tmp_prof = tempfile.mkdtemp(prefix="ag_e2e_")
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

        ws: _SimpleCDPClient | None = None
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
            self.assertIsNotNone(dt_port, "DevToolsActivePort missing")
            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dt_port}/json/list", timeout=5).read())
            page = next(t for t in targets if t.get("type") == "page")
            ws = _SimpleCDPClient(page["webSocketDebuggerUrl"])
            ws.call("Runtime.enable")

            for _ in range(80):
                if ws.eval_js("Boolean(window.__MASCOT_READY__)"):
                    break
                time.sleep(0.15)
            else:
                self.fail("index.html did not become ready")

            by_id = {m["id"]: m for m in reg_models}

            def show(model_spec: dict, motion: str, framing: str, anchor: str, duration_ms: int = 0):
                payload = {
                    "model": model_spec,
                    "mood": "happy",
                    "motion": motion,
                    "framing_mode": framing,
                    "bubble_side": "left",
                    "anchor": anchor,
                    "greeting": "hi",
                    "summary": "테스트",
                    "duration_ms": duration_ms,
                }
                ws.eval_js(f"window.showMascot({json.dumps(payload)})", await_promise=True)

            # 1) Live2D Fubuki edge_hang_top -> hitmap must have active cells in TOP half, NOT bottom half!
            hitmaps.clear()
            show(by_id["fubuki-live2d"], "edge_hang_top", "bust", "top")
            time.sleep(0.55)
            non_clear = [h for h in hitmaps if not h.get("clear") and h.get("grid")]
            self.assertTrue(non_clear, "Expected non-empty hitmap for Fubuki edge_hang_top")
            grid = non_clear[-1]["grid"]
            gs = int(non_clear[-1]["grid_size"])
            top_hits = sum(1 for y in range(gs // 2) for x in range(gs) if grid[y * gs + x] == "1")
            bot_hits = sum(1 for y in range(gs // 2, gs) for x in range(gs) if grid[y * gs + x] == "1")
            self.assertGreater(top_hits, 0, f"Expected top-half hits for edge_hang_top, got top={top_hits}, bot={bot_hits}")
            self.assertGreater(top_hits, bot_hits, f"Hitmap appears upside-down! top={top_hits}, bot={bot_hits}")

            # 2) Variant bubble themes (shirakami / glasses / kurokami dark obsidian)
            self.assertEqual(ws.eval_js("document.getElementById('bubble').dataset.variant"), "shirakami")
            show(by_id["fubuki-glasses-live2d"], "taskbar_bust_lean", "bust", "bottom")
            time.sleep(0.2)
            self.assertEqual(ws.eval_js("document.getElementById('bubble').dataset.variant"), "glasses")
            show(by_id["fubuki-kurokami-live2d"], "taskbar_bust_lean", "bust", "bottom")
            time.sleep(0.2)
            kuro_info = ws.eval_js(
                "({ v: document.getElementById('bubble').dataset.variant, bg: getComputedStyle(document.getElementById('bubble')).backgroundColor })"
            )
            self.assertEqual(kuro_info["v"], "kurokami")
            self.assertEqual(kuro_info["bg"], "rgb(32, 32, 32)", f"Expected Win11 Kurokami dark bg (#202020), got {kuro_info}")

            # 2b) Fluent toast #notif-meta header shows source_label & timestamp on normal toast, hides on question
            meta_normal = ws.eval_js(
                """(async () => {
                    await window.showMascot({
                        model: """ + json.dumps(by_id["fubuki-live2d"]) + """,
                        mood: 'happy', motion: 'taskbar_bust_lean', framing_mode: 'bust',
                        bubble_side: 'left', anchor: 'bottom', summary: '테스트 알림',
                        source_label: 'Discord', timestamp: '14:32', duration_ms: 0, play_voice: false
                    });
                    const m = document.getElementById('notif-meta');
                    return {
                        hidden: m.hidden,
                        display: getComputedStyle(m).display,
                        src: document.getElementById('notif-source').textContent,
                        time: document.getElementById('notif-time').textContent
                    };
                })()""",
                await_promise=True,
            )
            self.assertFalse(meta_normal["hidden"])
            self.assertNotEqual(meta_normal["display"], "none")
            self.assertEqual(meta_normal["src"], "Discord")
            self.assertEqual(meta_normal["time"], "14:32")

            meta_q = ws.eval_js(
                """(async () => {
                    await window.showMascot({
                        model: """ + json.dumps(by_id["fubuki-live2d"]) + """,
                        mood: 'explain', motion: 'taskbar_bust_lean', framing_mode: 'bust',
                        bubble_side: 'left', anchor: 'bottom', summary: '질문입니다',
                        source_label: 'Discord', timestamp: '14:33', duration_ms: 0, play_voice: false,
                        question: { kind: 'choice', agent: '알림 허브', badge: '테스트', questions: [{ question: '질문입니다', options: [{ label: '예' }] }] }
                    });
                    const m = document.getElementById('notif-meta');
                    return { hidden: m.hidden, display: getComputedStyle(m).display, hasQ: document.getElementById('bubble').classList.contains('has-question') };
                })()""",
                await_promise=True,
            )
            self.assertTrue(meta_q["hasQ"])
            self.assertTrue(meta_q["hidden"] or meta_q["display"] == "none")

            # 3) Live2D shared model parameter reset:
            #    fubuki-live2d's true .moc3 default for ParamHairpinVisible is 1.0.
            #    Override to 0.0 on the shared .model3.json, then switch back to fubuki-live2d (no defaultParams)
            #    and verify live2d_ctrl restores 1.0 inside beforeModelUpdate (before Cubism's post-update loadParameters()).
            synthetic_off = dict(by_id["fubuki-glasses-live2d"], defaultParams={"ParamHairpinVisible": 0.0})
            show(synthetic_off, "taskbar_eye_peek", "bust", "bottom")
            time.sleep(0.35)
            hp_off = ws.eval_js("window.__DEBUG_CTRLS__.live2dCtrl.currentModel._agAppliedParams.ParamHairpinVisible")
            self.assertAlmostEqual(float(hp_off), 0.0, places=3)
            show(by_id["fubuki-live2d"], "taskbar_eye_peek", "bust", "bottom")
            time.sleep(0.35)
            hp_restored = ws.eval_js("window.__DEBUG_CTRLS__.live2dCtrl.currentModel._agAppliedParams.ParamHairpinVisible")
            self.assertAlmostEqual(float(hp_restored), 1.0, places=3)

            # 4) FubukiVoicePlayer catalog load, profile selection, settings & audio lip-sync blend
            vp_info = ws.eval_js(
                """(async () => {
                    const vp = window.__DEBUG_CTRLS__.voicePlayer;
                    await vp.ensureLoaded();
                    const sClip = vp._pickClip('shirakami', 'happy');
                    const kClip = vp._pickClip('kurokami', 'happy');
                    const gClip = vp._pickClip('glasses', 'explain');
                    vp.setSettings(false, 42);
                    const st = vp.getState();
                    vp.setSettings(true, 75);
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    l.setAudioLipSync(true, 0.85, 0.25);
                    for (let i = 0; i < 14; i++) l._flushModelUpdate(l.currentModel, 16);
                    const lipOpen = window.__LIVE2D_STATE__.mouthOpen;
                    l.setAudioLipSync(false, 0, 0);
                    return { clipCount: st.clipCount, enabled: st.enabled, volumePct: st.volumePct, sClip, kClip, gClip, lipOpen };
                })()""",
                await_promise=True,
            )
            self.assertEqual(vp_info["clipCount"], 42)
            self.assertFalse(vp_info["enabled"])
            self.assertEqual(vp_info["volumePct"], 42)
            self.assertIn("shirakami", vp_info["sClip"]["profiles"])
            self.assertIn("kurokami", vp_info["kClip"]["profiles"])
            self.assertIn("glasses", vp_info["gClip"]["profiles"])
            self.assertGreater(vp_info["lipOpen"], 0.5, f"setAudioLipSync did not open mouth: {vp_info}")

            # 4b) Time-of-day voice filtering (no night clips at 08:00, no morning/day clips at 23:00)
            tod_ids = ws.eval_js(
                """(() => {
                    const vp = window.__DEBUG_CTRLS__.voicePlayer;
                    const morning = [];
                    const night = [];
                    for (let i = 0; i < 50; i++) {
                        const cM = vp._pickClip('shirakami', 'greeting', null, 8);
                        if (cM) morning.push(cM.id);
                        const cN = vp._pickClip('shirakami', 'greeting', null, 23);
                        if (cN) night.push(cN.id);
                    }
                    const msgM = [];
                    const msgN = [];
                    for (let i = 0; i < 50; i++) {
                        const m1 = vp._pickClip('shirakami', 'message', null, 8);
                        if (m1) msgM.push(m1.id);
                        const m2 = vp._pickClip('shirakami', 'message', null, 23);
                        if (m2) msgN.push(m2.id);
                    }
                    return { morning: morning.concat(msgM), night: night.concat(msgN) };
                })()"""
            )
            self.assertNotIn("konban_kitsune", tod_ids["morning"])
            self.assertNotIn("oyasumi", tod_ids["morning"])
            self.assertNotIn("ohayou", tod_ids["night"])
            self.assertNotIn("konnichiwa", tod_ids["night"])

            # 5) Pure Live2D-only DOM check (no legacy sprite2d-canvas or importmap)
            self.assertTrue(ws.eval_js("document.getElementById('sprite2d-canvas') === null"))
            self.assertTrue(ws.eval_js("document.querySelector('script[type=\"importmap\"]') === null"))
            show(by_id["fubuki-live2d"], "taskbar_eye_peek", "bust", "bottom")
            time.sleep(0.2)
            self.assertTrue(ws.eval_js("window.__DEBUG_CTRLS__.live2dCtrl.active"))

            # 6) triggerExit() followed 150ms later by showMascot() must cancel exitTimer
            dismiss_before = dismiss_count
            ws.eval_js("document.getElementById('btn-close').click()")
            time.sleep(0.15)
            show(by_id["fubuki-live2d"], "taskbar_eye_peek", "bust", "bottom", duration_ms=18000)
            time.sleep(0.45)
            state_after = ws.eval_js("window.__DEBUG_STATE__()")
            self.assertFalse(state_after["isExiting"], "Stale triggerExit timer prematurely exited new mascot!")
            self.assertEqual(dismiss_count, dismiss_before, "/api/dismissed fired for superseded exit!")

            # 7) Hovering bubble and leaving on 18000ms notification must NOT shorten deadline to 4500ms
            ws.eval_js("document.getElementById('bubble').dispatchEvent(new MouseEvent('mouseenter'))")
            time.sleep(0.1)
            ws.eval_js("document.getElementById('bubble').dispatchEvent(new MouseEvent('mouseleave'))")
            rem_ms = ws.eval_js("window.__DEBUG_STATE__().dismissDeadline - performance.now()")
            self.assertGreater(rem_ms, 12000, f"Bubble hover shortened 18s timer down to {rem_ms:.0f}ms!")

            # Check for any uncaught JS exceptions captured via Runtime.exceptionThrown
            for ev in ws.events:
                if ev.get("method") == "Runtime.exceptionThrown":
                    js_errors.append(str(ev.get("params")))
            self.assertEqual(js_errors, [], f"Uncaught JS errors: {js_errors}")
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

    def test_e2e_question_bubble_layout_ime_and_roundtrip(self) -> None:
        import queue

        hitmaps: list[dict] = []
        focus_events: list[bool] = []
        sigs = mascot_app.BridgeSignals()
        _connect_direct(sigs.hitmap_received, hitmaps.append)
        _connect_direct(sigs.focus_input_requested, focus_events.append)

        present_q: queue.Queue[dict] = queue.Queue()
        reg_models = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))["models"]
        by_id = {m["id"]: m for m in reg_models}

        broker = mascot_app.QuestionBroker(on_present=present_q.put)
        _connect_direct(sigs.question_answered, lambda _info: None)

        old_sig = mascot_app.LocalMascotHTTPHandler.signals
        old_gm = mascot_app.LocalMascotHTTPHandler.get_models
        old_br = mascot_app.LocalMascotHTTPHandler.broker
        mascot_app.LocalMascotHTTPHandler.signals = sigs
        mascot_app.LocalMascotHTTPHandler.get_models = staticmethod(lambda: reg_models)
        mascot_app.LocalMascotHTTPHandler.broker = broker

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        tmp_prof = tempfile.mkdtemp(prefix="ag_q_e2e_")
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

        ws: _SimpleCDPClient | None = None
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
            self.assertIsNotNone(dt_port, "DevToolsActivePort missing")
            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dt_port}/json/list", timeout=5).read())
            page = next(t for t in targets if t.get("type") == "page")
            ws = _SimpleCDPClient(page["webSocketDebuggerUrl"])
            ws.call("Runtime.enable")

            def _pump_present(wait_timeout: float = 3.0) -> None:
                payload = present_q.get(timeout=wait_timeout)
                js_payload = {
                    "model": by_id["fubuki-live2d"],
                    "mood": "explain",
                    "motion": payload.get("motion", "taskbar_bust_lean"),
                    "framing_mode": payload.get("framing_mode", "bust"),
                    "bubble_side": payload.get("bubble_side", "left"),
                    "anchor": payload.get("anchor", "bottom"),
                    "greeting": "질문이 있어요!",
                    "summary": payload["summary"],
                    "duration_ms": 0,
                    "play_voice": False,
                    "question": payload["question"],
                }
                ws.eval_js(f"window.showMascot({json.dumps(js_payload, ensure_ascii=False)})", await_promise=True)

            for _ in range(80):
                if ws.eval_js("Boolean(window.__MASCOT_READY__)"):
                    break
                time.sleep(0.15)
            else:
                self.fail("index.html did not become ready")

            def post_json(path: str, body: dict, timeout: float = 10.0) -> dict:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))

            def assert_bubble_in_bounds(vw: int, vh: int, label: str) -> None:
                rect = ws.eval_js(
                    """(() => {
                        const b = document.getElementById('bubble').getBoundingClientRect();
                        const p = document.getElementById('question-panel').getBoundingClientRect();
                        return { b: [b.left, b.top, b.right, b.bottom], p: [p.left, p.top, p.right, p.bottom] };
                    })()"""
                )
                bl, bt, br, bb = rect["b"]
                pl, pt, pr, pb = rect["p"]
                self.assertGreaterEqual(bl, -1, f"{label}: bubble left clipped ({bl})")
                self.assertLessEqual(br, vw + 1, f"{label}: bubble right clipped ({br} > {vw})")
                self.assertGreaterEqual(bt, -1, f"{label}: bubble top clipped ({bt})")
                self.assertLessEqual(bb, vh + 1, f"{label}: bubble bottom clipped ({bb} > {vh})")
                self.assertGreaterEqual(pl, -1, f"{label}: panel left clipped ({pl})")
                self.assertLessEqual(pr, vw + 1, f"{label}: panel right clipped ({pr} > {vw})")
                self.assertLessEqual(pb, vh + 1, f"{label}: panel bottom clipped ({pb} > {vh})")

            # 1) Geometry sweep across full-body (640x560) & bust (640x380) anchors with options + text input
            cases = [
                (640, 560, by_id["fubuki-live2d"], "taskbar_bust_lean", "full", "bottom", "left"),
                (640, 560, by_id["fubuki-glasses-live2d"], "taskbar_bust_lean", "full", "bottom", "right"),
                (640, 560, by_id["fubuki-kurokami-live2d"], "edge_hang_top", "full", "top", "left"),
                (640, 560, by_id["fubuki-live2d"], "edge_peek_left", "full", "left", "right"),
                (640, 560, by_id["fubuki-glasses-live2d"], "edge_peek_right", "full", "right", "left"),
                (640, 380, by_id["fubuki-kurokami-live2d"], "taskbar_eye_peek", "bust", "bottom", "left"),
                (640, 380, by_id["fubuki-live2d"], "edge_hang_top", "bust", "top", "right"),
            ]
            for vw, vh, mdl, motion, framing, anchor, side in cases:
                ws.call("Emulation.setDeviceMetricsOverride", {"width": vw, "height": vh, "deviceScaleFactor": 1, "mobile": False})
                payload = {
                    "model": mdl,
                    "mood": "explain",
                    "motion": motion,
                    "framing_mode": framing,
                    "bubble_side": side,
                    "anchor": anchor,
                    "greeting": "질문",
                    "summary": "어느 프레임워크로 진행할까요?",
                    "duration_ms": 0,
                    "question": {
                        "question_id": f"geo_{motion}_{framing}_{anchor}",
                        "kind": "choice",
                        "agent": "Claude Code",
                        "persona": "claude",
                        "badge": "질문 · Claude Code",
                        "blocking": True,
                        "is_demo": False,
                        "questions": [
                            {
                                "question": "어느 프레임워크로 진행할까요?",
                                "options": [
                                    {"label": "React", "description": "컴포넌트"},
                                    {"label": "Vue", "description": "점진적"},
                                    {"label": "Svelte", "description": "경량"},
                                ],
                                "multi_select": False,
                                "allow_text": True,
                            }
                        ],
                    },
                }
                ws.eval_js(f"window.showMascot({json.dumps(payload, ensure_ascii=False)})", await_promise=True)
                time.sleep(0.5)
                assert_bubble_in_bounds(vw, vh, f"{vw}x{vh}/{motion}/{framing}/{anchor}")

            # 1b) Scaled question-bubble bounds sweep at 60%, 100%, and 150%
            for sc_pct in (60, 100, 150):
                _s, _cw, sc_w, sc_h, _lm = mascot_app.compute_scaled_geometry(sc_pct, use_full=False, has_question=True)
                ws.call("Emulation.setDeviceMetricsOverride", {"width": sc_w, "height": sc_h, "deviceScaleFactor": 1, "mobile": False})
                sc_payload = {
                    "model": by_id["fubuki-live2d"],
                    "mood": "explain",
                    "motion": "taskbar_bust_lean",
                    "framing_mode": "bust",
                    "bubble_side": "left",
                    "anchor": "bottom",
                    "greeting": "질문",
                    "summary": "크기별 말풍선 경계 테스트입니다.",
                    "duration_ms": 0,
                    "play_voice": False,
                    "mascot_scale": sc_pct,
                    "question": {
                        "question_id": f"geo_scale_{sc_pct}",
                        "kind": "choice",
                        "agent": "알림 허브",
                        "badge": f"테스트 · {sc_pct}%",
                        "blocking": True,
                        "is_demo": False,
                        "questions": [
                            {
                                "question": "크기별 말풍선 경계 테스트입니다.",
                                "options": [{"label": "확인"}, {"label": "취소"}],
                                "multi_select": False,
                                "allow_text": True,
                            }
                        ],
                    },
                }
                ws.eval_js(f"window.showMascot({json.dumps(sc_payload, ensure_ascii=False)})", await_promise=True)
                time.sleep(0.4)
                assert_bubble_in_bounds(sc_w, sc_h, f"scale={sc_pct}% ({sc_w}x{sc_h})")

            # Reset viewport to 640x560 for interactive round-trips
            ws.call("Emulation.setDeviceMetricsOverride", {"width": 640, "height": 560, "deviceScaleFactor": 1, "mobile": False})

            # 2) Blocking single-select click round-trip + no_drag_rects + auto-dismiss held
            hitmaps.clear()
            result_box: dict = {}

            def _wait_q1():
                result_box["q1"] = post_json(
                    "/api/question?wait=1&timeout=8",
                    {
                        "source": "antigravity",
                        "persona": "antigravity",
                        "summary": "배포 대상을 선택해 주세요.",
                        "question": {
                            "kind": "choice",
                            "agent": "Antigravity",
                            "questions": [
                                {
                                    "question": "배포 대상을 선택해 주세요.",
                                    "options": ["Staging", "Production"],
                                    "multi_select": False,
                                    "allow_text": True,
                                }
                            ],
                        },
                    },
                )

            t1 = threading.Thread(target=_wait_q1, daemon=True)
            t1.start()
            _pump_present()
            time.sleep(0.55)
            self.assertEqual(ws.eval_js("window.__DEBUG_STATE__().dismissDeadline"), 0)
            self.assertTrue(any(h.get("no_drag_rects") for h in hitmaps if not h.get("clear")), f"Expected no_drag_rects in {hitmaps}")
            ws.eval_js("document.querySelector('.q-opt-btn[data-label=\"Staging\"]').click()")
            t1.join(timeout=5)
            self.assertIn("q1", result_box)
            self.assertEqual(result_box["q1"]["action"], "answer")
            self.assertEqual(result_box["q1"]["answers"]["배포 대상을 선택해 주세요."], "Staging")
            self.assertIn("전달했어요", ws.eval_js("window.__QUESTION_STATE__().summaryText"))

            # 3) Multi-select round-trip
            def _wait_q2():
                result_box["q2"] = post_json(
                    "/api/question?wait=1&timeout=8",
                    {
                        "source": "claude",
                        "persona": "claude",
                        "summary": "추가할 기능을 고르세요.",
                        "question": {
                            "kind": "choice",
                            "agent": "Claude Code",
                            "questions": [
                                {
                                    "question": "추가할 기능을 고르세요.",
                                    "options": ["Lint", "Tests", "Docs"],
                                    "multi_select": True,
                                    "allow_text": True,
                                }
                            ],
                        },
                    },
                )

            t2 = threading.Thread(target=_wait_q2, daemon=True)
            t2.start()
            _pump_present()
            time.sleep(0.2)
            ws.eval_js("document.querySelector('.q-opt-btn[data-label=\"Lint\"]').click()")
            ws.eval_js("document.querySelector('.q-opt-btn[data-label=\"Docs\"]').click()")
            ws.eval_js("document.getElementById('question-multi-submit').click()")
            t2.join(timeout=5)
            self.assertIn("q2", result_box)
            self.assertEqual(result_box["q2"]["action"], "answer")
            self.assertEqual(result_box["q2"]["answers"]["추가할 기능을 고르세요."], "Lint, Docs")

            # 4) IME-safe Korean text reply: isComposing & keyCode 229 must NOT submit; normal Enter submits!
            focus_events.clear()

            def _wait_q3():
                result_box["q3"] = post_json(
                    "/api/question?wait=1&timeout=8",
                    {
                        "source": "codex",
                        "persona": "codex",
                        "summary": "커밋 메시지를 입력해 주세요.",
                        "question": {
                            "kind": "text",
                            "agent": "Codex",
                            "questions": [{"question": "커밋 메시지를 입력해 주세요.", "options": [], "allow_text": True}],
                        },
                    },
                )

            t3 = threading.Thread(target=_wait_q3, daemon=True)
            t3.start()
            _pump_present()
            time.sleep(0.2)
            ws.eval_js(
                """(() => {
                    const inp = document.getElementById('question-input');
                    inp.focus();
                    inp.value = '한글';
                    inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true }));
                    inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 229, bubbles: true, cancelable: true }));
                })()"""
            )
            time.sleep(0.15)
            self.assertTrue(ws.eval_js("window.__QUESTION_STATE__().active"), "IME composing Enter prematurely submitted!")
            self.assertTrue(t3.is_alive(), "Thread resolved during IME composition!")
            self.assertIn(True, focus_events, "Expected /api/focus_input focused=true")

            ws.eval_js(
                """(() => {
                    const inp = document.getElementById('question-input');
                    inp.value = '한글 답변 테스트';
                    inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: false, keyCode: 13, bubbles: true, cancelable: true }));
                })()"""
            )
            t3.join(timeout=5)
            self.assertIn("q3", result_box)
            self.assertEqual(result_box["q3"]["action"], "answer")
            self.assertEqual(result_box["q3"]["text"], "한글 답변 테스트")

            # 5) Permission approve & deny buttons
            def _wait_q4():
                result_box["q4"] = post_json(
                    "/api/question?wait=1&timeout=8",
                    {
                        "source": "claude",
                        "persona": "claude",
                        "summary": "Bash: npm test",
                        "question": {"kind": "permission", "agent": "Claude Code", "questions": [{"question": "Bash: npm test"}]},
                    },
                )

            t4 = threading.Thread(target=_wait_q4, daemon=True)
            t4.start()
            _pump_present()
            time.sleep(0.2)
            ws.eval_js("document.querySelector('.q-opt-btn.q-approve').click()")
            t4.join(timeout=5)
            self.assertIn("q4", result_box)
            self.assertEqual(result_box["q4"]["action"], "approve")

            js_errors = [str(ev.get("params")) for ev in ws.events if ev.get("method") == "Runtime.exceptionThrown"]
            self.assertEqual(js_errors, [], f"Uncaught JS errors: {js_errors}")
        finally:
            broker.clear_all_skip()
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
            mascot_app.LocalMascotHTTPHandler.broker = old_br

    def test_e2e_facial_filters_live2d_mouth_gaze_and_scale(self) -> None:
        reg_models = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))["models"]
        by_id = {m["id"]: m for m in reg_models}

        sigs = mascot_app.BridgeSignals()
        old_sig = mascot_app.LocalMascotHTTPHandler.signals
        old_gm = mascot_app.LocalMascotHTTPHandler.get_models
        mascot_app.LocalMascotHTTPHandler.signals = sigs
        mascot_app.LocalMascotHTTPHandler.get_models = staticmethod(lambda: reg_models)

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        tmp_prof = tempfile.mkdtemp(prefix="ag_ai_e2e_")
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

        ws: _SimpleCDPClient | None = None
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
            self.assertIsNotNone(dt_port, "DevToolsActivePort missing")
            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dt_port}/json/list", timeout=5).read())
            page = next(t for t in targets if t.get("type") == "page")
            ws = _SimpleCDPClient(page["webSocketDebuggerUrl"])
            ws.call("Runtime.enable")
            for _ in range(80):
                if ws.eval_js("Boolean(window.__MASCOT_READY__)"):
                    break
                time.sleep(0.15)
            else:
                self.fail("index.html did not become ready")

            # 1) Verify facial_filter.js (OneEuroFilter, DualConditionBlinkGate, VoiceNoiseGate, Hangul/English charToViseme)
            ff = ws.eval_js(
                """(() => {
                    const F = window.__FACIAL_FILTERS__;
                    const euro = new F.OneEuroFilter({ minCutoff: 1.0, beta: 0.2 });
                    let rawJitter = 0, filtJitter = 0, prevF = 0;
                    for (let i = 0; i < 40; i++) {
                        const raw = (i % 2 === 0 ? 0.08 : -0.08);
                        const v = euro.filter(raw, 1 / 60);
                        if (i > 4) { rawJitter += Math.abs(raw); filtJitter += Math.abs(v - prevF); }
                        prevF = v;
                    }
                    const blink = new F.DualConditionBlinkGate();
                    const falseTilt = blink.update({ ear: 0.34, blinkScore: 0.92, headYawRad: 0.35, dt: 0.05 });
                    blink.update({ ear: 0.14, blinkScore: 0.85, headYawRad: 0, dt: 0.03 });
                    const realBlink = blink.update({ ear: 0.12, blinkScore: 0.90, headYawRad: 0, dt: 0.04 });

                    const gate = new F.VoiceNoiseGate();
                    const clack = gate.update({ rms: 0.20, voiceBandEnergy: 0.05, highFreqEnergy: 0.45, dt: 0.02 });
                    let voice = { speaking: false, openness: 0 };
                    for (let i = 0; i < 6; i++) {
                        voice = gate.update({ rms: 0.22, voiceBandEnergy: 0.35, highFreqEnergy: 0.05, dt: 0.02 });
                    }

                    return {
                        jitterReduced: filtJitter < rawJitter * 0.45,
                        falseTilt,
                        realBlink,
                        clackSpeaking: clack.speaking,
                        clackOpen: clack.openness,
                        voiceSpeaking: voice.speaking,
                        voiceOpen: voice.openness,
                        vGa: F.charToViseme('가').viseme,
                        vGu: F.charToViseme('구').viseme,
                        vGi: F.charToViseme('기').viseme,
                        vGo: F.charToViseme('고').viseme,
                        vGe: F.charToViseme('게').viseme,
                        vEnO: F.charToViseme('o').viseme,
                    };
                })()"""
            )
            self.assertTrue(ff["jitterReduced"], f"OneEuroFilter did not attenuate jitter: {ff}")
            self.assertEqual(ff["falseTilt"], 0)
            self.assertGreater(ff["realBlink"], 0.5)
            self.assertFalse(ff["clackSpeaking"])
            self.assertEqual(ff["clackOpen"], 0)
            self.assertTrue(ff["voiceSpeaking"])
            self.assertGreater(ff["voiceOpen"], 0.3)
            self.assertEqual((ff["vGa"], ff["vGu"], ff["vGi"], ff["vGo"], ff["vGe"], ff["vEnO"]), ("aa", "ou", "ih", "oh", "ee", "oh"))

            # 2) Verify Live2D vowel lip-sync, post-talk mouth closure, neutral gaze focusController, extreme angle clamp, petting, panic & Kurokami pout
            payload_l2d = {
                "model": by_id["fubuki-live2d"],
                "mood": "happy",
                "motion": "taskbar_bust_lean",
                "framing_mode": "bust",
                "bubble_side": "left",
                "anchor": "bottom",
                "greeting": "QA",
                "summary": "",
                "duration_ms": 0,
                "play_voice": False,
                "mascot_scale": 100,
            }
            ws.eval_js(f"window.showMascot({json.dumps(payload_l2d)})", await_promise=True)
            time.sleep(0.65)
            l2d_states = ws.eval_js(
                """(async () => {
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    const step = (n) => { for (let i = 0; i < n; i++) l._flushModelUpdate(l.currentModel, 16); return { ...window.__LIVE2D_STATE__ }; };
                    l.setPointer(0, 0);
                    const stNeutral = step(30);
                    const fcNeutral = { x: l.currentModel.internalModel.focusController.x, y: l.currentModel.internalModel.focusController.y };
                    l.setPointer(1.5, -1.5);
                    const stExtPos = step(30);
                    l.setPointer(-1.5, 1.5);
                    const stExtNeg = step(30);
                    l.setPointer(0, 0);
                    step(10);

                    l.setTalking(true);
                    l.setViseme('aa', 0.96, 0.15);
                    const stAA = step(14);
                    l.setViseme('ou', 0.72, -0.65);
                    const stOU = step(14);
                    l.setTalking(false);
                    l.setAudioLipSync(false, 0, 0);
                    const stPostTalk = step(30);
                    try { await l.currentModel.expression('Surprised'); } catch {}
                    const stAfterSurp = step(12);
                    try { await l.currentModel.expression('Laugh'); } catch {}
                    const stAfterLaugh = step(12);
                    l.setPetting(0.95, 0.4);
                    const stPet = step(12);
                    l.setPetting(0, 0);
                    let maxPostPetEyeL = 0;
                    for (let i = 0; i < 24; i++) {
                        l._flushModelUpdate(l.currentModel, 16);
                        maxPostPetEyeL = Math.max(maxPostPetEyeL, window.__LIVE2D_STATE__.eyeL || 0);
                    }
                    const stPostPet = { ...window.__LIVE2D_STATE__, maxEyeL: maxPostPetEyeL };
                    l.setQuestionMode(true);
                    const stQuestion = step(10);
                    l.setQuestionMode(false);
                    return { stNeutral, fcNeutral, stExtPos, stExtNeg, stAA, stOU, stPostTalk, stAfterSurp, stAfterLaugh, stPet, stPostPet, stQuestion };
                })()""",
                await_promise=True,
            )
            # focusController must be centered at neutral (0,0) (fixing unit-circle bug), while Idle motion itself sways up to 12 deg
            self.assertLess(abs(l2d_states["fcNeutral"]["x"]), 0.08, f"focusController.x not centered: {l2d_states['fcNeutral']}")
            self.assertLess(abs(l2d_states["fcNeutral"]["y"]), 0.08, f"focusController.y not centered: {l2d_states['fcNeutral']}")
            self.assertLessEqual(abs(l2d_states["stNeutral"]["ax"]), 13.0)
            self.assertLessEqual(abs(l2d_states["stNeutral"]["ay"]), 12.5)
            for ext_key in ("stExtPos", "stExtNeg"):
                self.assertLessEqual(abs(l2d_states[ext_key]["ax"]), 16.5, f"{ext_key} exceeded yaw clamp: {l2d_states[ext_key]}")
                self.assertLessEqual(abs(l2d_states[ext_key]["ay"]), 12.5, f"{ext_key} exceeded pitch clamp: {l2d_states[ext_key]}")

            self.assertGreater(l2d_states["stAA"]["mouthOpen"], 0.7)
            self.assertLess(l2d_states["stOU"]["mouthForm"], -0.4)
            self.assertEqual(l2d_states["stPostTalk"]["mouthOpen"], 0, f"Mouth did not close cleanly after speech: {l2d_states['stPostTalk']}")
            self.assertEqual(l2d_states["stAfterSurp"]["mouthOpen"], 0, "Surprised expression leaked mouth open!")
            self.assertEqual(l2d_states["stAfterLaugh"]["mouthOpen"], 0, "Laugh expression leaked mouth open!")
            self.assertGreater(l2d_states["stPostTalk"]["mouthForm"], 0.3, "Post-talk ParamMouthForm stuck pouting!")
            self.assertLess(l2d_states["stPet"]["eyeL"], 0.1)
            self.assertGreater(l2d_states["stPostPet"]["maxEyeL"], 0.7)
            self.assertIn("earL", l2d_states["stQuestion"])

            # 3) Verify mascot_scale resizes #char-slot accurately (70% -> 252px, 140% -> 504px)
            ws.call("Emulation.setDeviceMetricsOverride", {"width": 820, "height": 564, "deviceScaleFactor": 1, "mobile": False})
            for scale_pct, expected_px in ((70, 252), (140, 504)):
                ws.eval_js(f"window.showMascot({json.dumps(dict(payload_l2d, mascot_scale=scale_pct))})", await_promise=True)
                time.sleep(0.2)
                rect = ws.eval_js(
                    "(() => { const r = document.getElementById('char-slot').getBoundingClientRect(); return { w: r.width, h: r.height }; })()"
                )
                self.assertAlmostEqual(rect["w"], expected_px, delta=2.0, msg=f"scale {scale_pct}% width mismatch: {rect}")
                self.assertAlmostEqual(rect["h"], expected_px, delta=2.0, msg=f"scale {scale_pct}% height mismatch: {rect}")
            ws.call("Emulation.setDeviceMetricsOverride", {"width": 640, "height": 560, "deviceScaleFactor": 1, "mobile": False})

            # Verify panic mood engages ParamFright on Fubuki
            payload_panic = dict(payload_l2d, mood="panic")
            ws.eval_js(f"window.showMascot({json.dumps(payload_panic)})", await_promise=True)
            time.sleep(0.25)
            panic_st = ws.eval_js(
                """(() => {
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    for (let i = 0; i < 8; i++) l._flushModelUpdate(l.currentModel, 16);
                    return { ...window.__LIVE2D_STATE__ };
                })()"""
            )
            self.assertGreater(panic_st.get("fright", 0), 0.15, f"Expected ParamFright during panic mood: {panic_st}")

            # Verify Kurokami tsundere headpat drives ParamPout
            payload_kuro = dict(payload_l2d, model=by_id["fubuki-kurokami-live2d"])
            ws.eval_js(f"window.showMascot({json.dumps(payload_kuro)})", await_promise=True)
            time.sleep(0.25)
            kuro_pet = ws.eval_js(
                """(() => {
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    l.setPetting(0.95, 0.3);
                    for (let i = 0; i < 12; i++) l._flushModelUpdate(l.currentModel, 16);
                    const st = { ...window.__LIVE2D_STATE__ };
                    l.setPetting(0, 0);
                    return st;
                })()"""
            )
            self.assertEqual(kuro_pet.get("variant"), "kurokami")
            self.assertGreater(kuro_pet.get("pout", 0), 0.2, f"Expected Kurokami ParamPout during petting: {kuro_pet}")

            payload_gl = dict(payload_l2d, model=by_id["fubuki-glasses-live2d"])
            ws.eval_js(f"window.showMascot({json.dumps(payload_gl)})", await_promise=True)
            time.sleep(0.3)
            gl_data_url = ws.eval_js(
                """(() => {
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    l.setPointer(1.0, -0.25);
                    for (let i = 0; i < 24; i++) l._flushModelUpdate(l.currentModel, 16);
                    l.app.renderer.render(l.app.stage);
                    return document.getElementById('live2d-canvas').toDataURL('image/png');
                })()"""
            )
            _, b64_gl = gl_data_url.split(",", 1)
            gl_im = Image.open(io.BytesIO(base64.b64decode(b64_gl))).convert("RGB")
            red_l, red_r, teal_l, teal_r = [], [], [], []
            for yy in range(360):
                for xx in range(360):
                    rr, gg, bb = gl_im.getpixel((xx, yy))
                    if rr > 170 and gg < 70 and bb < 80:
                        (red_l if xx < 180 else red_r).append((xx, yy))
                    if gg > 130 and bb > 130 and rr < 95 and 140 < yy < 320:
                        (teal_l if xx < 180 else teal_r).append((xx, yy))
            self.assertTrue(red_l and red_r and teal_l and teal_r, "Expected glasses and iris pixels in Live2D render")
            import math as _math
            _avg = lambda pts: (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
            rl, rr_pt, tl, tr_pt = _avg(red_l), _avg(red_r), _avg(teal_l), _avg(teal_r)
            ang_g = _math.degrees(_math.atan2(rr_pt[1] - rl[1], rr_pt[0] - rl[0]))
            ang_e = _math.degrees(_math.atan2(tr_pt[1] - tl[1], tr_pt[0] - tl[0]))
            self.assertLess(abs(ang_g - ang_e), 3.0, f"Glasses angle ({ang_g:.1f} deg) desynced from eyes ({ang_e:.1f} deg)!")

            # Verify WebGL scissor ledge clear prevents any Live2D pixels from bleeding below y=350 onto taskbar!
            gl_rgba = Image.open(io.BytesIO(base64.b64decode(b64_gl))).convert("RGBA")
            bust_bleed = sum(1 for yy in range(351, 360) for xx in range(360) if gl_rgba.getpixel((xx, yy))[3] > 10)
            self.assertEqual(bust_bleed, 0, f"Live2D taskbar_bust_lean bled {bust_bleed}px into bottom 10px taskbar zone!")

            payload_peek = dict(payload_l2d, motion="window_top_peek")
            ws.eval_js(f"window.showMascot({json.dumps(payload_peek)})", await_promise=True)
            time.sleep(0.25)
            pk_url = ws.eval_js(
                """(() => {
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    for (let i = 0; i < 8; i++) l._flushModelUpdate(l.currentModel, 16);
                    l.app.renderer.render(l.app.stage);
                    return document.getElementById('live2d-canvas').toDataURL('image/png');
                })()"""
            )
            pk_rgba = Image.open(io.BytesIO(base64.b64decode(pk_url.split(",", 1)[1]))).convert("RGBA")
            center_bleed = sum(1 for yy in range(351, 360) for xx in range(150, 210) if pk_rgba.getpixel((xx, yy))[3] > 10)
            hand_overhang = sum(1 for yy in range(351, 360) for xx in range(360) if pk_rgba.getpixel((xx, yy))[3] > 10)
            self.assertEqual(center_bleed, 0, f"Live2D window_top_peek hair/chin bled {center_bleed}px below window border!")
            self.assertGreater(hand_overhang, 50, "Expected grip-hand fingertips to overhang below y=350!")

            # 4) Verify all 8 accessory slots on fubuki-glasses-live2d (suppresses base haloUrl, syncs head tilt, 0px bleed, restores halo on clear)
            all8_ids = [
                "fubuking_crown", "neon_shades", "kitsune_mask", "fox_whiskers",
                "gamer_mic", "suzu_bell", "oruyan_shoulder", "fox_burger",
            ]
            all8_specs = mascot_app.resolve_accessory_specs(all8_ids)
            payload_acc = dict(payload_l2d, model=by_id["fubuki-glasses-live2d"], motion="taskbar_bust_lean", accessories=all8_specs)
            acc_res = ws.eval_js(
                f"""(async () => {{
                    await window.showMascot({json.dumps(payload_acc)});
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    l.setPointer(1.0, -0.3);
                    for (let i = 0; i < 16; i++) l._flushModelUpdate(l.currentModel, 16);
                    l.app.renderer.render(l.app.stage);
                    const state = (window.__ACCESSORY_STATE__ || []).map((a) => ({{ ...a }}));
                    const haloVisWithShades = Boolean(l.activeHalo && l.activeHalo.visible);
                    const canvasUrl = document.getElementById('live2d-canvas').toDataURL('image/png');
                    const dbgAfter = await window.setAccessories([], 0);
                    for (let i = 0; i < 4; i++) l._flushModelUpdate(l.currentModel, 16);
                    const haloVisAfterClear = Boolean(l.activeHalo && l.activeHalo.visible);
                    const stateAfterClear = (window.__ACCESSORY_STATE__ || []).length;
                    return {{ state, haloVisWithShades, canvasUrl, dbgAfter, haloVisAfterClear, stateAfterClear, eyeL: l.currentModel._agEyeIdx }};
                }})()""",
                await_promise=True,
            )
            self.assertEqual(len(acc_res["state"]), 8, f"Expected 8 active accessories, got {acc_res['state']}")
            self.assertFalse(acc_res["haloVisWithShades"], "Base glasses haloUrl must be suppressed while eyewear slot is active!")
            for st in acc_res["state"]:
                self.assertTrue(st["visible"], f"Accessory hidden: {st}")
                self.assertGreater(st["w"], 10, f"Accessory width too small: {st}")
                self.assertGreater(st["h"], 10, f"Accessory height too small: {st}")
            shades_st = next(s for s in acc_res["state"] if s["id"] == "neon_shades")
            self.assertGreater(abs(shades_st["rotDeg"]), 0.05, f"Expected eyewear rotation on head tilt, got {shades_st}")
            acc_rgba = Image.open(io.BytesIO(base64.b64decode(acc_res["canvasUrl"].split(",", 1)[1]))).convert("RGBA")
            acc_bleed = sum(1 for yy in range(351, 360) for xx in range(360) if acc_rgba.getpixel((xx, yy))[3] > 10)
            self.assertEqual(acc_bleed, 0, f"Accessories bled {acc_bleed}px into bottom 10px taskbar zone!")
            self.assertEqual(acc_res["dbgAfter"], [])
            self.assertEqual(acc_res["stateAfterClear"], 0)
            self.assertTrue(acc_res["haloVisAfterClear"], "Base glasses haloUrl was not restored after clearing eyewear slot!")

            js_errors = [str(ev.get("params")) for ev in ws.events if ev.get("method") == "Runtime.exceptionThrown"]
            self.assertEqual(js_errors, [], f"Uncaught JS errors: {js_errors}")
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


class TestQuestionBrokerAndSecurity(unittest.TestCase):
    def test_blocking_roundtrip_and_timeout(self) -> None:
        presented: list[dict] = []
        expired: list[str] = []
        broker = mascot_app.QuestionBroker(on_present=presented.append, on_expired=expired.append)
        old_br = mascot_app.LocalMascotHTTPHandler.broker
        mascot_app.LocalMascotHTTPHandler.broker = broker
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def req(method: str, path: str, body: dict | None = None, origin: str | None = None, timeout: float = 5.0):
                raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
                headers = {"Content-Type": "application/json"} if raw is not None else {}
                if origin is not None:
                    headers["Origin"] = origin
                r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=raw, headers=headers, method=method)
                try:
                    with urllib.request.urlopen(r, timeout=timeout) as resp:
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read().decode("utf-8"))

            # Cross-origin blocked on all question & focus endpoints
            st_g, _ = req("GET", "/api/question/active", origin="https://evil.example")
            self.assertEqual(st_g, 403)
            for p in ("/api/question", "/api/question/answer", "/api/focus_input"):
                st_p, _ = req("POST", p, {}, origin="https://evil.example")
                self.assertEqual(st_p, 403, f"Expected 403 for evil Origin on {p}")

            # Concurrent round-trip resolves quickly (<0.5s)
            box: dict = {}
            t0 = time.monotonic()

            def _submit():
                box["st"], box["res"] = req(
                    "POST",
                    "/api/question?wait=1&timeout=5",
                    {"source": "antigravity", "summary": "계속할까요?", "options": ["네", "아니요"]},
                    timeout=8.0,
                )

            th = threading.Thread(target=_submit, daemon=True)
            th.start()
            for _ in range(40):
                st_a, act = req("GET", "/api/question/active")
                if st_a == 200 and act.get("active"):
                    qid = act["active"]["question_id"]
                    st_ans, ans = req("POST", "/api/question/answer", {"question_id": qid, "action": "answer", "text": "네"})
                    self.assertEqual(st_ans, 200)
                    self.assertTrue(ans["resolved"])
                    break
                time.sleep(0.02)
            th.join(timeout=3)
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 0.8)
            self.assertEqual(box["st"], 200)
            self.assertEqual(box["res"]["action"], "answer")
            self.assertEqual(box["res"]["text"], "네")

            # Timeout returns action="timeout" cleanly
            st_to, res_to = req(
                "POST",
                "/api/question?wait=1&timeout=0.5",
                {"source": "codex", "summary": "타임아웃 테스트?"},
                timeout=5.0,
            )
            self.assertEqual(st_to, 200)
            self.assertEqual(res_to["action"], "timeout")
            self.assertEqual(len(expired), 1)
        finally:
            broker.clear_all_skip()
            srv.shutdown()
            srv.server_close()
            mascot_app.LocalMascotHTTPHandler.broker = old_br


class TestInteractiveQuestionHooks(unittest.TestCase):
    def test_extract_question_from_text_and_toast(self) -> None:
        q1 = stop_hook.extract_question_from_text("다음 중 어떤 방식으로 진행할까요?\n1. 자동 실행\n2. 미리보기")
        self.assertIsNotNone(q1)
        self.assertEqual(q1["options"], ["자동 실행", "미리보기"])

        q2 = stop_hook.extract_question_from_text("1. React\n2. Vue\n어느 프레임워크를 원하시나요?")
        self.assertIsNotNone(q2)
        self.assertEqual(q2["options"], ["React", "Vue"])

        q3 = stop_hook.extract_question_from_text("변경 사항을 바로 적용할까요?")
        self.assertIsNotNone(q3)
        self.assertEqual(len(q3["options"]), 2)

        # Code block containing `?` followed by completion statement must NOT trigger
        self.assertIsNone(
            stop_hook.extract_question_from_text("```js\nconst ok = a ? 1 : 0;\n```\n수정을 완료했습니다.")
        )

        # Toast question helper
        tq = nw._detect_toast_question("🟠 Claude Code", "claude", ["승인 필요", "Bash 명령을 실행할까요?"])
        self.assertIsNotNone(tq)
        self.assertEqual(tq["persona"], "claude")
        self.assertEqual(len(tq["questions"][0]["options"]), 2)

    def _run_hook(self, argv: list[str], stdin_obj: dict | None, mock_answer: dict | None) -> str:
        buf = io.StringIO()
        raw_in = json.dumps(stdin_obj, ensure_ascii=False) if stdin_obj is not None else ""
        with mock.patch.object(sys, "argv", ["antigravity_stop_hook.py", *argv]), mock.patch.object(
            sys, "stdin", io.StringIO(raw_in)
        ), mock.patch.object(stop_hook, "is_persona_enabled", return_value=True), mock.patch.object(
            stop_hook, "is_bubble_reply_enabled", return_value=True
        ), mock.patch.object(stop_hook, "ensure_daemon_running", return_value=True), mock.patch.object(
            stop_hook, "ask_daemon_question", return_value=mock_answer
        ), mock.patch.object(sys, "stdout", buf):
            stop_hook.main()
        return buf.getvalue()

    def test_antigravity_pre_tool_use_schema(self) -> None:
        ag_in = {
            "hookEventName": "PreToolUse",
            "toolCall": {
                "name": "ask_question",
                "args": {"questions": [{"question": "어떤 DB를 쓸까요?", "options": ["SQLite", "Postgres"], "is_multi_select": False}]},
            },
        }
        out = json.loads(
            self._run_hook(
                ["--agent", "Antigravity", "--event", "PreToolUse"],
                ag_in,
                {"action": "answer", "answers": {"어떤 DB를 쓸까요?": "SQLite"}, "text": "SQLite"},
            )
        )
        self.assertEqual(set(out.keys()), {"decision", "reason"})
        self.assertEqual(out["decision"], "deny")
        self.assertIn("SQLite", out["reason"])

        out_skip = json.loads(self._run_hook(["--agent", "Antigravity", "--event", "PreToolUse"], ag_in, {"action": "skip"}))
        self.assertEqual(out_skip, {})

    def test_claude_pre_tool_use_permission_and_elicitation_schemas(self) -> None:
        # AskUserQuestion -> updatedInput.answers
        ask_in = {
            "hook_event_name": "PreToolUse",
            "tool_name": "AskUserQuestion",
            "tool_input": {
                "questions": [
                    {
                        "question": "Which framework?",
                        "header": "Framework",
                        "options": [{"label": "React"}, {"label": "Vue"}],
                        "multiSelect": False,
                    }
                ]
            },
        }
        ask_out = json.loads(
            self._run_hook(
                ["--agent", "Claude Code", "--event", "PreToolUse"],
                ask_in,
                {"action": "answer", "answers": {"Which framework?": "React"}},
            )
        )
        self.assertEqual(ask_out["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(ask_out["hookSpecificOutput"]["updatedInput"]["answers"], {"Which framework?": "React"})

        # AskUserQuestion skip -> empty stdout (falls back to native UI)
        self.assertEqual(self._run_hook(["--agent", "Claude Code", "--event", "PreToolUse"], ask_in, {"action": "skip"}), "")

        # ExitPlanMode approve & deny
        plan_in = {"hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "tool_input": {"plan": "1. Edit"}}
        plan_ok = json.loads(self._run_hook(["--agent", "Claude Code", "--event", "PreToolUse"], plan_in, {"action": "approve"}))
        self.assertEqual(plan_ok["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(plan_ok["hookSpecificOutput"]["updatedInput"], {"plan": "1. Edit"})
        plan_no = json.loads(
            self._run_hook(["--agent", "Claude Code", "--event", "PreToolUse"], plan_in, {"action": "deny", "text": "테스트 추가"})
        )
        self.assertEqual(plan_no["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(plan_no["hookSpecificOutput"]["permissionDecisionReason"], "테스트 추가")

        # PermissionRequest on AskUserQuestion -> empty stdout (prevent duplicate prompt)
        self.assertEqual(
            self._run_hook(
                ["--agent", "Claude Code", "--event", "PermissionRequest"],
                {"hook_event_name": "PermissionRequest", "tool_name": "AskUserQuestion", "tool_input": {}},
                {"action": "approve"},
            ),
            "",
        )

        # PermissionRequest on Bash -> decision.behavior only
        perm_ok = json.loads(
            self._run_hook(
                ["--agent", "Claude Code", "--event", "PermissionRequest"],
                {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "pytest"}},
                {"action": "approve"},
            )
        )
        self.assertEqual(perm_ok["hookSpecificOutput"]["decision"], {"behavior": "allow"})

        # Elicitation form coercion
        elic_in = {
            "hook_event_name": "Elicitation",
            "mode": "form",
            "message": "설정 입력",
            "requested_schema": {
                "type": "object",
                "properties": {
                    "confirm": {"type": "boolean", "title": "Confirm"},
                    "retries": {"type": "integer", "title": "Retries"},
                },
            },
        }
        elic_out = json.loads(
            self._run_hook(
                ["--agent", "Claude Code", "--event", "Elicitation"],
                elic_in,
                {"action": "answer", "answers": {"Confirm": "true", "Retries": "3"}},
            )
        )
        self.assertEqual(elic_out["hookSpecificOutput"]["action"], "accept")
        self.assertEqual(elic_out["hookSpecificOutput"]["content"], {"confirm": True, "retries": 3})

    def test_codex_permission_stop_and_installer_idempotency(self) -> None:
        cx_perm = json.loads(
            self._run_hook(
                ["--agent", "Codex", "--event", "PermissionRequest"],
                {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "ls"}},
                {"action": "deny", "text": "차단"},
            )
        )
        dec = cx_perm["hookSpecificOutput"]["decision"]
        self.assertEqual(set(dec.keys()), {"behavior", "message"})
        self.assertEqual(dec["behavior"], "deny")

        cx_stop = json.loads(
            self._run_hook(
                ["--agent", "Codex", "--event", "Stop"],
                {"hook_event_name": "Stop", "last_assistant_message": "계속 진행할까요?"},
                {"action": "answer", "answers": {"계속 진행할까요?": "네, 진행해주세요"}, "text": "네, 진행해주세요"},
            )
        )
        self.assertEqual(cx_stop, {"decision": "block", "reason": "네, 진행해주세요"})

        # Installer idempotency across all 4 config files
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ag_hooks = base / "hooks.json"
            cl_dir = base / ".claude"
            cl_cfg = cl_dir / "settings.json"
            cx_dir = base / ".codex"
            cx_toml = cx_dir / "config.toml"
            cx_hooks = cx_dir / "hooks.json"
            cl_dir.mkdir()
            cx_dir.mkdir()
            cl_cfg.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo user"}]}]}}), encoding="utf-8")
            cx_hooks.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo keep"}]}]}}), encoding="utf-8")
            with mock.patch.object(install_hook, "HOOKS_JSON", ag_hooks), mock.patch.object(
                install_hook, "CLAUDE_DIR", cl_dir
            ), mock.patch.object(install_hook, "CLAUDE_SETTINGS_JSON", cl_cfg), mock.patch.object(
                install_hook, "CODEX_DIR", cx_dir
            ), mock.patch.object(install_hook, "CODEX_CONFIG_TOML", cx_toml), mock.patch.object(
                install_hook, "CODEX_HOOKS_JSON", cx_hooks
            ):
                for _ in range(2):
                    install_hook.install_antigravity(Path("/usr/bin/python3"))
                    install_hook.install_claude_code(Path("/usr/bin/python3"))
                    install_hook.install_codex(Path("/usr/bin/python3"))

            ag_data = json.loads(ag_hooks.read_text(encoding="utf-8"))
            self.assertIn("PreToolUse", ag_data["antigravity-chan-notifier"])
            self.assertIn("Stop", ag_data["antigravity-chan-notifier"])
            cl_data = json.loads(cl_cfg.read_text(encoding="utf-8"))
            self.assertEqual(len(cl_data["hooks"]["PreToolUse"]), 2)  # 1 user + 1 ours
            self.assertEqual(len(cl_data["hooks"]["PermissionRequest"]), 1)
            self.assertEqual(len(cl_data["hooks"]["Elicitation"]), 1)
            self.assertEqual(len(cl_data["hooks"]["Stop"]), 1)
            cx_data = json.loads(cx_hooks.read_text(encoding="utf-8"))
            self.assertEqual(len(cx_data["hooks"]["PermissionRequest"]), 1)
            self.assertEqual(len(cx_data["hooks"]["Stop"]), 2)  # 1 user + 1 ours
            tomllib.loads(cx_toml.read_text(encoding="utf-8"))


class TestUpdater(unittest.TestCase):
    def test_semver_trusted_hosts_and_release_parsing(self) -> None:
        import updater
        from version import APP_VERSION

        self.assertEqual(updater.parse_semver("v1.2.3"), (1, 2, 3))
        self.assertEqual(updater.parse_semver("1.4"), (1, 4, 0))
        self.assertTrue(updater.is_newer_version("v1.2.0", "1.1.0"))
        self.assertFalse(updater.is_newer_version("v1.1.0", "1.1.0"))
        self.assertFalse(updater.is_newer_version("1.0.9", "1.1.0"))

        self.assertTrue(updater.is_trusted_download_url("https://github.com/Simon-Choi-1028/antigravity-chan/releases/download/v1.1.0/AntigravityChanSetup.exe"))
        self.assertTrue(updater.is_trusted_download_url("https://objects.githubusercontent.com/github-production-release-asset/foo.exe"))
        self.assertFalse(updater.is_trusted_download_url("http://github.com/a/b.exe"))
        self.assertFalse(updater.is_trusted_download_url("https://evil.example/AntigravityChanSetup.exe"))

        iss_text = (ROOT / "installer" / "AntigravityChan.iss").read_text(encoding="utf-8")
        self.assertIn(f'#define MyAppVersion "{APP_VERSION}"', iss_text)

        payload = {
            "tag_name": "v1.2.0",
            "name": "v1.2.0 Release",
            "body": "Live2D fixes + auto-update",
            "html_url": "https://github.com/Simon-Choi-1028/antigravity-chan/releases/tag/v1.2.0",
            "assets": [
                {"name": "Evil.exe", "browser_download_url": "https://evil.example/Evil.exe", "size": 999},
                {"name": "AntigravityChanSetup.exe", "browser_download_url": "https://github.com/Simon-Choi-1028/antigravity-chan/releases/download/v1.2.0/AntigravityChanSetup.exe", "size": 2048},
                {"name": "SHA256SUMS.txt", "browser_download_url": "https://github.com/Simon-Choi-1028/antigravity-chan/releases/download/v1.2.0/SHA256SUMS.txt", "size": 90},
            ],
        }
        info = updater.parse_release_payload(payload)
        self.assertIsNotNone(info)
        self.assertEqual(info.version, "1.2.0")
        self.assertTrue(info.installer_url.endswith("/AntigravityChanSetup.exe"))
        self.assertTrue(info.checksum_url.endswith("/SHA256SUMS.txt"))

        cmd = updater.build_silent_installer_cmd(Path("/tmp/AntigravityChanSetup.exe"))
        self.assertIn("/VERYSILENT", cmd)
        self.assertIn("/NORESTART", cmd)

    def test_download_and_verify_installer_sha256_and_pe_guard(self) -> None:
        import hashlib
        import updater

        good_bytes = b"MZ" + (b"\x90" * 2048)
        good_sha = hashlib.sha256(good_bytes).hexdigest()
        sums_txt = f"{good_sha}  AntigravityChanSetup.exe\n"
        self.assertEqual(updater.parse_sha256_sums(sums_txt), good_sha)

        class _FakeResp:
            def __init__(self, raw: bytes, url: str) -> None:
                self._buf = io.BytesIO(raw)
                self._url = url
                self.headers = {"Content-Length": str(len(raw))}

            def geturl(self) -> str:
                return self._url

            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        dl_url = "https://github.com/Simon-Choi-1028/antigravity-chan/releases/download/v1.2.0/AntigravityChanSetup.exe"
        sum_url = "https://github.com/Simon-Choi-1028/antigravity-chan/releases/download/v1.2.0/SHA256SUMS.txt"
        info = updater.ReleaseInfo(
            version="1.2.0",
            tag_name="v1.2.0",
            title="v1.2.0",
            notes="",
            html_url="https://github.com/Simon-Choi-1028/antigravity-chan/releases/tag/v1.2.0",
            installer_url=dl_url,
            checksum_url=sum_url,
            asset_size=len(good_bytes),
        )

        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)
            # 1) Valid PE + matching SHA-256 succeeds
            def _open_ok(req, timeout=0):
                u = req.full_url
                if u == sum_url:
                    return _FakeResp(sums_txt.encode("utf-8"), u)
                return _FakeResp(good_bytes, "https://objects.githubusercontent.com/asset/AntigravityChanSetup.exe")

            with mock.patch("urllib.request.urlopen", side_effect=_open_ok):
                out = updater.download_and_verify_installer(info, dest_dir=dest)
            self.assertTrue(out.is_file())
            self.assertEqual(out.read_bytes(), good_bytes)

            # 2) Corrupted SHA-256 fails and removes .part
            def _open_bad_sha(req, timeout=0):
                u = req.full_url
                if u == sum_url:
                    return _FakeResp(("0" * 64 + "  AntigravityChanSetup.exe\n").encode("utf-8"), u)
                return _FakeResp(good_bytes, "https://objects.githubusercontent.com/asset/AntigravityChanSetup.exe")

            with mock.patch("urllib.request.urlopen", side_effect=_open_bad_sha):
                with self.assertRaises(RuntimeError):
                    updater.download_and_verify_installer(info, dest_dir=dest / "badsha")
            self.assertEqual(list((dest / "badsha").glob("*.part")), [])

            # 3) Non-PE file (missing MZ magic) rejected
            bad_pe = b"<html>404</html>" * 200
            bad_pe_sha = hashlib.sha256(bad_pe).hexdigest()

            def _open_bad_pe(req, timeout=0):
                u = req.full_url
                if u == sum_url:
                    return _FakeResp(f"{bad_pe_sha}  AntigravityChanSetup.exe\n".encode("utf-8"), u)
                return _FakeResp(bad_pe, "https://objects.githubusercontent.com/asset/AntigravityChanSetup.exe")

            with mock.patch("urllib.request.urlopen", side_effect=_open_bad_pe):
                with self.assertRaises(RuntimeError):
                    updater.download_and_verify_installer(info, dest_dir=dest / "badpe")


class TestNotificationHubAndCLI(unittest.TestCase):
    def test_duration_quiet_hours_and_gate(self) -> None:
        import datetime as dt
        import notification_hub as nh

        self.assertEqual(nh.parse_duration_spec("10m"), 600)
        self.assertEqual(nh.parse_duration_spec("90s"), 90)
        self.assertEqual(nh.parse_duration_spec("1h30m"), 5400)
        self.assertEqual(nh.parse_duration_spec("25:00"), 1500)
        self.assertEqual(nh.parse_duration_spec(45), 45)

        self.assertTrue(nh.is_in_quiet_hours(dt.time(23, 30), "23:00", "08:00"))
        self.assertTrue(nh.is_in_quiet_hours(dt.time(6, 15), "23:00", "08:00"))
        self.assertFalse(nh.is_in_quiet_hours(dt.time(12, 0), "23:00", "08:00"))
        self.assertTrue(nh.is_in_quiet_hours(dt.time(10, 0), "09:00", "17:00"))
        self.assertFalse(nh.is_in_quiet_hours(dt.time(18, 0), "09:00", "17:00"))

        base_cfg = {
            "dnd_enabled": False,
            "dnd_until_epoch": 0.0,
            "dnd_fullscreen": True,
            "quiet_hours_enabled": False,
            "quiet_hours_start": "23:00",
            "quiet_hours_end": "08:00",
            "muted_apps": ["NoisyApp"],
            "muted_keywords": ["광고"],
            "priority_keywords": ["긴급"],
        }
        self.assertEqual(
            nh.evaluate_notification_gate({"app_name": "NoisyApp", "summary": "hi"}, base_cfg, fullscreen_checker=lambda: False),
            (False, "muted_app"),
        )
        self.assertEqual(
            nh.evaluate_notification_gate({"app_name": "Chat", "summary": "특가 광고입니다"}, base_cfg, fullscreen_checker=lambda: False),
            (False, "muted_keyword"),
        )
        dnd_cfg = dict(base_cfg, dnd_enabled=True)
        self.assertEqual(
            nh.evaluate_notification_gate({"app_name": "Chat", "summary": "안녕"}, dnd_cfg, fullscreen_checker=lambda: False),
            (False, "dnd"),
        )
        self.assertEqual(
            nh.evaluate_notification_gate({"app_name": "Ops", "summary": "긴급 장애 발생"}, dnd_cfg, fullscreen_checker=lambda: False),
            (True, "priority"),
        )
        self.assertEqual(
            nh.evaluate_notification_gate({"app_name": "Ops", "summary": "info", "priority": True}, dnd_cfg, fullscreen_checker=lambda: False),
            (True, "priority"),
        )
        qh_cfg = dict(base_cfg, quiet_hours_enabled=True)
        self.assertEqual(
            nh.evaluate_notification_gate(
                {"app_name": "Chat", "summary": "hi"},
                qh_cfg,
                now_dt=dt.datetime(2026, 12, 29, 2, 0),
                fullscreen_checker=lambda: False,
            ),
            (False, "quiet_hours"),
        )
        self.assertEqual(
            nh.evaluate_notification_gate({"app_name": "Chat", "summary": "hi", "source": "messengers"}, base_cfg, fullscreen_checker=lambda: True),
            (False, "fullscreen"),
        )
        self.assertEqual(
            nh.evaluate_notification_gate({"app_name": "Timer", "summary": "done", "source": "timers"}, base_cfg, fullscreen_checker=lambda: True),
            (True, ""),
        )

    def test_history_store_and_scheduler(self) -> None:
        import datetime as dt
        import notification_hub as nh

        with tempfile.TemporaryDirectory() as td:
            hpath = Path(td) / "history.json"
            store = nh.NotificationHistoryStore(hpath, max_items=3)
            store.record({"source": "messengers", "app_name": "Discord", "summary": "m1"})
            store.record({"source": "mail_calendar", "app_name": "Outlook", "summary": "m2"}, suppressed=True, reason="dnd")
            store.record({"source": "timers", "app_name": "타이머", "summary": "m3"})
            store.record({"source": "dev_tools", "app_name": "VS Code", "summary": "m4"})

            reloaded = nh.NotificationHistoryStore(hpath, max_items=3)
            items = reloaded.list_items()
            self.assertEqual([it["summary"] for it in items], ["m4", "m3", "m2"])
            self.assertTrue(items[2]["suppressed"])
            self.assertEqual(items[2]["suppress_reason"], "dnd")
            self.assertEqual(len(reloaded.list_items(source="timers")), 1)
            self.assertEqual(len(reloaded.list_items(query="outlook")), 1)
            reloaded.clear()
            self.assertEqual(reloaded.list_items(), [])

        events: list[dict] = []
        patches: list[dict] = []
        settings: dict = {
            "sources": dict(nh.DEFAULT_HUB_SOURCES),
            "monitor_battery": True,
            "battery_threshold": 20,
            "watched_processes": ["blender.exe"],
            "alarms": [{"id": "a1", "time": "09:30", "label": "스탠드업", "repeat": "once", "enabled": True}],
        }
        proc_state = {"procs": {"blender.exe", "python3"}}
        bat_state = {"val": {"percent": 15, "charging": False}}

        def _patch(p: dict) -> None:
            patches.append(p)
            settings.update(p)

        sched = nh.HubScheduler(
            on_notify=events.append,
            get_settings=lambda: dict(settings),
            on_patch_settings=_patch,
            process_lister=lambda: set(proc_state["procs"]),
            battery_reader=lambda: bat_state["val"],
            ram_reader=lambda: 50.0,
            disk_reader=lambda: 100.0,
        )
        # Seed watched process, trigger low battery & alarm
        sched.tick(now_dt=dt.datetime(2026, 12, 29, 9, 30), force_sys_check=True)
        self.assertTrue(any(e["source"] == "timers" and "스탠드업" in e["summary"] for e in events))
        self.assertTrue(any(e["source"] == "pc_monitor" and "배터리 15%" in e["title_text"] for e in events))
        self.assertFalse(settings["alarms"][0]["enabled"])

        # Watched process exit
        events.clear()
        proc_state["procs"] = {"python3"}
        sched.tick(now_dt=dt.datetime(2026, 12, 29, 9, 31), force_sys_check=True)
        self.assertTrue(any("blender.exe" in e["summary"] for e in events))

        # Countdown timer completion
        events.clear()
        sched.start_timer(1, "테스트 타이머")
        with sched._lock:
            sched._timer_last_mono -= 2.0
        sched.tick(now_dt=dt.datetime(2026, 12, 29, 9, 32))
        self.assertTrue(any("테스트 타이머" in e["summary"] for e in events))

        # Pomodoro focus -> break transition with auto_dnd patch
        events.clear()
        patches.clear()
        sched.start_pomodoro(25, 5, auto_dnd=True)
        self.assertTrue(any(p.get("dnd_enabled") is True for p in patches))
        with sched._lock:
            sched._pomo_last_mono -= (25 * 60 + 2.0)
        sched.tick(now_dt=dt.datetime(2026, 12, 29, 9, 33))
        self.assertEqual(sched.get_state()["pomodoro"]["phase"], "break")
        self.assertTrue(any(p.get("dnd_enabled") is False for p in patches))
        self.assertTrue(any("쉬어요" in e["summary"] for e in events))

    def test_http_webhook_timers_history_and_cli_runner(self) -> None:
        import cli_runner
        import notification_hub as nh

        sigs = mascot_app.BridgeSignals()
        events: list[dict] = []
        patches: list[dict] = []
        _connect_direct(sigs.notify_received, events.append)
        _connect_direct(sigs.settings_changed, patches.append)

        with tempfile.TemporaryDirectory() as td:
            store = nh.NotificationHistoryStore(Path(td) / "hist.json")
            store.record({"source": "cli_webhook", "app_name": "CI", "summary": "seeded"})
            sched = nh.HubScheduler(on_notify=events.append, get_settings=lambda: {"sources": dict(nh.DEFAULT_HUB_SOURCES)})

            old_sig = mascot_app.LocalMascotHTTPHandler.signals
            old_hist = mascot_app.LocalMascotHTTPHandler.history
            old_sched = mascot_app.LocalMascotHTTPHandler.scheduler
            old_gs = mascot_app.LocalMascotHTTPHandler.get_settings
            mascot_app.LocalMascotHTTPHandler.signals = sigs
            mascot_app.LocalMascotHTTPHandler.history = store
            mascot_app.LocalMascotHTTPHandler.scheduler = sched
            mascot_app.LocalMascotHTTPHandler.get_settings = lambda: {"sources": dict(nh.DEFAULT_HUB_SOURCES), "alarms": []}

            srv = mascot_app.ReusableThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
            port = srv.server_address[1]
            base = f"http://127.0.0.1:{port}"
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                # 1) Cross-origin webhook blocked with 403
                bad_req = urllib.request.Request(
                    f"{base}/api/webhook",
                    data=b'{"summary":"evil"}',
                    headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=2)
                self.assertEqual(ctx.exception.code, 403)

                # 2) Valid JSON webhook + plain text webhook
                r1 = urllib.request.urlopen(
                    urllib.request.Request(
                        f"{base}/api/webhook",
                        data=json.dumps({"app": "Deploy", "summary": "성공"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    ),
                    timeout=2,
                )
                self.assertEqual(r1.status, 200)
                r2 = urllib.request.urlopen(
                    urllib.request.Request(
                        f"{base}/api/webhook",
                        data="간단 텍스트 알림".encode("utf-8"),
                        headers={"Content-Type": "text/plain"},
                        method="POST",
                    ),
                    timeout=2,
                )
                self.assertEqual(r2.status, 200)
                self.assertEqual(events[0]["app_name"], "Deploy")
                self.assertEqual(events[1]["summary"], "간단 텍스트 알림")

                # 3) /api/timers start + GET + cancel
                tr = json.loads(
                    urllib.request.urlopen(
                        urllib.request.Request(
                            f"{base}/api/timers",
                            data=json.dumps({"action": "start_timer", "duration": "2m", "label": "컵라면"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        ),
                        timeout=2,
                    ).read().decode("utf-8")
                )
                self.assertTrue(tr["timer"]["active"])
                self.assertEqual(tr["timer"]["label"], "컵라면")
                tg = json.loads(urllib.request.urlopen(f"{base}/api/timers", timeout=2).read().decode("utf-8"))
                self.assertTrue(tg["timer"]["active"])

                # 4) /api/history + clear
                hg = json.loads(urllib.request.urlopen(f"{base}/api/history", timeout=2).read().decode("utf-8"))
                self.assertEqual(len(hg["items"]), 1)
                urllib.request.urlopen(urllib.request.Request(f"{base}/api/history/clear", data=b"{}", method="POST"), timeout=2)
                self.assertEqual(store.list_items(), [])

                # 5) cli_runner commands
                events.clear()
                patches.clear()
                self.assertEqual(cli_runner.run_cli(["--notify", "CLI 테스트", "--app", "Script"], root_dir=ROOT, base_url=base, auto_spawn=False), 0)
                self.assertEqual(events[-1]["summary"], "CLI 테스트")
                self.assertEqual(cli_runner.run_cli(["--timer", "3m", "--label", "휴식"], root_dir=ROOT, base_url=base, auto_spawn=False), 0)
                self.assertEqual(sched.get_state()["timer"]["label"], "휴식")
                self.assertEqual(cli_runner.run_cli(["--dnd", "30m"], root_dir=ROOT, base_url=base, auto_spawn=False), 0)
                self.assertTrue(patches[-1]["dnd_enabled"])

                # 6) cli_runner --run exit 0 vs exit 2
                events.clear()
                rc_ok = cli_runner.run_cli(
                    ["--run", "--label", "성공작업", "--", sys.executable, "-c", "import sys; sys.exit(0)"],
                    root_dir=ROOT,
                    base_url=base,
                    auto_spawn=False,
                )
                self.assertEqual(rc_ok, 0)
                self.assertEqual(events[-1]["mood"], "happy")
                rc_fail = cli_runner.run_cli(
                    ["--run", "--label", "실패작업", "--", sys.executable, "-c", "import sys; sys.exit(2)"],
                    root_dir=ROOT,
                    base_url=base,
                    auto_spawn=False,
                )
                self.assertEqual(rc_fail, 2)
                self.assertEqual(events[-1]["mood"], "panic")
                self.assertIn("코드 2", events[-1]["summary"])
            finally:
                srv.shutdown()
                srv.server_close()
                mascot_app.LocalMascotHTTPHandler.signals = old_sig
                mascot_app.LocalMascotHTTPHandler.history = old_hist
                mascot_app.LocalMascotHTTPHandler.scheduler = old_sched
                mascot_app.LocalMascotHTTPHandler.get_settings = old_gs


class TestFluentControlPanel(unittest.TestCase):
    def test_theme_helpers_and_qss(self) -> None:
        import control_panel as cp

        self.assertEqual(cp.resolve_effective_theme("dark"), "dark")
        self.assertEqual(cp.resolve_effective_theme("light"), "light")
        self.assertIn(cp.resolve_effective_theme("system"), ("dark", "light"))

        qss_dark = cp.build_fluent_qss("dark", "#60CDFF")
        self.assertIn("#202020", qss_dark)
        self.assertIn("#2B2B2B", qss_dark)
        self.assertIn("#60CDFF", qss_dark)

        qss_light = cp.build_fluent_qss("light", "#0067C0")
        self.assertIn("#F3F3F3", qss_light)
        self.assertIn("#FBFBFB", qss_light)
        self.assertIn("#0067C0", qss_light)

        self.assertFalse(cp.apply_win11_window_chrome(0, True))

    def test_offscreen_control_panel_widgets(self) -> None:
        from PySide6 import QtCore
        if getattr(QtCore.Signal, "__name__", "") == "_FakeSignal":
            self.skipTest("Real PySide6 not installed in this environment")

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        import control_panel as cp
        import notification_hub as nh

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        settings: dict = {
            "theme_mode": "dark",
            "model_mode": "random",
            "framing_mode": "bust",
            "motion_mode": "random",
            "monitor_mode": "display:1",
            "mascot_scale": 100,
            "accessories": [],
            "duration_ms": 12000,
            "voice_enabled": True,
            "voice_volume": 75,
            "dnd_enabled": False,
            "dnd_until_epoch": 0.0,
            "dnd_fullscreen": True,
            "quiet_hours_enabled": False,
            "quiet_hours_start": "23:00",
            "quiet_hours_end": "08:00",
            "muted_apps": [],
            "muted_keywords": [],
            "priority_keywords": ["긴급"],
            "alarms": [],
            "monitor_battery": True,
            "battery_threshold": 20,
            "monitor_resources": False,
            "ram_threshold": 92,
            "disk_threshold_gb": 5,
            "watched_processes": [],
            "sources": dict(nh.DEFAULT_HUB_SOURCES),
        }
        models = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))["models"]
        mock_monitors = [
            {"id": "display:1", "number": 1, "label": "디스플레이 1 (1920×1080 · 주 디스플레이)", "is_primary": True},
            {"id": "display:2", "number": 2, "label": "디스플레이 2 (2560×1440)", "is_primary": False},
        ]
        with tempfile.TemporaryDirectory() as td:
            store = nh.NotificationHistoryStore(Path(td) / "hist.json")
            store.record({"source": "messengers", "app_name": "Slack", "summary": "안녕하세요"})
            sched = nh.HubScheduler(on_notify=lambda _p: None, get_settings=lambda: dict(settings))
            panel = cp.ControlPanelWindow(
                get_models=lambda: models,
                get_settings=lambda: dict(settings),
                on_patch_settings=lambda p: settings.update(p),
                on_trigger=lambda _p: None,
                get_monitors=lambda: list(mock_monitors),
                get_accessory_catalog=mascot_app.load_accessory_catalog,
                root_dir=ROOT,
                models_dir=ROOT / "models",
                motions=mascot_app.MOTIONS,
                source_items=mascot_app.SOURCE_MENU_ITEMS,
                autostart_cmd="python mascot_app.py",
                app_version="1.5.1",
                history_store=store,
                scheduler=sched,
            )
            try:
                self.assertFalse(cp.draw_fluent_icon("bell", "#60CDFF").isNull())
                self.assertFalse(cp.draw_fluent_icon("monitor", "#60CDFF").isNull())
                self.assertFalse(cp.draw_fluent_icon("sparkle", "#60CDFF").isNull())
                panel.show()
                for idx in range(6):
                    panel.open_page(idx)
                    self.assertEqual(panel.stack.currentIndex(), idx)

                panel.open_page("mascot")
                self.assertEqual(len(panel._acc_cards), 12)
                orig_cards = list(panel._acc_cards)
                panel._on_accessory_clicked("fubuking_crown")
                app.processEvents()
                self.assertEqual(settings["accessories"], ["fubuking_crown"])
                # Cards reused in-place (zero top-level HWND teardown/recreation!)
                self.assertIs(panel._acc_cards[0], orig_cards[0])
                panel._on_accessory_clicked("head_sukonbu")
                app.processEvents()
                self.assertEqual(settings["accessories"], ["head_sukonbu"])
                panel._on_accessory_clicked("kitsune_mask")
                app.processEvents()
                self.assertEqual(set(settings["accessories"]), {"head_sukonbu", "kitsune_mask"})
                panel._on_accessory_preset(["gold_glasses", "fox_whiskers", "gamer_mic"])
                app.processEvents()
                self.assertEqual(set(settings["accessories"]), {"gold_glasses", "fox_whiskers", "gamer_mic"})
                panel._on_clear_accessories()
                app.processEvents()
                self.assertEqual(settings["accessories"], [])

                # Card click deferral via QTimer.singleShot(0, ...)
                panel._acc_cards[0].clicked.emit("fubuking_crown")
                app.processEvents()
                self.assertEqual(settings["accessories"], ["fubuking_crown"])
                panel._on_clear_accessories()
                app.processEvents()

                self.assertEqual(panel.cmb_monitor.count(), 3)
                self.assertEqual(panel.cmb_monitor.itemData(0), "display:1")
                self.assertEqual(panel.cmb_monitor.itemData(1), "display:2")
                self.assertEqual(panel.cmb_monitor.itemData(2), "all")
                panel.cmb_monitor.setCurrentIndex(1)
                self.assertEqual(settings["monitor_mode"], "display:2")

                panel.sld_scale.setValue(125)
                self.assertEqual(settings["mascot_scale"], 125)
                self.assertEqual(panel.lbl_scale.text(), "125%")

                panel.sw_dnd.setChecked(True)
                self.assertTrue(panel.sw_dnd.isChecked())

                panel.open_page("timers")
                panel.txt_alarm_time.setText("09:00")
                panel.txt_alarm_label.setText("회의")
                panel._add_alarm()
                app.processEvents()
                self.assertEqual(len(settings["alarms"]), 1)
                panel._delete_alarm(settings["alarms"][0]["id"])
                app.processEvents()
                self.assertEqual(len(settings["alarms"]), 0)

                panel._start_quick_timer(60, "테스트")
                self.assertTrue(sched.get_state()["timer"]["active"])
                panel._cancel_timer()
                self.assertFalse(sched.get_state()["timer"]["active"])

                settings["theme_mode"] = "light"
                panel.apply_theme()
                self.assertEqual(panel._current_theme, "light")
                settings["theme_mode"] = "dark"
                panel.apply_theme()
                self.assertEqual(panel._current_theme, "dark")

                panel.set_update_available("2.0.0")
                self.assertIn("2.0.0", panel.btn_update.text())
                panel.set_update_available(None)
                self.assertEqual(panel.btn_update.text(), "업데이트 확인")
            finally:
                panel.close()
                panel.deleteLater()


class TestStabilityAndConcurrencyFixes(unittest.TestCase):
    def test_win32_64bit_ctypes_signatures_and_invalid_handle(self) -> None:
        import ctypes
        from unittest import mock
        import control_panel as cp
        import notification_hub as nh

        # Verify _norm_win32_handle preserves 64-bit pointers (> 32-bit)
        hi_hwnd = 0x0000024012345678
        self.assertEqual(nh._norm_win32_handle(hi_hwnd), hi_hwnd)
        self.assertEqual(nh._norm_win32_handle(-1), 0xFFFFFFFFFFFFFFFF)

        class _FakeFn:
            def __init__(self, rv=0):
                self.argtypes = None
                self.restype = None
                self.rv = rv
                self.calls = []

            def __call__(self, *args):
                self.calls.append(args)
                return self.rv

        fake_dwm_set = _FakeFn(0)
        fake_dwmapi = type("FakeDwmapi", (), {"DwmSetWindowAttribute": fake_dwm_set})()
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", type("W", (), {"dwmapi": fake_dwmapi})(), create=True):
            self.assertTrue(cp.apply_win11_window_chrome(hi_hwnd, True))
        self.assertIsNotNone(fake_dwm_set.argtypes)
        self.assertEqual(fake_dwm_set.calls[0][0], hi_hwnd)

        # Verify list_running_process_names rejects INVALID_HANDLE_VALUE (-1 -> 0xFFFFFFFFFFFFFFFF) without calling Process32FirstW
        fake_snap = _FakeFn(-1)
        fake_first = _FakeFn(0)
        fake_next = _FakeFn(0)
        fake_close = _FakeFn(1)
        fake_k32 = type("FakeK32", (), {
            "GetSystemPowerStatus": _FakeFn(0),
            "GlobalMemoryStatusEx": _FakeFn(0),
            "CreateToolhelp32Snapshot": fake_snap,
            "Process32FirstW": fake_first,
            "Process32NextW": fake_next,
            "CloseHandle": fake_close,
        })()
        fake_u32 = type("FakeU32", (), {
            "GetForegroundWindow": _FakeFn(0),
            "GetClassNameW": _FakeFn(0),
            "GetWindowThreadProcessId": _FakeFn(0),
            "GetWindowRect": _FakeFn(0),
            "MonitorFromWindow": _FakeFn(0),
            "GetMonitorInfoW": _FakeFn(0),
        })()
        old_cache = nh._WIN32_HUB_APIS_CACHE
        nh._WIN32_HUB_APIS_CACHE = None
        try:
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", type("W", (), {"kernel32": fake_k32, "user32": fake_u32})(), create=True):
                self.assertEqual(nh.list_running_process_names(), set())
            self.assertEqual(fake_first.calls, [])
            self.assertEqual(fake_close.calls, [])
        finally:
            nh._WIN32_HUB_APIS_CACHE = old_cache

    def test_safe_stdio_none_and_cp949_fallback(self) -> None:
        import cli_runner
        import antigravity_stop_hook as hook

        orig_out, orig_err = sys.stdout, sys.stderr
        try:
            sys.stdout = None  # type: ignore[assignment]
            sys.stderr = None  # type: ignore[assignment]
            cli_runner._ensure_safe_stdio()
            self.assertIsNotNone(sys.stdout)
            self.assertIsNotNone(sys.stderr)

            class _Cp949Stream:
                def __init__(self) -> None:
                    self.buf = ""

                def write(self, s: str) -> int:
                    s.encode("cp949")
                    self.buf += s
                    return len(s)

                def flush(self) -> None:
                    pass

            cp_stream = _Cp949Stream()
            sys.stdout = cp_stream  # type: ignore[assignment]
            hook._safe_emit_json_str(json.dumps({"decision": "deny", "reason": "후부키 🌽✨"}, ensure_ascii=False))
            parsed = json.loads(cp_stream.buf)
            self.assertEqual(parsed["reason"], "후부키 🌽✨")
        finally:
            sys.stdout = orig_out
            sys.stderr = orig_err

    def test_updater_and_iss_single_relaunch_and_closeup_registry(self) -> None:
        import updater

        cmd = updater.build_silent_installer_cmd(Path("AntigravityChanSetup.exe"))
        self.assertIn("/VERYSILENT", cmd)
        self.assertIn("/CLOSEAPPLICATIONS", cmd)
        self.assertNotIn("/RESTARTAPPLICATIONS", cmd)

        iss_txt = (ROOT / "installer" / "AntigravityChan.iss").read_text(encoding="utf-8")
        self.assertIn("RestartApplications=no", iss_txt)
        self.assertIn('MyAppVersion "1.5.1"', iss_txt)

        reg = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))["models"]
        self.assertEqual(len(reg), 3)
        for m in reg:
            self.assertIn("closeupFraming", m)
            self.assertGreater(m["closeupFraming"]["scaleMul"], m["framing"]["scaleMul"])

    def test_e2e_concurrent_accessories_and_closeup_framing(self) -> None:
        chrome_bin = shutil.which("google-chrome")
        if sys.platform != "linux" or not chrome_bin:
            self.skipTest("Headless Chrome WebGL E2E runs on Linux with google-chrome")
        reg_models = json.loads((ROOT / "models" / "registry.json").read_text(encoding="utf-8"))["models"]
        by_id = {m["id"]: m for m in reg_models}
        acc_cat = mascot_app.load_accessory_catalog()
        by_acc = {a["id"]: a for a in acc_cat["accessories"]}

        old_sig = mascot_app.LocalMascotHTTPHandler.signals
        old_gm = mascot_app.LocalMascotHTTPHandler.get_models
        mascot_app.LocalMascotHTTPHandler.signals = mascot_app.BridgeSignals()
        mascot_app.LocalMascotHTTPHandler.get_models = staticmethod(lambda: reg_models)

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), mascot_app.LocalMascotHTTPHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        tmp_prof = tempfile.mkdtemp(prefix="ag_race_e2e_")
        proc = subprocess.Popen(
            [
                chrome_bin,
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
        ws: _SimpleCDPClient | None = None
        try:
            dt_port = None
            deadline = time.time() + 15
            while time.time() < deadline:
                pf = Path(tmp_prof) / "DevToolsActivePort"
                if pf.exists() and pf.read_text().strip():
                    dt_port = int(pf.read_text().splitlines()[0])
                    break
                time.sleep(0.1)
            self.assertIsNotNone(dt_port, "DevToolsActivePort missing")
            targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{dt_port}/json/list", timeout=5).read())
            page = next(t for t in targets if t.get("type") == "page")
            ws = _SimpleCDPClient(page["webSocketDebuggerUrl"])
            ws.call("Runtime.enable")
            for _ in range(80):
                if ws.eval_js("Boolean(window.__MASCOT_READY__)"):
                    break
                time.sleep(0.15)
            else:
                self.fail("index.html did not become ready")

            base = {
                "model": by_id["fubuki-live2d"],
                "mood": "happy",
                "motion": "taskbar_bust_lean",
                "bubble_side": "left",
                "anchor": "bottom",
                "summary": "경합 테스트",
                "duration_ms": 0,
                "play_voice": False,
                "mascot_scale": 100,
            }
            # 1) Compare bust vs closeup ("full") framing eye distance & zero taskbar bleed
            ws.eval_js(f"window.showMascot({json.dumps(dict(base, framing_mode='bust'))})", await_promise=True)
            time.sleep(0.25)
            bust_info = ws.eval_js("""(() => {
                const l = window.__DEBUG_CTRLS__.live2dCtrl;
                const m = l.currentModel;
                const p = l._findEyeDrawableIndices(m);
                const bR = m.internalModel.getDrawableBounds(p.idxR);
                const bL = m.internalModel.getDrawableBounds(p.idxL);
                const pR = l.app.stage.toLocal(new window.PIXI.Point(bR.x + bR.width * 0.5, bR.y + bR.height * 0.5), m);
                const pL = l.app.stage.toLocal(new window.PIXI.Point(bL.x + bL.width * 0.5, bL.y + bL.height * 0.5), m);
                return { mode: l.framingMode, scale: m.scale.x, eyeDist: Math.hypot(pR.x - pL.x, pR.y - pL.y) };
            })()""")

            ws.eval_js(f"window.showMascot({json.dumps(dict(base, framing_mode='full'))})", await_promise=True)
            time.sleep(0.25)
            close_info = ws.eval_js("""(() => {
                const l = window.__DEBUG_CTRLS__.live2dCtrl;
                const m = l.currentModel;
                l._flushModelUpdate(m, 16);
                l.app.renderer.render(l.app.stage);
                const p = l._findEyeDrawableIndices(m);
                const bR = m.internalModel.getDrawableBounds(p.idxR);
                const bL = m.internalModel.getDrawableBounds(p.idxL);
                const pR = l.app.stage.toLocal(new window.PIXI.Point(bR.x + bR.width * 0.5, bR.y + bR.height * 0.5), m);
                const pL = l.app.stage.toLocal(new window.PIXI.Point(bL.x + bL.width * 0.5, bL.y + bL.height * 0.5), m);
                return {
                    mode: l.framingMode,
                    scale: m.scale.x,
                    eyeDist: Math.hypot(pR.x - pL.x, pR.y - pL.y),
                    png: document.getElementById('live2d-canvas').toDataURL('image/png')
                };
            })()""")
            self.assertEqual(close_info["mode"], "closeup")
            self.assertGreater(close_info["eyeDist"], bust_info["eyeDist"] * 1.12, f"closeup did not zoom in: bust={bust_info} close={close_info}")

            _, b64_c = close_info["png"].split(",", 1)
            c_rgba = Image.open(io.BytesIO(base64.b64decode(b64_c))).convert("RGBA")
            top_alpha = sum(1 for yy in range(0, 6) for xx in range(360) if c_rgba.getpixel((xx, yy))[3] > 20)
            bot_bleed = sum(1 for yy in range(351, 360) for xx in range(360) if c_rgba.getpixel((xx, yy))[3] > 10)
            self.assertEqual(bot_bleed, 0, f"closeup bled onto taskbar: {bot_bleed}")
            self.assertLess(top_alpha, 200, f"closeup clipped fox ears heavily at top: {top_alpha}")

            # 2) Rapid concurrent setAccessories + summaryMsg update must leave exact final state with zero orphans
            set1 = [by_acc["fubuking_crown"], by_acc["neon_shades"], by_acc["fox_burger"]]
            set2 = [by_acc["head_sukonbu"], by_acc["suzu_bell"]]
            final_state = ws.eval_js(
                f"""(async () => {{
                    const p1 = window.setAccessories({json.dumps(set1)}, 0, "첫 번째");
                    const p2 = window.setAccessories({json.dumps(set2)}, 0, "두 번째 완료!");
                    const p3 = window.setAccessories([], 0, "모두 해제!");
                    await Promise.all([p1, p2, p3]);
                    const l = window.__DEBUG_CTRLS__.live2dCtrl;
                    const orphanCount = l.app.stage.children.filter((c) => c && c._agAccId).length;
                    return {{
                        orphanCount,
                        activeLen: l.activeAccessories.length,
                        summary: document.getElementById('summary-text').textContent,
                    }};
                }})()""",
                await_promise=True,
            )
            self.assertEqual(final_state["orphanCount"], 0, f"Orphan accessory sprites left on stage: {final_state}")
            self.assertEqual(final_state["activeLen"], 0)
            self.assertEqual(final_state["summary"], "모두 해제!")

            # 3) Concurrent showMascot calls settle strictly on the last model
            p_fast = dict(base, model=by_id["fubuki-kurokami-live2d"], summary="최종 쿠로카미")
            last_state = ws.eval_js(
                f"""(async () => {{
                    const a = window.showMascot({json.dumps(dict(base, model=by_id['fubuki-live2d']))});
                    const b = window.showMascot({json.dumps(dict(base, model=by_id['fubuki-glasses-live2d']))});
                    const c = window.showMascot({json.dumps(p_fast)});
                    await Promise.all([a, b, c]);
                    return window.__DEBUG_STATE__();
                }})()""",
                await_promise=True,
            )
            self.assertEqual(last_state["currentModelId"], "fubuki-kurokami-live2d")

            js_errors = [str(ev.get("params")) for ev in ws.events if ev.get("method") == "Runtime.exceptionThrown"]
            self.assertEqual(js_errors, [], f"Uncaught JS errors: {js_errors}")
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


if __name__ == "__main__":
    unittest.main()
