"""
Antigravity-chan Multi-Style / Multi-Motion Desktop Mascot App
- Transparent always-on-top PySide6 + QtWebEngine overlay (2D, 3D GLB/Three.js, Pixel, Gekkiga)
- Stays hidden in the Windows System Tray until triggered by Antigravity Stop hook or HTTP/CLI
- Pops in at a random monitor coordinate / screen edge with 8 diverse entrance motions (Silent)
"""
from __future__ import annotations

import sys
from pathlib import Path

# Ultra-fast frozen `--hook` entry point (before heavy PySide6 imports!)
if "--hook" in sys.argv:
    sys.argv.remove("--hook")
    _bundle = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    _hook_dir = str(_bundle / "hooks")
    if _hook_dir not in sys.path:
        sys.path.insert(0, _hook_dir)
    import antigravity_stop_hook
    antigravity_stop_hook.main()
    sys.exit(0)

import ctypes
import functools
import http.server
import json
import os
import random
import socket
import struct
import subprocess
import threading
import time
import urllib.parse
from typing import Any, Callable

# Ensure sibling modules in app/ are importable regardless of cwd
APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from notification_watcher import WindowsNotificationWatcher

# Enable smooth 120 FPS WebGL for 2D/3D models inside transparent QtWebEngine
_req_flags = (
    "--enable-webgl --ignore-gpu-blocklist --autoplay-policy=no-user-gesture-required "
    "--disable-frame-rate-limit --disable-gpu-vsync --enable-gpu-rasterization"
)
_cur_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
for _fl in _req_flags.split():
    if _fl not in _cur_flags:
        _cur_flags = f"{_cur_flags} {_fl}".strip()
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = _cur_flags

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QCursor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon

ROOT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
IS_FROZEN = getattr(sys, "frozen", False)
USER_DATA_DIR = (Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Antigravity-chan") if IS_FROZEN else ROOT_DIR
WEB_DIR = ROOT_DIR / "app" / "web"
MODELS_DIR = ROOT_DIR / "models"
CUSTOM_MODELS_DIR = USER_DATA_DIR / "custom_models" if IS_FROZEN else MODELS_DIR
REGISTRY_PATH = MODELS_DIR / "registry.json"
SETTINGS_PATH = USER_DATA_DIR / "settings.json"
WEB_CONSOLE_LOG = USER_DATA_DIR / "hooks" / "web_console.log"
APP_ERROR_LOG = USER_DATA_DIR / "hooks" / "app_error.log"
HOST = "127.0.0.1"
PORT = 47821

WINDOW_W = 640
WINDOW_H_BUST = 380
WINDOW_H_FULL = 560
WINDOW_H = WINDOW_H_BUST

# Win32 click-through constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_CLICK_FLAGS = SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
VK_LBUTTON = 0x01

# Thread-safe RAM cache for static assets (models/vendor/textures)
_FILE_CACHE: dict[Path, tuple[float, str, bytes]] = {}
_FILE_CACHE_LOCK = threading.Lock()


def clear_file_cache() -> None:
    with _FILE_CACHE_LOCK:
        _FILE_CACHE.clear()


def _warm_asset_cache() -> None:
    targets: list[Path] = []
    for base in (MODELS_DIR, ROOT_DIR / "assets" / "meshy_live2d"):
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".json", ".moc3", ".png", ".jpg", ".glb", ".vrm"):
                targets.append(p)
    for p in targets:
        try:
            st = p.stat()
            if st.st_size > 24 * 1024 * 1024:
                continue
            with _FILE_CACHE_LOCK:
                cached = _FILE_CACHE.get(p)
                if cached and cached[0] == st.st_mtime:
                    continue
            data = p.read_bytes()
            ext = p.suffix.lower()
            ctype = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".moc3": "application/octet-stream",
                ".json": "application/json; charset=utf-8",
                ".glb": "model/gltf-binary",
                ".vrm": "model/gltf-binary",
            }.get(ext, "application/octet-stream")
            with _FILE_CACHE_LOCK:
                _FILE_CACHE[p] = (st.st_mtime, ctype, data)
        except Exception:
            pass

DEFAULT_SOURCES: dict[str, bool] = {
    "antigravity": True,
    "codex": True,
    "claude": True,
    "messengers": True,
    "phone_link": True,
}
SOURCE_ALIASES: dict[str, str] = {
    "antigravity": "antigravity",
    "gemini": "antigravity",
    "codex": "codex",
    "openai": "codex",
    "chatgpt": "codex",
    "claude": "claude",
    "anthropic": "claude",
    "ai_agent": "ai_agents",
    "ai_agents": "ai_agents",
    "messenger": "messengers",
    "messengers": "messengers",
    "phone": "phone_link",
    "phone_link": "phone_link",
}
AI_PERSONA_KEYS: tuple[str, ...] = ("antigravity", "codex", "claude")
SOURCE_MENU_ITEMS: list[tuple[str, str, str]] = [
    ("antigravity", "✨ 안티그래비티 알림 (안티그래비티-쨩)", "✨ 안티그래비티"),
    ("codex", "🟢 코덱스 / OpenAI 알림 (코덱스-쨩)", "🟢 코덱스"),
    ("claude", "🟠 클로드 코드 알림 (클로드코드-쨩)", "🟠 클로드코드"),
    ("messengers", "💬 메신저 알림 (카카오톡 · Discord · Slack · Telegram)", "💬 메신저"),
    ("phone_link", "📱 Windows 휴대폰과 연결 (문자 · 모바일 카톡 · 앱)", "📱 휴대폰과 연결"),
]

MOTIONS: list[tuple[str, str]] = [
    ("taskbar_climb", "작업표시줄 잡고 올라오기"),
    ("taskbar_pop", "작업표시줄 아래서 뿅 점프"),
    ("edge_peek_left", "왼쪽 화면 끝에서 빼꼼"),
    ("edge_peek_right", "오른쪽 화면 끝에서 빼꼼"),
    ("corner_bottom_right", "오른쪽 아래 모서리 빼꼼"),
    ("corner_bottom_left", "왼쪽 아래 모서리 빼꼼"),
    ("edge_hang_top", "화면 상단에서 반중력 거꾸로 빼꼼"),
    ("corner_dramatic_slam", "모서리 극화체 두둥!! 난입"),
]
MOTION_LABELS = dict(MOTIONS)


class ReusableThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def load_models() -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    known_ids: set[str] = set()

    if REGISTRY_PATH.exists():
        try:
            data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
            for m in data.get("models", []):
                # Verify asset exists
                kind = m.get("kind")
                if kind == "3d":
                    rel = m.get("glb", "").lstrip("/")
                    if not (ROOT_DIR / rel).exists():
                        continue
                elif kind == "vrm":
                    rel = m.get("vrm", "").lstrip("/")
                    if not (ROOT_DIR / rel).exists():
                        continue
                elif kind == "live2d":
                    rel = m.get("model3", "").lstrip("/")
                    if not rel or not (ROOT_DIR / rel).exists():
                        continue
                elif kind == "gekkiga":
                    rel = m.get("assetsDir", "").lstrip("/")
                    if not rel or not (ROOT_DIR / rel / "normal.png").exists():
                        continue
                elif kind == "sd":
                    rel = m.get("assetsDir", "").lstrip("/")
                    if not rel or not (ROOT_DIR / rel / "parts" / "torso.png").exists():
                        continue
                elif kind == "mmd":
                    rel = (m.get("pmx") or m.get("pmd") or "").lstrip("/")
                    if not rel or not (ROOT_DIR / rel).exists():
                        continue
                models.append(m)
                known_ids.add(m["id"])
        except Exception as exc:
            print(f"[WARN] Failed reading registry.json: {exc}")

    # Auto-discover any extra custom models dropped in models/<folder>/ or %LOCALAPPDATA%\Antigravity-chan\custom_models\<folder>\
    legacy_skip = {"anime-2d", "gekkiga-manga", "pixel-retro"}
    if os.environ.get("AG_ALLOW_MMD_SMOKE") != "1":
        legacy_skip.add("_mmd_smoke_test")
    scan_roots: list[tuple[Path, str]] = [(MODELS_DIR, "/models")]
    if CUSTOM_MODELS_DIR != MODELS_DIR and CUSTOM_MODELS_DIR.exists():
        scan_roots.append((CUSTOM_MODELS_DIR, "/custom_models"))

    for base_dir, url_prefix in scan_roots:
        if not base_dir.exists():
            continue
        for sub in sorted(base_dir.iterdir()):
            if not sub.is_dir() or sub.name in known_ids or sub.name in legacy_skip:
                continue
            known_ids.add(sub.name)
            m3s = sorted(sub.rglob("*.model3.json"))
            if m3s:
                m3 = m3s[0]
                rel_m3 = m3.relative_to(base_dir).as_posix()
                models.append(
                    {
                        "id": sub.name,
                        "name": f"커스텀 Live2D ({sub.name})",
                        "kind": "live2d",
                        "style": "anime",
                        "theme": "anime",
                        "supportsFullBody": False,
                        "model3": f"{url_prefix}/{rel_m3}",
                        "greetings": {
                            "happy": ["다 끝났어요! ✨"],
                            "explain": ["작업 완료했어요!"],
                            "panic": ["에러가 났어요! 💦"],
                        },
                    }
                )
                continue
            mmds = sorted(list(sub.rglob("*.pmx")) + list(sub.rglob("*.pmd")))
            if mmds:
                pm = mmds[0]
                rel_pm = pm.relative_to(base_dir).as_posix()
                vmds = sorted(pm.parent.glob("*.vmd"))
                entry_mmd: dict[str, Any] = {
                    "id": sub.name,
                    "name": f"커스텀 MMD ({sub.name})",
                    "kind": "mmd",
                    "style": "anime",
                    "theme": "anime",
                    "supportsFullBody": True,
                    "pmx" if pm.suffix.lower() == ".pmx" else "pmd": f"{url_prefix}/{rel_pm}",
                    "greetings": {
                        "happy": ["MMD 모델 등장! ✨"],
                        "explain": ["작업 완료했어요!"],
                        "panic": ["에러가 났어요! 💦"],
                    },
                }
                if vmds:
                    entry_mmd["vmd"] = f"{url_prefix}/{vmds[0].relative_to(base_dir).as_posix()}"
                models.append(entry_mmd)
                continue
            glbs = list(sub.glob("*.vrm")) + list(sub.glob("*.glb")) + list(sub.glob("*.gltf"))
            if glbs:
                f = glbs[0]
                is_vrm = f.suffix.lower() == ".vrm"
                entry: dict[str, Any] = {
                    "id": sub.name,
                    "name": f"커스텀 3D ({sub.name})",
                    "kind": "vrm" if is_vrm else "3d",
                    "style": "anime",
                    "greetings": {
                        "happy": ["다 끝났어요! ✨"],
                        "explain": ["작업 완료했어요!"],
                        "panic": ["에러가 났어요! 💦"],
                    },
                }
                if is_vrm:
                    entry["vrm"] = f"/models/{sub.name}/{f.name}"
                else:
                    entry["glb"] = f"/models/{sub.name}/{f.name}"
                models.append(entry)
                continue
            pngs = sorted(sub.glob("*.png"))
            if pngs:
                sprites = {"happy": f"/models/{sub.name}/{pngs[0].name}"}
                for p in pngs:
                    stem = p.stem.lower()
                    if stem in ("happy", "explain", "panic"):
                        sprites[stem] = f"/models/{sub.name}/{p.name}"
                models.append(
                    {
                        "id": sub.name,
                        "name": f"커스텀 2D ({sub.name})",
                        "badge": "CUSTOM 2D",
                        "kind": "2d",
                        "theme": "anime",
                        "sprites": sprites,
                        "greetings": {
                            "happy": ["커스텀 안티그래비티-쨩! 작업 완료! ✨"],
                            "explain": ["완료 보고서예요! 📝"],
                            "panic": ["앗, 에러 발생! 💦"],
                        },
                    }
                )
    return models


class LoggingWebPage(QWebEnginePage):
    def javaScriptConsoleMessage(self, level: Any, message: str, line_number: int, source_id: str) -> None:
        try:
            WEB_CONSOLE_LOG.parent.mkdir(parents=True, exist_ok=True)
            with WEB_CONSOLE_LOG.open("a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [{level}] {source_id}:{line_number} -> {message}\n")
        except Exception:
            pass


class BridgeSignals(QObject):
    notify_received = Signal(dict)
    settings_changed = Signal(dict)
    hitmap_received = Signal(dict)
    petting_heartbeat = Signal()
    open_panel_requested = Signal()
    ready_received = Signal()
    dismiss_requested = Signal()
    next_style_requested = Signal()
    move_requested = Signal(int, int)


def _resolve_case_insensitive(base_dir: Path, rel_path: str) -> Path | None:
    """Resolve MMD/Live2D subpaths tolerating Windows backslashes and mixed case."""
    clean = rel_path.replace("\\", "/").lstrip("/")
    cand = (base_dir / clean).resolve()
    base_res = base_dir.resolve()
    if str(cand).startswith(str(base_res)) and cand.is_file():
        return cand
    # Segment-by-segment case-insensitive walk
    cur = base_res
    for part in [p for p in clean.split("/") if p and p != "."]:
        if part == "..":
            return None
        nxt = cur / part
        if nxt.exists():
            cur = nxt
            continue
        found = None
        if cur.is_dir():
            lo = part.lower()
            for child in cur.iterdir():
                if child.name.lower() == lo:
                    found = child
                    break
        if found is None:
            return None
        cur = found
    return cur if cur.is_file() else None


class LocalMascotHTTPHandler(http.server.BaseHTTPRequestHandler):
    signals: BridgeSignals | None = None
    get_settings: Callable[[], dict[str, Any]] | None = None
    get_models: Callable[[], list[dict[str, Any]]] | None = None

    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep console clean

    def _send_json(self, code: int, obj: dict[str, Any]) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def _serve_file(self, path: Path, cacheable: bool = False) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(404, "Not Found")
            return
        ext = path.suffix.lower()
        try:
            mtime = path.stat().st_mtime
        except OSError:
            self.send_error(404, "Not Found")
            return
        ctype: str
        data: bytes
        with _FILE_CACHE_LOCK:
            cached = _FILE_CACHE.get(path)
        if cacheable and cached and cached[0] == mtime:
            _, ctype, data = cached
        else:
            ctype = {
                ".html": "text/html; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".bmp": "image/bmp",
                ".tga": "application/octet-stream",
                ".spa": "image/png",
                ".sph": "image/png",
                ".dds": "application/octet-stream",
                ".webp": "image/webp",
                ".gif": "image/gif",
                ".svg": "image/svg+xml",
                ".glb": "model/gltf-binary",
                ".vrm": "model/gltf-binary",
                ".gltf": "model/gltf+json",
                ".pmx": "application/octet-stream",
                ".pmd": "application/octet-stream",
                ".vmd": "application/octet-stream",
                ".vpd": "application/octet-stream",
                ".moc3": "application/octet-stream",
                ".json": "application/json; charset=utf-8",
            }.get(ext, "application/octet-stream")
            data = path.read_bytes()
            if cacheable and len(data) <= 24 * 1024 * 1024:
                with _FILE_CACHE_LOCK:
                    _FILE_CACHE[path] = (mtime, ctype, data)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=3600" if cacheable else "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        req_path = urllib.parse.unquote(parsed.path)

        if req_path == "/health":
            self._send_json(200, {"status": "ok", "app": "antigravity-chan"})
            return
        if req_path == "/api/settings":
            cur = LocalMascotHTTPHandler.get_settings() if LocalMascotHTTPHandler.get_settings else {"sources": dict(DEFAULT_SOURCES)}
            self._send_json(200, cur)
            return
        if req_path == "/api/models":
            ms = LocalMascotHTTPHandler.get_models() if LocalMascotHTTPHandler.get_models else []
            self._send_json(200, {"models": ms})
            return
        if req_path == "/" or req_path == "/index.html":
            self._serve_file(WEB_DIR / "index.html", cacheable=False)
            return
        if req_path in ("/live2d_ctrl.js", "/vrm3d.js", "/mmd3d.js", "/pixel_rig.js", "/gekkiga_rig.js", "/sd_rig.js"):
            self._serve_file(WEB_DIR / req_path.lstrip("/"), cacheable=False)
            return
        if req_path in ("/halo.png", "/halo_codex.png", "/halo_claude.png", "/horns_codex.png", "/flower_claude.png"):
            self._serve_file(ROOT_DIR / "assets" / "meshy_live2d" / req_path.lstrip("/"), cacheable=True)
            return
        if req_path.startswith("/vendor/"):
            target = _resolve_case_insensitive(WEB_DIR, req_path)
            if target:
                self._serve_file(target, cacheable=True)
                return
        if req_path.startswith("/models/"):
            target = _resolve_case_insensitive(MODELS_DIR, req_path[len("/models/"):])
            if target:
                self._serve_file(target, cacheable=True)
                return
        if req_path.startswith("/custom_models/"):
            target = _resolve_case_insensitive(CUSTOM_MODELS_DIR, req_path[len("/custom_models/"):])
            if target:
                self._serve_file(target, cacheable=True)
                return
        self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        req_path = parsed.path

        if req_path == "/notify":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
            except Exception as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                return
            if self.signals:
                self.signals.notify_received.emit(payload)
            self._send_json(200, {"status": "queued"})
            return

        if req_path == "/api/settings":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                return
            if self.signals:
                self.signals.settings_changed.emit(payload)
            cur = LocalMascotHTTPHandler.get_settings() if LocalMascotHTTPHandler.get_settings else {}
            merged_sources = dict(DEFAULT_SOURCES)
            if isinstance(cur.get("sources"), dict):
                merged_sources.update({k: bool(v) for k, v in cur["sources"].items()})
            if isinstance(payload.get("sources"), dict):
                for k, v in payload["sources"].items():
                    nk = SOURCE_ALIASES.get(str(k), str(k))
                    if nk == "ai_agents":
                        for pk in AI_PERSONA_KEYS:
                            merged_sources[pk] = bool(v)
                    elif nk in DEFAULT_SOURCES:
                        merged_sources[nk] = bool(v)
            self._send_json(200, {"ok": True, "sources": merged_sources})
            return

        if req_path == "/api/hitmap":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
                if isinstance(payload, dict) and self.signals:
                    self.signals.hitmap_received.emit(payload)
            except Exception:
                self._send_json(400, {"error": "Invalid JSON"})
                return
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/petting":
            if self.signals:
                self.signals.petting_heartbeat.emit()
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/open_panel":
            if self.signals:
                self.signals.open_panel_requested.emit()
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/ready":
            if self.signals:
                self.signals.ready_received.emit()
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/dismissed":
            if self.signals:
                self.signals.dismiss_requested.emit()
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/next_style":
            if self.signals:
                self.signals.next_style_requested.emit()
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/move":
            qs = urllib.parse.parse_qs(parsed.query)
            dx = int(float(qs.get("dx", ["0"])[0]))
            dy = int(float(qs.get("dy", ["0"])[0]))
            if self.signals:
                self.signals.move_requested.emit(dx, dy)
            self._send_json(200, {"ok": True})
            return

        self.send_error(404, "Not Found")


class MascotOverlayWindow(QMainWindow):
    def __init__(self, signals: BridgeSignals) -> None:
        super().__init__()
        self.signals = signals
        self.models = load_models()
        self.settings = self._load_settings()
        self.page_ready = False
        self.pending_payload: dict[str, Any] | None = None
        self.last_notification: dict[str, Any] | None = None
        self.last_model_id: str | None = None
        self.last_direct_agent_ts: float = 0.0
        self._is_click_through: bool | None = None
        self._is_exiting: bool = False
        self._hitmap: dict[str, Any] = {}
        self._bubble_hover_since: float | None = None
        self._last_ptr_pos: tuple[int, int] | None = None
        self._last_ptr_payload: tuple[float, float, int, int] | None = None
        self._last_ptr_sent_ts: float = 0.0
        self._last_ptr_sent_xy: tuple[float, float] | None = None
        self._last_ptr_flags: tuple[int, int] | None = None
        self._pet_since: float | None = None
        self._dragging_bubble: bool = False
        self._drag_last_global: tuple[int, int] | None = None
        self._win_h: int = WINDOW_H_BUST

        self.setWindowTitle("Antigravity-chan")
        self.setFixedSize(WINDOW_W, WINDOW_H_BUST)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet("background: transparent;")

        self.view = QWebEngineView(self)
        self.page_obj = LoggingWebPage(self.view)
        self.view.setPage(self.page_obj)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.setStyleSheet("background: transparent;")
        self.page_obj.setBackgroundColor(Qt.GlobalColor.transparent)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.view.loadFinished.connect(self._on_page_loaded)
        self.setCentralWidget(self.view)
        self.view.load(QUrl(f"http://{HOST}:{PORT}/index.html"))

        # Adaptive hit-test & global pointer polling timer:
        # 8ms (~125 Hz) while visible, 40ms (idle) when hidden!
        self._hit_timer = QTimer(self)
        self._hit_timer.setInterval(40)
        self._hit_timer.timeout.connect(self._update_click_through)

        # Python-side failsafe auto-hide timer (guarantees overlay can NEVER get stuck!)
        self._failsafe_timer = QTimer(self)
        self._failsafe_timer.setSingleShot(True)
        self._failsafe_timer.timeout.connect(self._on_failsafe_timeout)

        # Start strictly click-through
        self._set_click_through(True, force=True)

        # Connect signals
        self.signals.notify_received.connect(self.handle_notification)
        self.signals.hitmap_received.connect(self._on_hitmap)
        self.signals.petting_heartbeat.connect(self._on_petting_heartbeat)
        self.signals.ready_received.connect(self._on_module_ready)
        self.signals.dismiss_requested.connect(self._on_dismissed)
        self.signals.next_style_requested.connect(self.cycle_next_style)
        self.signals.move_requested.connect(self._on_drag_move)

    def _set_click_through(self, enabled: bool, force: bool = False) -> None:
        if sys.platform != "win32":
            self._is_click_through = enabled
            return
        if not force and self._is_click_through is enabled:
            return
        try:
            hwnd = int(self.winId())
            if not hwnd:
                return
            user32 = ctypes.windll.user32
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            new_ex = ex | WS_EX_LAYERED
            if enabled:
                new_ex |= WS_EX_TRANSPARENT
            else:
                new_ex &= ~WS_EX_TRANSPARENT
            if new_ex != ex or force:
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex)
                user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_CLICK_FLAGS)
            self._is_click_through = enabled
        except Exception:
            pass

    def _on_hitmap(self, data: dict[str, Any]) -> None:
        if data.get("clear"):
            self._hitmap = {}
            self._is_exiting = True
            self._bubble_hover_since = None
            self._set_click_through(True)
            return
        self._hitmap = data

    def _point_hits_ui(self, lx: int, ly: int) -> tuple[bool, bool]:
        hm = self._hitmap
        if not hm:
            return False, False
        in_bubble = False
        b = hm.get("bubble")
        if isinstance(b, (list, tuple)) and len(b) == 4:
            bx, by, bw, bh = b
            if (bx - 2) <= lx <= (bx + bw + 2) and (by - 2) <= ly <= (by + bh + 2):
                in_bubble = True
        in_char = False
        c = hm.get("char_box")
        gs = int(hm.get("grid_size") or 32)
        grid = hm.get("grid")
        if isinstance(c, (list, tuple)) and len(c) == 4 and isinstance(grid, str) and len(grid) == gs * gs:
            cx, cy, cw, ch = c
            if cw > 0 and ch > 0 and cx <= lx < (cx + cw) and cy <= ly < (cy + ch):
                gx = int((lx - cx) * gs / cw)
                gy = int((ly - cy) * gs / ch)
                if 0 <= gx < gs and 0 <= gy < gs and grid[gy * gs + gx] == "1":
                    in_char = True
        return in_bubble, in_char

    def _update_click_through(self) -> None:
        if not self.isVisible():
            if self._hit_timer.interval() != 40:
                self._hit_timer.setInterval(40)
            self._hit_timer.stop()
            self._set_click_through(True)
            return
        if self._hit_timer.interval() != 8:
            self._hit_timer.setInterval(8)
        if bool(self.settings.get("click_through", False)) or self._is_exiting:
            self._bubble_hover_since = None
            self._set_click_through(True)
            return
        lbtn_down = False
        if sys.platform == "win32":
            try:
                lbtn_down = bool(ctypes.windll.user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
            except Exception:
                lbtn_down = False
        cur = QCursor.pos()
        if self._dragging_bubble:
            if lbtn_down and self._drag_last_global is not None:
                dx = cur.x() - self._drag_last_global[0]
                dy = cur.y() - self._drag_last_global[1]
                if dx or dy:
                    self.move(self.x() + dx, self.y() + dy)
                self._drag_last_global = (cur.x(), cur.y())
                return
            self._dragging_bubble = False
            self._drag_last_global = None
        if lbtn_down and self._is_click_through is False:
            lx0 = cur.x() - self.x()
            ly0 = cur.y() - self.y()
            in_b0, _ = self._point_hits_ui(lx0, ly0)
            b = self._hitmap.get("bubble")
            on_close = isinstance(b, (list, tuple)) and len(b) == 4 and lx0 >= (b[0] + b[2] - 24) and ly0 <= (b[1] + 22)
            if in_b0 and not on_close:
                self._dragging_bubble = True
                self._drag_last_global = (cur.x(), cur.y())
            return  # Keep interactive during click/drag!
        lx = cur.x() - self.x()
        ly = cur.y() - self.y()

        # Global mouse gaze tracking & head-patting (throttled ~62Hz / >=1.5px to prevent IPC flooding!)
        mt = 1 if bool(self.settings.get("mouse_tracking", True)) else 0
        hp = 1 if bool(self.settings.get("head_patting", True)) else 0
        if mt or hp:
            now_mono = time.monotonic()
            flags = (mt, hp)
            moved = (
                self._last_ptr_sent_xy is None
                or abs(lx - self._last_ptr_sent_xy[0]) >= 1.5
                or abs(ly - self._last_ptr_sent_xy[1]) >= 1.5
            )
            if flags != self._last_ptr_flags or (moved and (now_mono - self._last_ptr_sent_ts) >= 0.016):
                self._last_ptr_sent_ts = now_mono
                self._last_ptr_sent_xy = (float(lx), float(ly))
                self._last_ptr_flags = flags
                self._last_ptr_pos = (lx, ly)
                try:
                    self.view.page().runJavaScript(
                        f"window.updateGlobalPointer && window.updateGlobalPointer({lx},{ly},{mt},{hp});"
                    )
                except Exception:
                    pass

        in_bubble, in_char = self._point_hits_ui(lx, ly)
        if in_bubble:
            if self._bubble_hover_since is None:
                self._bubble_hover_since = time.monotonic()
        else:
            self._bubble_hover_since = None
        self._set_click_through(not (in_bubble or in_char))

    def _on_petting_heartbeat(self) -> None:
        if self._pet_since is None:
            self._pet_since = time.monotonic()
        if (time.monotonic() - self._pet_since) < 16.0 and self._failsafe_timer.isActive():
            self._failsafe_timer.start(4500)

    def _on_failsafe_timeout(self) -> None:
        if self._bubble_hover_since is not None and (time.monotonic() - self._bubble_hover_since) < 18.0:
            self._failsafe_timer.start(1500)
            return
        self._on_dismissed()

    def _load_settings(self) -> dict[str, Any]:
        defaults: dict[str, Any] = {
            "model_mode": "random",  # "random" or specific model id
            "motion_mode": "random",  # "random" or specific motion key
            "framing_mode": "bust",  # "bust" or "full"
            "click_through": False,  # True = always pass all clicks through
            "mouse_tracking": True,  # Global desktop gaze tracking
            "head_patting": True,  # Head-patting reaction + hearts
            "monitor_mode": "all",  # "primary" or "all"
            "duration_ms": 12000,  # 0 = manual close
            "sources": dict(DEFAULT_SOURCES),
        }
        if SETTINGS_PATH.exists():
            try:
                saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    saved_sources = saved.pop("sources", None)
                    defaults.update(saved)
                    merged = dict(DEFAULT_SOURCES)
                    if isinstance(saved_sources, dict):
                        for k, v in saved_sources.items():
                            nk = SOURCE_ALIASES.get(str(k), str(k))
                            if nk in DEFAULT_SOURCES:
                                merged[nk] = bool(v)
                    defaults["sources"] = merged
            except Exception:
                pass
        return defaults

    def is_source_enabled(self, source: str) -> bool:
        key = SOURCE_ALIASES.get(str(source or ""), str(source or ""))
        sources = self.settings.get("sources")
        if not isinstance(sources, dict):
            return True
        if key == "ai_agents":
            return any(bool(sources.get(pk, True)) for pk in AI_PERSONA_KEYS)
        return bool(sources.get(key, True))

    def save_settings(self) -> None:
        try:
            SETTINGS_PATH.write_text(
                json.dumps(self.settings, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def reload_models(self) -> None:
        clear_file_cache()
        self.models = load_models()
        threading.Thread(target=_warm_asset_cache, daemon=True).start()

    def _on_module_ready(self) -> None:
        if not self.page_ready:
            self.page_ready = True
            if self.pending_payload:
                payload = self.pending_payload
                self.pending_payload = None
                self.handle_notification(payload)

    def _on_page_loaded(self, ok: bool) -> None:
        if not ok or self.page_ready:
            return
        self.page_obj.runJavaScript("Boolean(window.__MASCOT_READY__)", self._on_ready_probe)

    def _on_ready_probe(self, ready: Any) -> None:
        if ready:
            self._on_module_ready()

    def _pick_model(self, requested_id: str | None, persona: str | None = None, framing_mode: str | None = None) -> dict[str, Any]:
        if not self.models:
            self.models = load_models()
        if requested_id and requested_id != "random":
            for m in self.models:
                if m["id"] == requested_id:
                    return m

        mode = self.settings.get("model_mode", "random")
        eff_framing = str(framing_mode or self.settings.get("framing_mode", "bust")).lower()
        # Alarm-type persona routing (Antigravity-chan / Codex-chan / Claude Code-chan)
        if persona in AI_PERSONA_KEYS:
            p_models = [m for m in self.models if m.get("persona") == persona]
            if p_models:
                if mode and mode != "random":
                    pinned = next((m for m in self.models if m["id"] == mode), None)
                    if pinned:
                        same_kind = [m for m in p_models if m.get("kind") == pinned.get("kind")]
                        if same_kind:
                            return same_kind[0]
                cands = [m for m in p_models if m["id"] != self.last_model_id] or p_models
                return random.choice(cands)

        if mode and mode != "random":
            for m in self.models:
                if m["id"] == mode:
                    return m
        candidates = [m for m in self.models if m["id"] != self.last_model_id] or self.models
        if eff_framing == "full":
            full_cands = [m for m in candidates if m.get("supportsFullBody", True)]
            if full_cands:
                candidates = full_cands
        return random.choice(candidates)

    def _pick_motion(self, requested_motion: str | None, model: dict[str, Any]) -> str:
        m = requested_motion or self.settings.get("motion_mode", "random")
        if m and m != "random" and m in MOTION_LABELS:
            return m
        # Weighted edge/corner/taskbar choreography — never random mid-screen!
        if model.get("style") == "gekkiga" or model.get("kind") == "gekkiga":
            if random.random() < 0.40:
                return "corner_dramatic_slam"
        weighted_pool = [
            ("taskbar_climb", 22),
            ("taskbar_pop", 14),
            ("edge_peek_left", 15),
            ("edge_peek_right", 15),
            ("corner_bottom_right", 13),
            ("corner_bottom_left", 11),
            ("edge_hang_top", 6),
            ("corner_dramatic_slam", 4),
        ]
        keys = [k for k, _ in weighted_pool]
        weights = [w for _, w in weighted_pool]
        return random.choices(keys, weights=weights, k=1)[0]

    def _compute_placement(self, motion: str, win_h: int = WINDOW_H_BUST) -> tuple[QPoint, str, str]:
        screens = QGuiApplication.screens()
        if not screens:
            return QPoint(200, 200), "right", "bottom"
        if self.settings.get("monitor_mode", "all") == "all" and len(screens) > 1:
            screen = random.choice(screens)
        else:
            screen = QGuiApplication.primaryScreen() or screens[0]

        avail = screen.availableGeometry()
        left_x = avail.left()
        right_x = avail.left() + avail.width() - WINDOW_W
        top_y = avail.top()
        bottom_y = avail.top() + avail.height() - win_h
        min_x = left_x + 8
        max_x = max(min_x, right_x - 8)
        min_y = top_y + 8
        max_y = max(min_y, bottom_y - 8)

        if motion in ("taskbar_climb", "taskbar_pop"):
            x = random.randint(min_x, max_x)
            y = bottom_y
            bubble_side = "right" if (x + WINDOW_W / 2) < avail.center().x() else "left"
            anchor = "bottom"
        elif motion == "edge_peek_left":
            x = left_x
            y = random.randint(min_y, max_y)
            bubble_side = "right"
            anchor = "left"
        elif motion == "edge_peek_right":
            x = right_x
            y = random.randint(min_y, max_y)
            bubble_side = "left"
            anchor = "right"
        elif motion == "corner_bottom_right":
            x = right_x
            y = bottom_y
            bubble_side = "left"
            anchor = "br"
        elif motion == "corner_bottom_left":
            x = left_x
            y = bottom_y
            bubble_side = "right"
            anchor = "bl"
        elif motion == "edge_hang_top":
            x = random.randint(min_x, max_x)
            y = top_y
            bubble_side = "right" if (x + WINDOW_W / 2) < avail.center().x() else "left"
            anchor = "top"
        elif motion == "corner_dramatic_slam":
            if random.random() < 0.5:
                x = left_x
                bubble_side = "right"
                anchor = "bl"
            else:
                x = right_x
                bubble_side = "left"
                anchor = "br"
            y = bottom_y
        else:
            x = random.randint(min_x, max_x)
            y = bottom_y
            bubble_side = "right" if (x + WINDOW_W / 2) < avail.center().x() else "left"
            anchor = "bottom"

        return QPoint(x, y), bubble_side, anchor

    def handle_notification(self, raw: dict[str, Any]) -> None:
        raw_src = str(raw.get("source") or "").strip().lower()
        src = SOURCE_ALIASES.get(raw_src, raw_src)
        raw_persona = str(raw.get("persona") or "").strip().lower()
        persona = SOURCE_ALIASES.get(raw_persona, raw_persona) if raw_persona else (src if src in AI_PERSONA_KEYS else None)
        via = str(raw.get("via") or "").strip().lower()
        force = bool(raw.get("force", False))

        if src in DEFAULT_SOURCES or src == "ai_agents":
            if not force and not self.is_source_enabled(src):
                return
            if src in AI_PERSONA_KEYS or src == "ai_agents":
                if via == "hook":
                    self.last_direct_agent_ts = time.monotonic()
                elif via == "toast" and "antigravity" in str(raw.get("app_id", "")).lower():
                    if time.monotonic() - self.last_direct_agent_ts < 6.0:
                        return

        if not self.page_ready:
            self.pending_payload = raw
            return

        self.last_notification = dict(raw)
        req_framing = str(raw.get("framing_mode") or self.settings.get("framing_mode", "bust")).lower()
        model = self._pick_model(raw.get("model_id"), persona=persona, framing_mode=req_framing)
        self.last_model_id = model["id"]

        mood = raw.get("mood") or "happy"
        if mood not in ("happy", "explain", "panic"):
            mood = "happy"

        motion = self._pick_motion(raw.get("motion"), model)
        use_full = (req_framing == "full" and bool(model.get("supportsFullBody", True)))
        win_h = WINDOW_H_FULL if use_full else WINDOW_H_BUST
        self._win_h = win_h
        pos, bubble_side, anchor = self._compute_placement(motion, win_h)

        greetings = model.get("greetings", {}).get(mood) or model.get("greetings", {}).get("happy") or [
            "작업 완료됐어요! ✨"
        ]
        greeting = raw.get("title") or random.choice(greetings)
        summary = (raw.get("summary") or "요청하신 작업이 완료되었습니다.").strip()
        duration_ms = raw.get("duration_ms")
        if duration_ms is None:
            duration_ms = self.settings.get("duration_ms", 12000)

        js_payload = {
            "model": model,
            "mood": mood,
            "motion": motion,
            "motion_label": MOTION_LABELS.get(motion, motion),
            "framing_mode": "full" if use_full else "bust",
            "bubble_side": bubble_side,
            "anchor": anchor,
            "greeting": greeting,
            "summary": summary,
            "duration_ms": duration_ms,
        }

        # Reset hitmap & force click-through BEFORE show() so transparent pixels never block!
        self._hitmap = {}
        self._is_exiting = False
        self._bubble_hover_since = None
        self._last_ptr_pos = None
        self._last_ptr_payload = None
        self._last_ptr_sent_ts = 0.0
        self._last_ptr_sent_xy = None
        self._last_ptr_flags = None
        self._pet_since = None
        self._dragging_bubble = False
        self._drag_last_global = None
        self._set_click_through(True, force=True)

        # Enforce exact screen-edge geometry before and after show() (Qt6/DWM quirk fix)
        self.setFixedSize(WINDOW_W, win_h)
        self.setGeometry(pos.x(), pos.y(), WINDOW_W, win_h)
        self.show()
        self.move(pos)
        self.raise_()
        self._set_click_through(True, force=True)
        self._hit_timer.setInterval(8)
        self._hit_timer.start()
        if duration_ms and int(duration_ms) > 0:
            self._failsafe_timer.start(int(duration_ms) + 3500)
        else:
            self._failsafe_timer.stop()
        script = f"window.showMascot({json.dumps(js_payload, ensure_ascii=False)});"
        self.view.page().runJavaScript(script)

    def cycle_next_style(self) -> None:
        if not self.models:
            return
        ids = [m["id"] for m in self.models]
        cur = ids.index(self.last_model_id) if self.last_model_id in ids else -1
        next_id = ids[(cur + 1) % len(ids)]
        base = dict(self.last_notification or {})
        base["model_id"] = next_id
        # Clear custom title so the new style shows its own fun greeting!
        base.pop("title", None)
        self.handle_notification(base)

    def _on_drag_move(self, dx: int, dy: int) -> None:
        self.move(self.x() + dx, self.y() + dy)

    def _on_dismissed(self) -> None:
        self._hit_timer.setInterval(40)
        self._hit_timer.stop()
        self._failsafe_timer.stop()
        self._hitmap = {}
        self._is_exiting = False
        self._bubble_hover_since = None
        self._last_ptr_pos = None
        self._last_ptr_payload = None
        self._last_ptr_sent_ts = 0.0
        self._last_ptr_sent_xy = None
        self._last_ptr_flags = None
        self._pet_since = None
        self._dragging_bubble = False
        self._drag_last_global = None
        self._set_click_through(True)
        self.hide()


def make_tray_icon() -> QIcon:
    for icon_src in (
        ROOT_DIR / "assets" / "meshy_live2d" / "raw" / "00_master.png",
        MODELS_DIR / "anime-2d" / "happy.png",
    ):
        if icon_src.exists():
            pix = QPixmap(str(icon_src))
            if not pix.isNull():
                return QIcon(pix.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    return QIcon()


class AntigravityTrayApp:
    def __init__(self) -> None:
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setApplicationName("Antigravity-chan")

        self.signals = BridgeSignals()
        LocalMascotHTTPHandler.signals = self.signals

        self.window = MascotOverlayWindow(self.signals)
        LocalMascotHTTPHandler.get_settings = lambda: dict(self.window.settings)
        LocalMascotHTTPHandler.get_models = lambda: list(self.window.models)
        self.signals.settings_changed.connect(self._apply_settings_patch)

        # Pre-warm static model assets into RAM in background
        threading.Thread(target=_warm_asset_cache, daemon=True).start()

        self.server = ReusableThreadingHTTPServer((HOST, PORT), LocalMascotHTTPHandler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

        self.watcher = WindowsNotificationWatcher(
            on_notify=lambda payload: self.signals.notify_received.emit(payload),
            is_source_enabled=self.window.is_source_enabled,
        )
        self.watcher.start()

        self.tray = QSystemTrayIcon(make_tray_icon(), self.app)
        self.tray.setToolTip("안티그래비티-쨩 (클릭: 제어판 열기)")
        self.panel = self._create_panel()
        self.signals.open_panel_requested.connect(self.open_panel)
        self._build_menu()
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        if "--panel" in sys.argv:
            QTimer.singleShot(300, self.open_panel)

        # Optional startup greeting if --greet flag passed
        if "--greet" in sys.argv:
            QTimer.singleShot(
                900,
                lambda: self.window.handle_notification(
                    {
                        "mood": "happy",
                        "summary": "안티그래비티-쨩이 시스템 트레이에서 대기 중이에요!\nAntigravity 작업이 완료되면 무작위 위치에서 뿅 등장해 설명해드릴게요 ✨",
                    }
                ),
            )

    def _install_hooks_from_panel(self) -> str:
        try:
            if str(ROOT_DIR) not in sys.path:
                sys.path.insert(0, str(ROOT_DIR))
            import install_hook as ih
            if IS_FROZEN:
                f_exe = Path(sys.executable)
                ih.install_antigravity(f_exe, frozen_exe=f_exe)
                ih.install_claude_code(f_exe, frozen_exe=f_exe)
                ih.install_codex(f_exe, frozen_exe=f_exe)
            else:
                py_exe = Path(sys.executable)
                ih.install_antigravity(py_exe)
                ih.install_claude_code(py_exe)
                ih.install_codex(py_exe)
            return "Antigravity · Claude Code · Codex 훅 설치를 완료했어요! ✨"
        except Exception as exc:
            return f"훅 설치 중 오류가 발생했습니다: {exc}"

    def _create_panel(self):
        from control_panel import ControlPanelWindow
        autostart_cmd = f'"{sys.executable}"' if IS_FROZEN else f'"{sys.executable}" "{Path(__file__).resolve()}"'
        return ControlPanelWindow(
            get_models=lambda: list(self.window.models),
            get_settings=lambda: dict(self.window.settings),
            on_patch_settings=self._apply_settings_patch,
            on_trigger=self.window.handle_notification,
            on_reload_models=self._reload_models,
            root_dir=ROOT_DIR,
            models_dir=MODELS_DIR,
            custom_models_dir=CUSTOM_MODELS_DIR,
            motions=MOTIONS,
            source_items=SOURCE_MENU_ITEMS,
            autostart_cmd=autostart_cmd,
            app_icon=make_tray_icon(),
            on_install_hooks=self._install_hooks_from_panel,
        )

    def open_panel(self) -> None:
        self.panel.refresh_all()
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_panel()

    def _trigger_demo(self, model_id: str | None = None) -> None:
        samples = [
            "코드 리팩토링과 단위 테스트 12건을 모두 통과시켰어요!\n변경된 파일 3개가 정상 저장되었습니다.",
            "빌드가 에러 없이 완료되었고, 데스크톱 마스코트 모션 8종이 준비되었어요!",
            "API 연동 검증 및 문서 정리를 마쳤어요. 바로 확인해 보실 수 있습니다!",
        ]
        self.window.handle_notification(
            {
                "model_id": model_id,
                "mood": random.choice(["happy", "explain"]),
                "summary": random.choice(samples),
            }
        )

    def _build_menu(self) -> None:
        menu = QMenu()

        act_panel = QAction("⚙️ 제어판 열기 (캐릭터 · 설정)", menu)
        act_panel.triggered.connect(self.open_panel)
        menu.addAction(act_panel)
        menu.addSeparator()

        act_test = QAction("✨ 랜덤 스타일로 테스트 등장", menu)
        act_test.triggered.connect(lambda: self._trigger_demo())
        menu.addAction(act_test)

        act_ag = QAction("✨ 안티그래비티-쨩 테스트", menu)
        act_ag.triggered.connect(lambda: self.window.handle_notification({"persona": "antigravity", "mood": "happy", "summary": "안티그래비티 작업이 완료되었어요! ✨"}))
        menu.addAction(act_ag)

        act_cx = QAction("🟢 코덱스-쨩 테스트", menu)
        act_cx.triggered.connect(lambda: self.window.handle_notification({"persona": "codex", "mood": "explain", "summary": "Codex 작업 완료! 테스트 통과했어요."}))
        menu.addAction(act_cx)

        act_cl = QAction("🟠 클로드코드-쨩 테스트", menu)
        act_cl.triggered.connect(lambda: self.window.handle_notification({"persona": "claude", "mood": "explain", "summary": "Claude Code 작업 완료했어요! ✳"}))
        menu.addAction(act_cl)

        act_hi = QAction("🐉 히스이 텐야 테스트 (전신)", menu)
        act_hi.triggered.connect(lambda: self.window.handle_notification({"model_id": "hisui-tenya", "framing_mode": "full", "motion": "taskbar_climb", "mood": "happy", "summary": "히스이 텐야 등장! 용 꼬리 흔들~ 🐉"}))
        menu.addAction(act_hi)

        act_panic = QAction("💦 에러(패닉) 연출 테스트", menu)
        act_panic.triggered.connect(
            lambda: self.window.handle_notification(
                {
                    "mood": "panic",
                    "summary": "테스트용 에러 알림이에요!\n실제 작업 중 오류가 나면 이렇게 깜짝 놀라며 알려드려요.",
                }
            )
        )
        menu.addAction(act_panic)

        menu.addSeparator()

        # Notification Source Toggles (AI Agents + Messengers + Windows Phone Link)
        src_menu = QMenu("🔔 알림 소스 켜기 / 끄기", menu)
        cur_sources = self.window.settings.get("sources", DEFAULT_SOURCES)
        for key, label, _short in SOURCE_MENU_ITEMS:
            act = QAction(label, src_menu, checkable=True)
            act.setChecked(bool(cur_sources.get(key, True)))
            act.triggered.connect(functools.partial(self._toggle_source, key))
            src_menu.addAction(act)
        menu.addMenu(src_menu)

        menu.addSeparator()

        # Model / Style Submenu
        style_menu = QMenu("🎭 모델 / 스타일 선택", menu)
        style_group = QActionGroup(style_menu)
        style_group.setExclusive(True)

        cur_model = self.window.settings.get("model_mode", "random")
        act_rand_m = QAction("🎲 매번 랜덤 스타일 (기본)", style_menu, checkable=True)
        act_rand_m.setChecked(cur_model == "random")
        act_rand_m.triggered.connect(lambda: self._set_setting("model_mode", "random"))
        style_group.addAction(act_rand_m)
        style_menu.addAction(act_rand_m)
        style_menu.addSeparator()

        for m in self.window.models:
            act = QAction(f"{m['name']}", style_menu, checkable=True)
            act.setChecked(cur_model == m["id"])
            act.triggered.connect(functools.partial(self._select_and_preview_model, m["id"]))
            style_group.addAction(act)
            style_menu.addAction(act)
        menu.addMenu(style_menu)

        # Framing Mode Submenu (Bust / Full-body)
        frame_menu = QMenu("📏 표시 크기 (상반신 / 전신)", menu)
        frame_group = QActionGroup(frame_menu)
        frame_group.setExclusive(True)
        cur_frame = self.window.settings.get("framing_mode", "bust")
        for val, lbl in (("bust", "상반신 모드 (기본)"), ("full", "전신 모드 (전신 지원 모델)")):
            act = QAction(lbl, frame_menu, checkable=True)
            act.setChecked(cur_frame == val)
            act.triggered.connect(functools.partial(self._set_framing_and_preview, val))
            frame_group.addAction(act)
            frame_menu.addAction(act)
        menu.addMenu(frame_menu)

        # Click-through toggle
        act_ct = QAction("🖱️ 완전 클릭 통과 모드 (캐릭터/말풍선 포함)", menu, checkable=True)
        act_ct.setChecked(bool(self.window.settings.get("click_through", False)))
        act_ct.triggered.connect(self._toggle_click_through)
        menu.addAction(act_ct)

        # Motion Submenu
        motion_menu = QMenu("🎬 등장 모션 선택", menu)
        motion_group = QActionGroup(motion_menu)
        motion_group.setExclusive(True)

        cur_motion = self.window.settings.get("motion_mode", "random")
        act_rand_mo = QAction("🎲 매번 랜덤 모션 (기본)", motion_menu, checkable=True)
        act_rand_mo.setChecked(cur_motion == "random")
        act_rand_mo.triggered.connect(lambda: self._set_setting("motion_mode", "random"))
        motion_group.addAction(act_rand_mo)
        motion_menu.addAction(act_rand_mo)
        motion_menu.addSeparator()

        for key, label in MOTIONS:
            act = QAction(label, motion_menu, checkable=True)
            act.setChecked(cur_motion == key)
            act.triggered.connect(functools.partial(self._set_setting, "motion_mode", key))
            motion_group.addAction(act)
            motion_menu.addAction(act)
        menu.addMenu(motion_menu)

        # Monitor Mode Submenu
        mon_menu = QMenu("🖥️ 등장 모니터 범위", menu)
        mon_group = QActionGroup(mon_menu)
        mon_group.setExclusive(True)
        cur_mon = self.window.settings.get("monitor_mode", "all")
        for val, lbl in (("all", "모든 모니터 무작위"), ("primary", "주 모니터만")):
            act = QAction(lbl, mon_menu, checkable=True)
            act.setChecked(cur_mon == val)
            act.triggered.connect(functools.partial(self._set_setting, "monitor_mode", val))
            mon_group.addAction(act)
            mon_menu.addAction(act)
        menu.addMenu(mon_menu)

        # Duration Submenu
        dur_menu = QMenu("⏱️ 말풍선 유지 시간", menu)
        dur_group = QActionGroup(dur_menu)
        dur_group.setExclusive(True)
        cur_dur = self.window.settings.get("duration_ms", 12000)
        for ms, lbl in ((8000, "8초"), (12000, "12초 (기본)"), (18000, "18초"), (0, "수동으로 닫을 때까지")):
            act = QAction(lbl, dur_menu, checkable=True)
            act.setChecked(cur_dur == ms)
            act.triggered.connect(functools.partial(self._set_setting, "duration_ms", ms))
            dur_group.addAction(act)
            dur_menu.addAction(act)
        menu.addMenu(dur_menu)

        menu.addSeparator()

        act_reload = QAction("🔄 커스텀 모델 다시 스캔", menu)
        act_reload.triggered.connect(self._reload_models)
        menu.addAction(act_reload)

        act_open_dir = QAction("📂 models 폴더 열기", menu)
        act_open_dir.triggered.connect(lambda: subprocess.Popen(["explorer", str(MODELS_DIR)]))
        menu.addAction(act_open_dir)

        menu.addSeparator()

        act_quit = QAction("❌ 종료", menu)
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)

    def _set_setting(self, key: str, val: Any) -> None:
        self.window.settings[key] = val
        self.window.save_settings()

    def _apply_settings_patch(self, patch: dict[str, Any]) -> None:
        if not isinstance(patch, dict):
            return
        if isinstance(patch.get("sources"), dict):
            sources = dict(DEFAULT_SOURCES)
            cur = self.window.settings.get("sources")
            if isinstance(cur, dict):
                sources.update({k: bool(v) for k, v in cur.items() if k in DEFAULT_SOURCES})
            for k, v in patch["sources"].items():
                nk = SOURCE_ALIASES.get(str(k), str(k))
                if nk == "ai_agents":
                    for pk in AI_PERSONA_KEYS:
                        sources[pk] = bool(v)
                elif nk in DEFAULT_SOURCES:
                    sources[nk] = bool(v)
            self.window.settings["sources"] = sources
        for key in ("model_mode", "motion_mode", "framing_mode", "click_through", "mouse_tracking", "head_patting", "monitor_mode", "duration_ms"):
            if key in patch:
                self.window.settings[key] = bool(patch[key]) if key in ("click_through", "mouse_tracking", "head_patting") else patch[key]
        self.window.save_settings()
        self._build_menu()
        if hasattr(self, "panel") and self.panel.isVisible():
            self.panel.refresh_all()

    def _set_framing_and_preview(self, mode: str) -> None:
        self._set_setting("framing_mode", mode)
        mid = self.window.last_model_id
        cur_m = next((m for m in self.window.models if m["id"] == mid), None)
        if mode == "full" and (not cur_m or not cur_m.get("supportsFullBody")):
            full_m = next((m for m in self.window.models if m.get("supportsFullBody")), None)
            if full_m:
                mid = full_m["id"]
        self.window.handle_notification(
            {
                "model_id": mid,
                "framing_mode": mode,
                "motion": "taskbar_climb",
                "mood": "happy",
                "summary": "전신 모드로 전환했어요! ✨" if mode == "full" else "상반신 모드로 전환했어요! ✨",
                "duration_ms": 4500,
                "force": True,
            }
        )

    def _toggle_click_through(self, checked: bool) -> None:
        self._set_setting("click_through", bool(checked))
        if checked:
            self.window._set_click_through(True, force=True)

    def _toggle_source(self, key: str, checked: bool) -> None:
        sources = dict(DEFAULT_SOURCES)
        cur = self.window.settings.get("sources")
        if isinstance(cur, dict):
            sources.update({k: bool(v) for k, v in cur.items() if k in DEFAULT_SOURCES})
        sources[key] = bool(checked)
        self.window.settings["sources"] = sources
        self.window.save_settings()
        self._build_menu()
        short_label = dict((k, s) for k, _, s in SOURCE_MENU_ITEMS).get(key, key)
        msg = f"{short_label} 알림을 켰어요! ✨" if checked else f"🔕 {short_label} 알림을 껐어요."
        self.window.handle_notification(
            {
                "mood": "happy" if checked else "explain",
                "summary": msg,
                "duration_ms": 3500,
                "force": True,
            }
        )

    def _select_and_preview_model(self, model_id: str) -> None:
        self._set_setting("model_mode", model_id)
        self._trigger_demo(model_id=model_id)

    def _reload_models(self) -> None:
        self.window.reload_models()
        self._build_menu()
        self.window.handle_notification(
            {
                "mood": "happy",
                "summary": f"모델 폴더를 다시 스캔했어요! 현재 총 {len(self.window.models)}개의 스타일을 사용할 수 있습니다.",
            }
        )

    def _quit(self) -> None:
        try:
            self.watcher.stop()
        except Exception:
            pass
        self.tray.hide()
        self.server.shutdown()
        self.app.quit()

    def run(self) -> int:
        return self.app.exec()


def main() -> int:
    try:
        tray_app = AntigravityTrayApp()
    except OSError as exc:
        # Already running on this port — ask the running daemon to open its Control Panel!
        try:
            import urllib.request
            req = urllib.request.Request(f"http://{HOST}:{PORT}/api/open_panel", data=b"{}", method="POST")
            urllib.request.urlopen(req, timeout=1.5)
        except Exception:
            pass
        print(f"[INFO] Antigravity-chan daemon already running ({exc}).")
        return 0
    except Exception:
        import traceback
        try:
            APP_ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
            with APP_ERROR_LOG.open("a", encoding="utf-8") as f:
                f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] Startup crash:\n")
                f.write(traceback.format_exc())
        except Exception:
            pass
        return 1
    try:
        return tray_app.run()
    except Exception:
        import traceback
        try:
            APP_ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
            with APP_ERROR_LOG.open("a", encoding="utf-8") as f:
                f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] Runtime crash:\n")
                f.write(traceback.format_exc())
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
