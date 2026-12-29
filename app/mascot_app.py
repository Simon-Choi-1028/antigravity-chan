"""
Antigravity-chan Multi-Style / Multi-Motion Desktop Mascot App
- Transparent always-on-top PySide6 + QtWebEngine overlay (2D, 3D GLB/Three.js, Pixel, Gekkiga)
- Stays hidden in the Windows System Tray until triggered by Antigravity Stop hook or HTTP/CLI
- Pops in at a random monitor coordinate / screen edge with 8 diverse entrance motions (Silent)
"""
from __future__ import annotations

import io
import sys
import time
from pathlib import Path


def _ensure_safe_stdio() -> None:
    """Prevent crashes when console=False leaves stdout/stderr as None or cp949 pipes receive Korean/emoji."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            setattr(sys, name, io.StringIO())
            continue
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


_ensure_safe_stdio()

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

# Fast graceful `--quit` entry point (used by installer/uninstaller before replacing binaries)
if "--quit" in sys.argv:
    import urllib.request
    try:
        _req = urllib.request.Request("http://127.0.0.1:47821/api/quit", data=b"{}", method="POST")
        with urllib.request.urlopen(_req, timeout=1.5) as _resp:
            _resp.read()
    except Exception:
        pass
    _deadline = time.monotonic() + 4.0
    while time.monotonic() < _deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:47821/health", timeout=0.25) as _resp:
                _resp.read()
            time.sleep(0.08)
        except Exception:
            break
    sys.exit(0)

# Ultra-fast pre-Qt CLI entry point (`--notify`, `--run`, `--timer`, `--dnd`)
if any(fl in sys.argv[1:] for fl in ("--notify", "--run", "--timer", "--dnd")):
    _bundle = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    _app_dir = str(_bundle / "app")
    if _app_dir not in sys.path:
        sys.path.insert(0, _app_dir)
    import cli_runner
    sys.exit(cli_runner.run_cli(sys.argv[1:], root_dir=_bundle))


def _forward_if_daemon_running(argv: list[str]) -> bool:
    """If the daemon is already listening on 127.0.0.1:47821, forward action before loading PySide6/QtWebEngine."""
    import json as _json
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:47821/health", timeout=0.4) as _resp:
            if _resp.status != 200:
                return False
    except Exception:
        return False

    try:
        if "--greet" in argv and "--panel" not in argv:
            _body = _json.dumps(
                {
                    "mood": "happy",
                    "voice_category": "greeting",
                    "summary": "콘콘키츠네~! 시라카미 후부키가 시스템 트레이에서 대기 중이에요! 🌽✨\n알림이 오면 바로 뿅 등장해 알려드릴게요!",
                },
                ensure_ascii=False,
            ).encode("utf-8")
            _req = urllib.request.Request(
                "http://127.0.0.1:47821/notify",
                data=_body,
                headers={"Content-Type": "application/json; charset=utf-8"},
                method="POST",
            )
            with urllib.request.urlopen(_req, timeout=1.5) as _resp:
                _resp.read()
        else:
            _body = _json.dumps({"page": 0}, ensure_ascii=False).encode("utf-8")
            _req = urllib.request.Request(
                "http://127.0.0.1:47821/api/open_panel",
                data=_body,
                headers={"Content-Type": "application/json; charset=utf-8"},
                method="POST",
            )
            with urllib.request.urlopen(_req, timeout=1.5) as _resp:
                _resp.read()
    except Exception:
        pass
    return True


if __name__ == "__main__" and _forward_if_daemon_running(sys.argv[1:]):
    sys.exit(0)

import ctypes
from ctypes import wintypes
import functools
import http.server
import json
import os
import random
import re
import socket
import struct
import subprocess
import threading
import urllib.parse
import uuid
import webbrowser
from typing import Any, Callable

# Ensure sibling modules in app/ are importable regardless of cwd
APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from notification_hub import (
    DEFAULT_HUB_SOURCES,
    HubScheduler,
    NotificationHistoryStore,
    SOURCE_DISPLAY_LABELS,
    evaluate_notification_gate,
    list_running_process_names,
    parse_duration_spec,
)
from notification_watcher import WindowsNotificationWatcher
import updater
from version import APP_VERSION

# Enable smooth 120 FPS WebGL for Live2D models inside transparent QtWebEngine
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
try:
    from PySide6.QtWebEngineCore import QWebEngineSettings
except Exception:
    QWebEngineSettings = None  # type: ignore[assignment]
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon

ROOT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
IS_FROZEN = getattr(sys, "frozen", False)
USER_DATA_DIR = (Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Antigravity-chan") if IS_FROZEN else ROOT_DIR
WEB_DIR = ROOT_DIR / "app" / "web"
MODELS_DIR = ROOT_DIR / "models"
REGISTRY_PATH = MODELS_DIR / "registry.json"
ACCESSORIES_DIR = MODELS_DIR / "accessories"
ACCESSORIES_MANIFEST_PATH = ACCESSORIES_DIR / "accessories.json"
ACCESSORY_SLOT_ORDER: tuple[str, ...] = (
    "shoulder_l",
    "shoulder_r",
    "neck",
    "ear_side",
    "head",
    "face",
    "eyewear",
    "mic",
)
SETTINGS_PATH = USER_DATA_DIR / "settings.json"
HISTORY_PATH = USER_DATA_DIR / "history.json"
WEB_CONSOLE_LOG = USER_DATA_DIR / "hooks" / "web_console.log"
APP_ERROR_LOG = USER_DATA_DIR / "hooks" / "app_error.log"
HOST = "127.0.0.1"
PORT = 47821

WINDOW_W = 640
WINDOW_H_BUST = 380
WINDOW_H_FULL = 560
WINDOW_H = WINDOW_H_BUST
FUBUKI_MODEL_IDS: frozenset[str] = frozenset({
    "fubuki-live2d",
    "fubuki-glasses-live2d",
    "fubuki-kurokami-live2d",
})

# Win32 click-through & activation constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_CLICK_FLAGS = SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
VK_LBUTTON = 0x01

# Thread-safe RAM cache for static assets (models/textures/voices)
_FILE_CACHE: dict[Path, tuple[float, str, bytes]] = {}
_FILE_CACHE_LOCK = threading.Lock()


def clear_file_cache() -> None:
    with _FILE_CACHE_LOCK:
        _FILE_CACHE.clear()


def _warm_asset_cache() -> None:
    targets: list[Path] = []
    if MODELS_DIR.exists():
        for p in MODELS_DIR.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".json", ".moc3", ".png", ".jpg", ".mp3", ".ogg", ".wav", ".m4a"):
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
                ".mp3": "audio/mpeg",
                ".ogg": "audio/ogg",
                ".wav": "audio/wav",
                ".m4a": "audio/mp4",
            }.get(ext, "application/octet-stream")
            with _FILE_CACHE_LOCK:
                _FILE_CACHE[p] = (st.st_mtime, ctype, data)
        except Exception:
            pass

DEFAULT_SOURCES: dict[str, bool] = dict(DEFAULT_HUB_SOURCES)
SOURCE_ALIASES: dict[str, str] = {
    "messenger": "messengers",
    "messengers": "messengers",
    "chat": "messengers",
    "phone": "phone_link",
    "phone_link": "phone_link",
    "mail": "mail_calendar",
    "calendar": "mail_calendar",
    "mail_calendar": "mail_calendar",
    "browser": "browsers",
    "browsers": "browsers",
    "web": "browsers",
    "dev": "dev_tools",
    "terminal": "dev_tools",
    "dev_tools": "dev_tools",
    "media": "media_games",
    "game": "media_games",
    "games": "media_games",
    "media_games": "media_games",
    "sys": "system",
    "system": "system",
    "windows": "system",
    "other": "other_apps",
    "other_apps": "other_apps",
    "timer": "timers",
    "timers": "timers",
    "alarm": "timers",
    "pomodoro": "timers",
    "cli": "cli_webhook",
    "webhook": "cli_webhook",
    "cli_webhook": "cli_webhook",
    "monitor": "pc_monitor",
    "battery": "pc_monitor",
    "process": "pc_monitor",
    "pc_monitor": "pc_monitor",
    "antigravity": "antigravity",
    "gemini": "antigravity",
    "codex": "codex",
    "openai": "codex",
    "chatgpt": "codex",
    "claude": "claude",
    "anthropic": "claude",
    "ai_agent": "ai_agents",
    "ai_agents": "ai_agents",
}
AI_PERSONA_KEYS: tuple[str, ...] = ("antigravity", "codex", "claude")
SOURCE_MENU_ITEMS: list[tuple[str, str, str]] = [
    ("messengers", "메신저 · 채팅 (카카오톡 · Discord · Slack · Teams · Telegram)", "메신저"),
    ("phone_link", "휴대폰과 연결 (문자 · 모바일 카톡 · 모바일 앱)", "휴대폰과 연결"),
    ("mail_calendar", "메일 · 캘린더 · 일정 (Outlook · Gmail · Notion · 일정)", "메일 · 캘린더"),
    ("browsers", "웹 브라우저 · 다운로드 (Chrome · Edge · 웨일 · Firefox)", "브라우저"),
    ("dev_tools", "개발 도구 · 터미널 (VS Code · 터미널 · Docker · IDE)", "개발 도구"),
    ("media_games", "미디어 · 게임 (Steam · Xbox · Spotify · YouTube · OBS)", "미디어 · 게임"),
    ("system", "Windows 시스템 · 보안 (업데이트 · 보안 · 장치 · 저장소)", "Windows 시스템"),
    ("other_apps", "기타 모든 Windows 앱 알림", "기타 앱"),
    ("timers", "내장 타이머 · 알람 · 뽀모도로", "타이머 · 알람"),
    ("cli_webhook", "CLI 명령 완료 · 로컬 웹훅 API", "명령어 · 웹훅"),
    ("pc_monitor", "PC 상태 모니터 (배터리 · 리소스 · 프로세스 종료 감지)", "PC 상태 모니터"),
    ("ai_agents", "AI 코딩 에이전트 훅 (부가 연동 · Antigravity / Claude / Codex)", "AI 에이전트"),
]

MOTIONS: list[tuple[str, str]] = [
    ("taskbar_eye_peek", "작업표시줄 잡고 손만 빼꼼"),
    ("taskbar_bust_lean", "작업표시줄 짚고 상반신 내밀기"),
    ("window_top_peek", "열려있는 창 상단 잡고 빼꼼"),
    ("edge_peek_right", "오른쪽 베젤 잡고 빼꼼"),
    ("edge_peek_left", "왼쪽 베젤 잡고 빼꼼"),
    ("edge_hang_top", "화면 상단에서 거꾸로 빼꼼"),
]
MOTION_LABELS = dict(MOTIONS)


def compute_scaled_geometry(
    mascot_scale: int | float = 100,
    use_full: bool = False,
    has_question: bool = False,
) -> tuple[float, int, int, int, int]:
    """Return (scale_factor, char_w, win_w, win_h, ledge_margin) for mascot_scale 60..150%."""
    try:
        pct = max(60, min(150, int(round(float(mascot_scale or 100)))))
    except Exception:
        pct = 100
    s = pct / 100.0
    char_w = int(round(360 * s))
    char_h = int(round((540 if use_full else 360) * s))
    ledge_margin = max(6, int(round(10 * s)))
    win_w = max(480, char_w + 280)
    win_h = max(360 if has_question else 250, char_h + 24)
    return s, char_w, win_w, win_h, ledge_margin


def classify_voice_category(
    raw: dict[str, Any],
    src: str,
    mood: str,
    has_question: bool,
) -> str:
    """Choose the contextual Fubuki voice bucket matching actual notification meaning."""
    explicit = str(raw.get("voice_category") or "").strip().lower()
    if explicit:
        return explicit
    if has_question:
        return "question"
    if mood == "panic":
        return "panic"
    summary = str(raw.get("summary") or "")
    source_label = str(raw.get("source_label") or "")
    if src == "timers":
        if "취소" in summary:
            return "info"
        if "시작" in summary:
            return "focus_start"
        return "timer"
    if src == "system":
        if "방해 금지" in source_label and "켰어요" in summary:
            return "focus_start"
        return "info"
    if src in ("messengers", "phone_link", "mail_calendar", "browsers", "media_games", "other_apps"):
        return "message"
    if src in ("cli_webhook", "dev_tools", "ai_agents", "antigravity", "codex", "claude", "pc_monitor"):
        return "complete"
    if mood == "explain":
        return "info"
    return "greeting"


LEDGE_MARGIN = 10
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
WS_EX_TOOLWINDOW = 0x00000080

_WIN32_APIS_CACHE: dict[str, Any] | None = None


def _norm_hwnd(h: Any) -> int:
    return (int(h) & 0xFFFFFFFFFFFFFFFF) if h else 0


class _WIN32_POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _WIN32_RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _WIN32_MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _WIN32_RECT),
        ("rcWork", _WIN32_RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


def _win32_apis() -> dict[str, Any]:
    global _WIN32_APIS_CACHE
    if _WIN32_APIS_CACHE is not None:
        return _WIN32_APIS_CACHE
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi

    get_wlp = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    get_wlp.argtypes = [wintypes.HWND, ctypes.c_int]
    get_wlp.restype = ctypes.c_ssize_t

    set_wlp = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    set_wlp.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    set_wlp.restype = ctypes.c_ssize_t

    set_wpos = user32.SetWindowPos
    set_wpos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    set_wpos.restype = wintypes.BOOL

    get_async_key = user32.GetAsyncKeyState
    get_async_key.argtypes = [ctypes.c_int]
    get_async_key.restype = ctypes.c_short

    is_window = user32.IsWindow
    is_window.argtypes = [wintypes.HWND]
    is_window.restype = wintypes.BOOL

    is_visible = user32.IsWindowVisible
    is_visible.argtypes = [wintypes.HWND]
    is_visible.restype = wintypes.BOOL

    is_iconic = user32.IsIconic
    is_iconic.argtypes = [wintypes.HWND]
    is_iconic.restype = wintypes.BOOL

    is_zoomed = user32.IsZoomed
    is_zoomed.argtypes = [wintypes.HWND]
    is_zoomed.restype = wintypes.BOOL

    get_pid = user32.GetWindowThreadProcessId
    get_pid.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    get_pid.restype = wintypes.DWORD

    get_cls = user32.GetClassNameW
    get_cls.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    get_cls.restype = ctypes.c_int

    get_rect = user32.GetWindowRect
    get_rect.argtypes = [wintypes.HWND, ctypes.POINTER(_WIN32_RECT)]
    get_rect.restype = wintypes.BOOL

    win_from_pt = user32.WindowFromPoint
    win_from_pt.argtypes = [_WIN32_POINT]
    win_from_pt.restype = wintypes.HWND

    get_ancestor = user32.GetAncestor
    get_ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
    get_ancestor.restype = wintypes.HWND

    wnd_enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    enum_windows = user32.EnumWindows
    enum_windows.argtypes = [wnd_enum_proc, wintypes.LPARAM]
    enum_windows.restype = wintypes.BOOL

    mon_enum_proc = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HANDLE,
        wintypes.HANDLE,
        ctypes.POINTER(_WIN32_RECT),
        wintypes.LPARAM,
    )
    enum_monitors = user32.EnumDisplayMonitors
    enum_monitors.argtypes = [wintypes.HANDLE, ctypes.POINTER(_WIN32_RECT), mon_enum_proc, wintypes.LPARAM]
    enum_monitors.restype = wintypes.BOOL

    get_mon_info = user32.GetMonitorInfoW
    get_mon_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(_WIN32_MONITORINFOEXW)]
    get_mon_info.restype = wintypes.BOOL

    dwm_get = dwmapi.DwmGetWindowAttribute
    dwm_get.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwm_get.restype = ctypes.c_long

    set_fg = user32.SetForegroundWindow
    set_fg.argtypes = [wintypes.HWND]
    set_fg.restype = wintypes.BOOL

    get_fg = user32.GetForegroundWindow
    get_fg.argtypes = []
    get_fg.restype = wintypes.HWND

    _WIN32_APIS_CACHE = {
        "GetWindowLongPtrW": get_wlp,
        "SetWindowLongPtrW": set_wlp,
        "SetWindowPos": set_wpos,
        "GetAsyncKeyState": get_async_key,
        "IsWindow": is_window,
        "IsWindowVisible": is_visible,
        "IsIconic": is_iconic,
        "IsZoomed": is_zoomed,
        "GetWindowThreadProcessId": get_pid,
        "GetClassNameW": get_cls,
        "GetWindowRect": get_rect,
        "WindowFromPoint": win_from_pt,
        "GetAncestor": get_ancestor,
        "WNDENUMPROC": wnd_enum_proc,
        "EnumWindows": enum_windows,
        "MONITORENUMPROC": mon_enum_proc,
        "EnumDisplayMonitors": enum_monitors,
        "GetMonitorInfoW": get_mon_info,
        "DwmGetWindowAttribute": dwm_get,
        "SetForegroundWindow": set_fg,
        "GetForegroundWindow": get_fg,
    }
    return _WIN32_APIS_CACHE


def _enum_win32_monitors() -> list[dict[str, Any]]:
    if sys.platform != "win32":
        return []
    out: list[dict[str, Any]] = []
    try:
        w32 = _win32_apis()

        def cb(hmon, _hdc, _lprc, _data):
            info = _WIN32_MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(_WIN32_MONITORINFOEXW)
            if w32["GetMonitorInfoW"](hmon, ctypes.byref(info)):
                out.append(
                    {
                        "device": str(info.szDevice or ""),
                        "rect": (
                            int(info.rcMonitor.left),
                            int(info.rcMonitor.top),
                            int(info.rcMonitor.right),
                            int(info.rcMonitor.bottom),
                        ),
                        "is_primary": bool(info.dwFlags & 1),
                    }
                )
            return True

        w32["EnumDisplayMonitors"](None, None, w32["MONITORENUMPROC"](cb), 0)
    except Exception:
        return []
    return out


def _extract_gdi_display_number(device_name: str) -> int | None:
    m = re.search(r"DISPLAY(\d+)", str(device_name or ""), re.IGNORECASE)
    if not m:
        return None
    try:
        n = int(m.group(1))
        return n if n >= 1 else None
    except Exception:
        return None


def list_display_monitors(
    screens: list[Any] | None = None,
    primary: Any | None = None,
    win32_monitors: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Enumerate monitors matching Windows Display 1, 2, ... numbering and badges."""
    if screens is None:
        try:
            screens = list(QGuiApplication.screens() or [])
        except Exception:
            screens = []
    if primary is None:
        try:
            primary = QGuiApplication.primaryScreen()
        except Exception:
            primary = None
    if primary is None and screens:
        primary = screens[0]
    if win32_monitors is None:
        win32_monitors = _enum_win32_monitors()

    entries: list[dict[str, Any]] = []
    for idx, scr in enumerate(screens):
        geo = scr.geometry()
        dpr = float(scr.devicePixelRatio() or 1.0)
        gl, gt, gw, gh = int(geo.left()), int(geo.top()), int(geo.width()), int(geo.height())
        phys_w = int(round(gw * dpr))
        phys_h = int(round(gh * dpr))
        pl = int(round(gl * dpr))
        pt = int(round(gt * dpr))
        pr, pb = pl + phys_w, pt + phys_h

        try:
            s_name = str(scr.name() or "")
        except Exception:
            s_name = ""

        is_prim = bool(scr is primary or scr == primary)
        device = s_name
        gdi_num = _extract_gdi_display_number(s_name)

        if win32_monitors:
            best = None
            for wm in win32_monitors:
                wm_dev = str(wm.get("device") or "")
                if s_name and wm_dev and wm_dev.lower() == s_name.lower():
                    best = wm
                    break
            if best is None:
                best_area = -1
                for wm in win32_monitors:
                    rl, rt, rr, rb = wm.get("rect") or (0, 0, 0, 0)
                    ix = max(0, min(pr, rr) - max(pl, rl))
                    iy = max(0, min(pb, rb) - max(pt, rt))
                    area = ix * iy
                    if area > best_area and area > 0:
                        best_area = area
                        best = wm
            if best is not None:
                device = str(best.get("device") or device)
                gdi_num = _extract_gdi_display_number(device) or gdi_num
                if best.get("is_primary"):
                    is_prim = True

        entries.append(
            {
                "screen": scr,
                "device": device,
                "gdi_num": gdi_num,
                "left": gl,
                "top": gt,
                "width": phys_w,
                "height": phys_h,
                "is_primary": is_prim,
                "orig_idx": idx,
            }
        )

    has_gdi = any(e["gdi_num"] is not None for e in entries)
    if has_gdi:
        entries.sort(key=lambda e: (0 if e["gdi_num"] is not None else 1, e["gdi_num"] or 9999, e["left"], e["top"], e["orig_idx"]))
    else:
        entries.sort(key=lambda e: (0 if e["is_primary"] else 1, e["left"], e["top"], e["orig_idx"]))

    result: list[dict[str, Any]] = []
    for num, e in enumerate(entries, start=1):
        suffix = " · 주 디스플레이" if e["is_primary"] else ""
        label = f"디스플레이 {num} ({e['width']}×{e['height']}{suffix})"
        result.append(
            {
                "id": f"display:{num}",
                "number": num,
                "device": e["device"],
                "width": e["width"],
                "height": e["height"],
                "is_primary": e["is_primary"],
                "label": label,
                "screen": e["screen"],
            }
        )
    return result


def normalize_monitor_mode(mode: Any, monitors: list[dict[str, Any]] | None = None) -> str:
    raw = str(mode or "display:1").strip().lower()
    if raw == "all":
        return "all"
    if monitors is None:
        monitors = list_display_monitors()
    prim = next((m for m in monitors if m.get("is_primary")), monitors[0] if monitors else None)
    prim_id = str(prim["id"]) if prim else "display:1"
    if raw == "primary":
        return prim_id
    if raw.startswith("display:"):
        if any(m.get("id") == raw for m in monitors) or not monitors:
            return raw
        return prim_id
    return prim_id


def resolve_target_screens(mode: Any, monitors: list[dict[str, Any]] | None = None) -> list[Any]:
    if monitors is None:
        monitors = list_display_monitors()
    if not monitors:
        return []
    norm = normalize_monitor_mode(mode, monitors)
    if norm == "all":
        return [m["screen"] for m in monitors]
    match = next((m for m in monitors if m.get("id") == norm), None)
    if match is not None:
        return [match["screen"]]
    prim = next((m for m in monitors if m.get("is_primary")), monitors[0])
    return [prim["screen"]]


class ReusableThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def load_models() -> list[dict[str, Any]]:
    """Load strictly the built-in Fubuki Live2D models listed in models/registry.json."""
    models: list[dict[str, Any]] = []
    if not REGISTRY_PATH.exists():
        return models
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        for m in data.get("models", []):
            if not isinstance(m, dict):
                continue
            mid = str(m.get("id") or "")
            if not mid.startswith("fubuki-") or m.get("kind") != "live2d":
                continue
            rel = str(m.get("model3") or "").lstrip("/")
            if not rel or not (ROOT_DIR / rel).exists():
                continue
            models.append(m)
    except Exception as exc:
        print(f"[WARN] Failed reading registry.json: {exc}")
    return models


def load_accessory_catalog() -> dict[str, Any]:
    """Load Fubuki Live2D accessory manifest (models/accessories/accessories.json)."""
    empty: dict[str, Any] = {"version": APP_VERSION, "slots": [], "presets": [], "accessories": []}
    if not ACCESSORIES_MANIFEST_PATH.exists():
        return empty
    try:
        data = json.loads(ACCESSORIES_MANIFEST_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return empty
        valid_items = []
        for item in data.get("accessories") or []:
            if not isinstance(item, dict) or not item.get("id") or not item.get("url"):
                continue
            rel = str(item["url"]).lstrip("/")
            if not (ROOT_DIR / rel).exists():
                continue
            valid_items.append(item)
        return {
            "version": str(data.get("version") or APP_VERSION),
            "slots": list(data.get("slots") or []),
            "presets": list(data.get("presets") or []),
            "accessories": valid_items,
        }
    except Exception as exc:
        print(f"[WARN] Failed reading accessories.json: {exc}")
        return empty


def normalize_accessories(raw_ids: Any, catalog: dict[str, Any] | None = None) -> list[str]:
    """Validate accessory IDs, enforce 1 item per slot (later wins), and return canonical slot order."""
    if catalog is None:
        catalog = load_accessory_catalog()
    by_id = {str(a["id"]): a for a in (catalog.get("accessories") or []) if isinstance(a, dict) and a.get("id")}
    if not isinstance(raw_ids, (list, tuple, set)):
        return []
    slot_rank = {s: i for i, s in enumerate(ACCESSORY_SLOT_ORDER)}
    by_slot: dict[str, str] = {}
    for item in raw_ids:
        aid = str(item or "").strip()
        spec = by_id.get(aid)
        if not spec:
            continue
        slot = str(spec.get("slot") or "head")
        by_slot[slot] = aid
    ordered_slots = sorted(by_slot.keys(), key=lambda s: slot_rank.get(s, 99))
    return [by_slot[s] for s in ordered_slots]


def toggle_accessory_id(current_ids: Any, acc_id: str, catalog: dict[str, Any] | None = None) -> list[str]:
    """Toggle an accessory on/off; equipping replaces any existing item sharing the same slot."""
    if catalog is None:
        catalog = load_accessory_catalog()
    cur = normalize_accessories(current_ids, catalog)
    aid = str(acc_id or "").strip()
    by_id = {str(a["id"]): a for a in (catalog.get("accessories") or []) if isinstance(a, dict) and a.get("id")}
    if aid not in by_id:
        return cur
    if aid in cur:
        return [x for x in cur if x != aid]
    return normalize_accessories([*cur, aid], catalog)


def resolve_accessory_specs(acc_ids: Any, catalog: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Resolve normalized accessory IDs to full manifest spec dicts for JS rendering."""
    if catalog is None:
        catalog = load_accessory_catalog()
    by_id = {str(a["id"]): a for a in (catalog.get("accessories") or []) if isinstance(a, dict) and a.get("id")}
    return [dict(by_id[aid]) for aid in normalize_accessories(acc_ids, catalog) if aid in by_id]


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
    open_panel_requested = Signal(object)
    ready_received = Signal()
    dismiss_requested = Signal()
    next_style_requested = Signal()
    move_requested = Signal(int, int)
    sync_state_received = Signal(dict)
    quit_requested = Signal()
    question_received = Signal(dict)
    question_answered = Signal(dict)
    question_expired = Signal(str)
    focus_input_requested = Signal(bool)
    update_checked = Signal(object, bool, str)
    update_install_done = Signal(bool, str)
    history_updated = Signal()


def _normalize_question_options(raw_opts: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not isinstance(raw_opts, list):
        return out
    for opt in raw_opts:
        if isinstance(opt, str):
            lbl = opt.strip()
            if lbl:
                out.append({"label": lbl, "description": ""})
        elif isinstance(opt, dict):
            lbl = str(opt.get("label") or opt.get("value") or opt.get("text") or "").strip()
            desc = str(opt.get("description") or "").strip()
            if lbl:
                out.append({"label": lbl, "description": desc})
    return out


def normalize_question_spec(raw: dict[str, Any], wait: bool, question_id: str) -> dict[str, Any]:
    raw_q = raw.get("question") if isinstance(raw.get("question"), dict) else raw
    agent = str(raw_q.get("agent") or raw.get("app_id") or "AI Agent").strip() or "AI Agent"
    raw_persona = str(raw_q.get("persona") or raw.get("persona") or raw.get("source") or "").strip().lower()
    persona = SOURCE_ALIASES.get(raw_persona, raw_persona) if raw_persona else None
    if persona not in AI_PERSONA_KEYS:
        low_ag = agent.lower()
        if "claude" in low_ag or "anthropic" in low_ag:
            persona = "claude"
        elif "codex" in low_ag or "openai" in low_ag or "chatgpt" in low_ag:
            persona = "codex"
        elif "antigravity" in low_ag or "gemini" in low_ag:
            persona = "antigravity"

    norm_questions: list[dict[str, Any]] = []
    raw_items = raw_q.get("questions")
    if isinstance(raw_items, list):
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            q_text = str(item.get("question") or item.get("prompt") or "").strip()
            header = str(item.get("header") or "").strip()
            opts = _normalize_question_options(item.get("options"))
            multi = bool(item.get("multi_select") or item.get("is_multi_select") or item.get("multiSelect") or item.get("isMultiSelect"))
            allow_text = True if item.get("allow_text") is None else bool(item.get("allow_text"))
            placeholder = str(item.get("placeholder") or "직접 입력…").strip() or "직접 입력…"
            if q_text or opts:
                norm_questions.append(
                    {
                        "question": q_text or header or str(raw.get("summary") or "답변을 선택해주세요"),
                        "header": header,
                        "options": opts,
                        "multi_select": multi,
                        "allow_text": allow_text,
                        "placeholder": placeholder,
                    }
                )

    if not norm_questions:
        fallback_prompt = str(raw_q.get("prompt") or raw.get("summary") or "답변을 입력해주세요.").strip()
        opts = _normalize_question_options(raw_q.get("options"))
        multi = bool(raw_q.get("multi_select") or raw_q.get("is_multi_select") or raw_q.get("multiSelect") or raw_q.get("isMultiSelect"))
        allow_text = True if raw_q.get("allow_text") is None else bool(raw_q.get("allow_text"))
        norm_questions.append(
            {
                "question": fallback_prompt,
                "header": str(raw_q.get("header") or "").strip(),
                "options": opts,
                "multi_select": multi,
                "allow_text": allow_text,
                "placeholder": str(raw_q.get("placeholder") or "직접 입력…").strip() or "직접 입력…",
            }
        )

    kind = str(raw_q.get("kind") or "").strip().lower()
    if kind not in ("choice", "permission", "plan", "text"):
        kind = "choice" if any(q["options"] for q in norm_questions) else "text"

    is_demo = bool(raw_q.get("is_demo") or raw.get("is_demo", False))
    default_badge = {
        "permission": f"권한 요청 · {agent}",
        "plan": f"계획 승인 · {agent}",
        "choice": f"질문 · {agent}",
        "text": f"입력 요청 · {agent}",
    }.get(kind, f"질문 · {agent}")
    if is_demo and not raw_q.get("badge"):
        default_badge = "질문 테스트"
    badge = str(raw_q.get("badge") or default_badge).strip()

    approve_label = str(raw_q.get("approve_label") or ("승인 · 실행" if kind == "plan" else "허용")).strip()
    deny_label = str(raw_q.get("deny_label") or ("수정 요청" if kind == "plan" else "거부")).strip()
    skip_label = str(raw_q.get("skip_label") or ("창에서 입력 ↗" if wait else "닫기")).strip()

    try:
        origin_hwnd = int(raw_q.get("origin_hwnd") or raw.get("origin_hwnd") or 0)
    except Exception:
        origin_hwnd = 0

    return {
        "question_id": question_id,
        "kind": kind,
        "agent": agent,
        "persona": persona,
        "badge": badge,
        "blocking": bool(wait),
        "is_demo": is_demo,
        "origin_hwnd": origin_hwnd,
        "questions": norm_questions,
        "approve_label": approve_label,
        "deny_label": deny_label,
        "skip_label": skip_label,
    }


def _summarize_answer(spec: dict[str, Any], action: str, answers: dict[str, str], selected: list[str], text: str) -> str:
    if action == "approve":
        return text or spec.get("approve_label") or "허용"
    if action == "deny":
        return text or spec.get("deny_label") or "거부"
    if action == "answer":
        if len(answers) == 1:
            return next(iter(answers.values()))
        if len(answers) > 1:
            return "\n".join(f"{k}: {v}" for k, v in answers.items())
        if text:
            return text
        if selected:
            return ", ".join(selected)
    return ""


class QuestionBroker:
    """Thread-safe queue and blocking rendezvous broker for interactive speech-bubble questions."""

    def __init__(
        self,
        on_present: Callable[[dict[str, Any]], None],
        on_expired: Callable[[str], None] | None = None,
        can_accept: Callable[[str | None, bool, str], bool] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._on_present = on_present
        self._on_expired = on_expired
        self._can_accept = can_accept
        self._pending: dict[str, dict[str, Any]] = {}
        self._queue: list[str] = []
        self._active_id: str | None = None

    def _build_notify_payload(self, raw: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
        persona = spec.get("persona")
        first_q = spec["questions"][0]["question"] if spec.get("questions") else ""
        summary = str(raw.get("summary") or first_q or "답변이 필요해요!").strip()
        payload = dict(raw)
        payload["source"] = str(raw.get("source") or persona or "antigravity")
        if persona:
            payload["persona"] = persona
        payload["mood"] = str(raw.get("mood") or "explain")
        payload["summary"] = summary
        payload["duration_ms"] = 0
        payload["question"] = spec
        return payload

    def _advance_locked(self) -> dict[str, Any] | None:
        while self._queue:
            nxt_id = self._queue.pop(0)
            nxt = self._pending.get(nxt_id)
            if nxt is not None and nxt["result"] is None:
                self._active_id = nxt_id
                return nxt["notify_payload"]
        self._active_id = None
        return None

    def submit(self, raw: dict[str, Any], wait: bool = False, timeout_s: float = 120.0) -> dict[str, Any]:
        raw_q = raw.get("question") if isinstance(raw.get("question"), dict) else raw
        question_id = str(raw_q.get("question_id") or raw.get("question_id") or f"q_{uuid.uuid4().hex[:10]}")
        force = bool(raw.get("force", False))
        via = str(raw.get("via") or "hook").strip().lower()
        spec = normalize_question_spec(raw, wait=wait, question_id=question_id)

        if self._can_accept is not None and not self._can_accept(spec.get("persona"), force, via):
            return {
                "ok": True,
                "question_id": question_id,
                "action": "skip",
                "reason": "disabled",
                "answers": {},
                "selected": [],
                "text": "",
            }

        notify_payload = self._build_notify_payload(raw, spec)
        ev = threading.Event()
        entry: dict[str, Any] = {
            "spec": spec,
            "notify_payload": notify_payload,
            "event": ev,
            "result": None,
        }
        present_now = False
        with self._lock:
            self._pending[question_id] = entry
            if self._active_id is None:
                self._active_id = question_id
                present_now = True
            else:
                self._queue.append(question_id)

        if present_now:
            self._on_present(notify_payload)

        if not wait:
            return {"ok": True, "question_id": question_id, "status": "displayed"}

        clamped_timeout = min(max(float(timeout_s or 120.0), 0.5), 300.0)
        signaled = ev.wait(timeout=clamped_timeout)
        if not signaled:
            expired_active = False
            next_payload: dict[str, Any] | None = None
            with self._lock:
                cur = self._pending.get(question_id)
                if cur is not None and cur["result"] is None:
                    cur["result"] = {
                        "ok": True,
                        "question_id": question_id,
                        "action": "timeout",
                        "answers": {},
                        "selected": [],
                        "text": "",
                    }
                    self._pending.pop(question_id, None)
                    if self._active_id == question_id:
                        expired_active = True
                        next_payload = self._advance_locked()
                    elif question_id in self._queue:
                        self._queue.remove(question_id)
            if expired_active and self._on_expired is not None:
                self._on_expired(question_id)
            if next_payload is not None:
                self._on_present(next_payload)

        with self._lock:
            res = entry["result"]
        if res is None:
            return {
                "ok": True,
                "question_id": question_id,
                "action": "timeout",
                "answers": {},
                "selected": [],
                "text": "",
            }
        return dict(res)

    def resolve(
        self,
        question_id: str | None,
        payload: dict[str, Any],
        *,
        advance: bool = True,
        dismissing: bool = False,
    ) -> dict[str, Any] | None:
        with self._lock:
            qid = str(question_id or self._active_id or "")
            entry = self._pending.get(qid)
            if entry is None or entry["result"] is not None:
                return None

            spec = entry["spec"]
            raw_answers = payload.get("answers")
            answers: dict[str, str] = {}
            if isinstance(raw_answers, dict):
                for k, v in raw_answers.items():
                    sk = str(k).strip()
                    if sk:
                        answers[sk] = str(v)
            raw_sel = payload.get("selected")
            selected = [str(x).strip() for x in raw_sel if str(x).strip()] if isinstance(raw_sel, list) else []
            text = str(payload.get("text") or "").strip()

            raw_action = str(payload.get("action") or "").strip().lower()
            if raw_action not in ("answer", "approve", "deny", "skip", "timeout"):
                raw_action = "answer" if (answers or selected or text) else "skip"

            if raw_action == "answer" and not answers and spec.get("questions"):
                first_q = spec["questions"][0]["question"]
                if text:
                    answers[first_q] = text
                elif selected:
                    answers[first_q] = ", ".join(selected)

            result: dict[str, Any] = {
                "ok": True,
                "question_id": qid,
                "action": raw_action,
                "answers": answers,
                "selected": selected,
                "text": text,
            }
            if payload.get("reason"):
                result["reason"] = str(payload["reason"])

            entry["result"] = result
            self._pending.pop(qid, None)
            if qid in self._queue:
                self._queue.remove(qid)

            next_payload: dict[str, Any] | None = None
            if self._active_id == qid:
                next_payload = self._advance_locked() if advance else None
                if not advance:
                    self._active_id = None

            entry["event"].set()

        summary_answer = _summarize_answer(spec, raw_action, answers, selected, text)
        return {
            "question_id": qid,
            "action": raw_action,
            "blocking": bool(spec.get("blocking")),
            "is_demo": bool(spec.get("is_demo")),
            "origin_hwnd": int(spec.get("origin_hwnd") or 0),
            "summary_answer": summary_answer,
            "next_payload": next_payload,
            "dismissing": dismissing,
            "result": result,
        }

    def active_question(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._active_id:
                return None
            entry = self._pending.get(self._active_id)
            if entry is None or entry["result"] is not None:
                return None
            return dict(entry["spec"])

    def clear_all_skip(self) -> None:
        with self._lock:
            entries = list(self._pending.items())
            self._pending.clear()
            self._queue.clear()
            self._active_id = None
        for qid, entry in entries:
            if entry["result"] is None:
                entry["result"] = {
                    "ok": True,
                    "question_id": qid,
                    "action": "skip",
                    "reason": "shutdown",
                    "answers": {},
                    "selected": [],
                    "text": "",
                }
                entry["event"].set()


def _resolve_case_insensitive(base_dir: Path, rel_path: str) -> Path | None:
    """Resolve MMD/Live2D subpaths tolerating Windows backslashes and mixed case."""
    clean = rel_path.replace("\\", "/").lstrip("/")
    cand = (base_dir / clean).resolve()
    base_res = base_dir.resolve()
    if cand.is_relative_to(base_res) and cand.is_file():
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
    return cur if (cur.resolve().is_relative_to(base_res) and cur.is_file()) else None


class LocalMascotHTTPHandler(http.server.BaseHTTPRequestHandler):
    signals: BridgeSignals | None = None
    get_settings: Callable[[], dict[str, Any]] | None = None
    get_models: Callable[[], list[dict[str, Any]]] | None = None
    broker: QuestionBroker | None = None
    history: NotificationHistoryStore | None = None
    scheduler: HubScheduler | None = None

    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep console clean

    def _allowed_origin(self) -> str | None:
        origin = (self.headers.get("Origin") or "").strip().rstrip("/").lower()
        if not origin:
            return ""
        port = self.server.server_address[1] if getattr(self, "server", None) else PORT
        if origin in (f"http://{HOST}:{port}", f"http://localhost:{port}", f"http://{HOST}:{PORT}", f"http://localhost:{PORT}"):
            return origin
        return None

    def _check_origin(self) -> bool:
        allowed = self._allowed_origin()
        if allowed is None:
            raw = json.dumps({"error": "Forbidden origin"}, ensure_ascii=False).encode("utf-8")
            self.send_response(403)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return False
        return True

    def _send_json(self, code: int, obj: dict[str, Any]) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        allowed = self._allowed_origin()
        if allowed:
            self.send_header("Access-Control-Allow-Origin", allowed)
            self.send_header("Vary", "Origin")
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
                ".mp3": "audio/mpeg",
                ".ogg": "audio/ogg",
                ".wav": "audio/wav",
                ".m4a": "audio/mp4",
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

        if req_path.startswith("/api/") and not self._check_origin():
            return
        if req_path == "/health":
            self._send_json(200, {"status": "ok", "app": "antigravity-chan", "version": APP_VERSION})
            return
        if req_path == "/api/settings":
            cur = LocalMascotHTTPHandler.get_settings() if LocalMascotHTTPHandler.get_settings else {"sources": dict(DEFAULT_SOURCES)}
            self._send_json(200, cur)
            return
        if req_path == "/api/models":
            ms = LocalMascotHTTPHandler.get_models() if LocalMascotHTTPHandler.get_models else []
            self._send_json(200, {"models": ms})
            return
        if req_path == "/api/accessories":
            self._send_json(200, load_accessory_catalog())
            return
        if req_path == "/api/history":
            qs = urllib.parse.parse_qs(parsed.query)
            src = qs.get("source", [None])[0]
            q = qs.get("q", [""])[0]
            try:
                lim = max(1, min(200, int(qs.get("limit", ["100"])[0])))
            except Exception:
                lim = 100
            store = LocalMascotHTTPHandler.history
            items = store.list_items(source=src, query=q, limit=lim) if store else []
            today_cnt = store.today_count() if store else 0
            self._send_json(200, {"items": items, "today_count": today_cnt})
            return
        if req_path == "/api/timers":
            sched = LocalMascotHTTPHandler.scheduler
            st = sched.get_state() if sched else {"timer": {"active": False}, "pomodoro": {"active": False}}
            cur = LocalMascotHTTPHandler.get_settings() if LocalMascotHTTPHandler.get_settings else {}
            st["alarms"] = cur.get("alarms") if isinstance(cur.get("alarms"), list) else []
            self._send_json(200, st)
            return
        if req_path == "/api/processes":
            procs = sorted(list_running_process_names())[:150]
            self._send_json(200, {"processes": procs})
            return
        if req_path == "/api/question/active":
            active = LocalMascotHTTPHandler.broker.active_question() if LocalMascotHTTPHandler.broker else None
            self._send_json(200, {"active": active})
            return
        if req_path == "/" or req_path == "/index.html":
            self._serve_file(WEB_DIR / "index.html", cacheable=False)
            return
        if req_path in ("/live2d_ctrl.js", "/fubuki_voice.js", "/facial_filter.js"):
            self._serve_file(WEB_DIR / req_path.lstrip("/"), cacheable=False)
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
        self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        if not self._check_origin():
            return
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

        if req_path == "/api/webhook":
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw_body = self.rfile.read(length) if length > 0 else b""
            qs = urllib.parse.parse_qs(parsed.query)
            ctype = (self.headers.get("Content-Type") or "").lower()
            data: dict[str, Any] = {}
            if raw_body:
                text_body = raw_body.decode("utf-8", errors="ignore").strip()
                if "application/x-www-form-urlencoded" in ctype:
                    for fk, fv in urllib.parse.parse_qs(text_body).items():
                        if fv:
                            data[fk] = fv[0]
                elif text_body.startswith("{"):
                    try:
                        parsed_json = json.loads(text_body)
                        if isinstance(parsed_json, dict):
                            data.update(parsed_json)
                    except Exception as exc:
                        self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                        return
                elif text_body:
                    data["summary"] = text_body
            for qk in ("title", "message", "summary", "text", "app", "mood", "priority"):
                if qk in qs and qs[qk] and qk not in data:
                    data[qk] = qs[qk][0]
            app_lbl = str(data.get("app") or data.get("app_name") or data.get("source_label") or "웹훅 알림").strip()
            title_txt = str(data.get("title") or app_lbl).strip()
            msg_txt = str(data.get("summary") or data.get("message") or data.get("text") or title_txt or "웹훅 알림이 도착했어요!").strip()
            prio_val = data.get("priority")
            prio = prio_val in (True, 1, "1", "true", "yes")
            wh_payload: dict[str, Any] = {
                "source": "cli_webhook",
                "source_label": app_lbl,
                "app_name": app_lbl,
                "app_id": "HTTP.Webhook",
                "title_text": title_txt,
                "mood": str(data.get("mood") or "happy"),
                "priority": prio,
                "summary": msg_txt,
            }
            if self.signals:
                self.signals.notify_received.emit(wh_payload)
            self._send_json(200, {"ok": True, "status": "queued"})
            return

        if req_path == "/api/history/clear":
            if LocalMascotHTTPHandler.history is not None:
                LocalMascotHTTPHandler.history.clear()
            if self.signals:
                self.signals.history_updated.emit()
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/timers":
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                return
            sched = LocalMascotHTTPHandler.scheduler
            if sched is None:
                self._send_json(503, {"error": "Scheduler unavailable"})
                return
            act = str(payload.get("action") or "start_timer").strip().lower()
            try:
                if act == "start_timer":
                    sec = parse_duration_spec(payload.get("seconds") or payload.get("duration") or 60)
                    st = sched.start_timer(sec, str(payload.get("label") or "타이머"))
                elif act == "pause_timer":
                    st = sched.pause_timer(payload.get("paused"))
                elif act == "cancel_timer":
                    st = sched.cancel_timer()
                elif act == "start_pomodoro":
                    st = sched.start_pomodoro(
                        int(payload.get("focus_min") or 25),
                        int(payload.get("break_min") or 5),
                        bool(payload.get("auto_dnd", False)),
                    )
                elif act == "pause_pomodoro":
                    st = sched.pause_pomodoro(payload.get("paused"))
                elif act == "stop_pomodoro":
                    st = sched.stop_pomodoro()
                else:
                    self._send_json(400, {"error": f"Unknown timer action: {act}"})
                    return
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, {"ok": True, **st})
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
                merged_sources.update({k: bool(v) for k, v in cur["sources"].items() if k in DEFAULT_SOURCES})
            if isinstance(payload.get("sources"), dict):
                for k, v in payload["sources"].items():
                    nk = SOURCE_ALIASES.get(str(k), str(k))
                    if nk == "ai_agents":
                        merged_sources["ai_agents"] = bool(v)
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

        if req_path == "/api/sync_state":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                if self.signals:
                    self.signals.sync_state_received.emit(payload)
            except Exception as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                return
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/petting":
            if self.signals:
                self.signals.petting_heartbeat.emit()
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/open_panel":
            page_arg: Any = None
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length > 0:
                    body = self.rfile.read(length)
                    payload = json.loads(body.decode("utf-8", errors="ignore"))
                    if isinstance(payload, dict) and "page" in payload:
                        raw_page = payload.get("page")
                        if isinstance(raw_page, (int, str)) and not isinstance(raw_page, bool):
                            page_arg = raw_page
            except Exception:
                page_arg = None
            if self.signals:
                self.signals.open_panel_requested.emit(page_arg)
            self._send_json(200, {"ok": True})
            return

        if req_path == "/api/quit":
            if self.signals:
                self.signals.quit_requested.emit()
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

        if req_path == "/api/question":
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                return
            if LocalMascotHTTPHandler.broker is None:
                self._send_json(503, {"error": "Question broker unavailable"})
                return
            qs = urllib.parse.parse_qs(parsed.query)
            q_wait = qs.get("wait", [None])[0]
            wait = (q_wait in ("1", "true", "yes")) if q_wait is not None else bool(payload.get("wait", False))
            q_to = qs.get("timeout", [None])[0]
            try:
                timeout_s = float(q_to) if q_to is not None else float(payload.get("timeout_s", 120.0))
            except Exception:
                timeout_s = 120.0
            res = LocalMascotHTTPHandler.broker.submit(payload, wait=wait, timeout_s=timeout_s)
            self._send_json(200, res)
            return

        if req_path == "/api/question/answer":
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                return
            if LocalMascotHTTPHandler.broker is None:
                self._send_json(200, {"ok": True, "resolved": False})
                return
            qid = payload.get("question_id")
            info = LocalMascotHTTPHandler.broker.resolve(str(qid) if qid else None, payload)
            if info is not None and self.signals:
                self.signals.question_answered.emit(info)
            self._send_json(200, {"ok": True, "resolved": info is not None})
            return

        if req_path == "/api/focus_input":
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
            except Exception as exc:
                self._send_json(400, {"error": f"Invalid JSON: {exc}"})
                return
            if self.signals:
                self.signals.focus_input_requested.emit(bool(payload.get("focused", False)))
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
        self.last_direct_agent_ts: dict[str, float] = {}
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
        self._dragging_window: bool = False
        self._press_global: tuple[int, int] | None = None
        self._drag_last_global: tuple[int, int] | None = None
        self._drag_origin_char: bool = False
        self._current_is_full: bool = False
        self._current_anchor: str = "bottom"
        self._current_motion: str = "taskbar_bust_lean"
        self._is_peeking: bool = False
        self._peek_offset: tuple[int, int] = (0, 0)
        self._tracked_ledge_hwnd: int = 0
        self._tracked_ledge_rel_x: int = 0
        self._win_w: int = WINDOW_W
        self._win_h: int = WINDOW_H_BUST
        self._char_w: int = 360
        self._ledge_margin: int = LEDGE_MARGIN
        self._notif_seq: int = 0
        self._input_focused: bool = False
        self._active_question_id: str | None = None
        self.broker: QuestionBroker | None = None
        self.history: NotificationHistoryStore | None = None

        self.setWindowTitle("Antigravity-chan")
        self.setFixedSize(WINDOW_W, WINDOW_H_BUST)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet("background: transparent;")

        self.view = QWebEngineView(self)
        self.page_obj = LoggingWebPage(self.view)
        self.view.setPage(self.page_obj)
        self._load_retries: int = 0
        try:
            if QWebEngineSettings is not None:
                ws = self.page_obj.settings()
                if ws is not None:
                    ws.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        except Exception:
            pass
        try:
            rpt = getattr(self.page_obj, "renderProcessTerminated", None)
            if rpt is not None:
                rpt.connect(self._on_render_process_terminated)
        except Exception:
            pass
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
        self.signals.sync_state_received.connect(self._on_sync_state)
        self.signals.question_received.connect(self._on_question_received)
        self.signals.question_answered.connect(self._on_question_answered)
        self.signals.question_expired.connect(self._on_question_expired)
        self.signals.focus_input_requested.connect(self._set_input_focus)

    def _set_click_through(self, enabled: bool, force: bool = False) -> None:
        if sys.platform != "win32":
            self._is_click_through = enabled
            return
        if not force and self._is_click_through is enabled:
            return
        try:
            hwnd = _norm_hwnd(self.winId())
            if not hwnd:
                return
            w32 = _win32_apis()
            ex = int(w32["GetWindowLongPtrW"](hwnd, GWL_EXSTYLE))
            new_ex = ex | WS_EX_LAYERED
            if enabled:
                new_ex |= WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
            else:
                new_ex &= ~WS_EX_TRANSPARENT
                if self._input_focused:
                    new_ex &= ~WS_EX_NOACTIVATE
                else:
                    new_ex |= WS_EX_NOACTIVATE
            if new_ex != ex or force:
                w32["SetWindowLongPtrW"](hwnd, GWL_EXSTYLE, new_ex)
                w32["SetWindowPos"](hwnd, 0, 0, 0, 0, 0, SWP_CLICK_FLAGS)
            self._is_click_through = enabled
        except Exception:
            pass

    def _set_input_focus(self, focused: bool) -> None:
        self._input_focused = bool(focused)
        if self._input_focused:
            self._set_click_through(False, force=True)
            if sys.platform == "win32":
                try:
                    hwnd = _norm_hwnd(self.winId())
                    if hwnd:
                        _win32_apis()["SetForegroundWindow"](hwnd)
                except Exception:
                    pass
            try:
                self.raise_()
                self.activateWindow()
                self.view.setFocus(Qt.FocusReason.MouseFocusReason)
            except Exception:
                pass
        else:
            cur_ct = True if self._is_click_through is None else bool(self._is_click_through)
            self._set_click_through(cur_ct, force=True)

    def _on_hitmap(self, data: dict[str, Any]) -> None:
        if data.get("clear"):
            self._hitmap = {}
            self._is_exiting = True
            self._bubble_hover_since = None
            self._set_click_through(True)
            return
        self._hitmap = data

    def _point_in_no_drag(self, lx: int, ly: int) -> bool:
        rects = self._hitmap.get("no_drag_rects")
        if not isinstance(rects, list):
            return False
        for rc in rects:
            if isinstance(rc, (list, tuple)) and len(rc) == 4:
                rx, ry, rw, rh = rc
                if (rx - 2) <= lx <= (rx + rw + 2) and (ry - 2) <= ly <= (ry + rh + 2):
                    return True
        return False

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
                lbtn_down = bool(_win32_apis()["GetAsyncKeyState"](VK_LBUTTON) & 0x8000)
            except Exception:
                lbtn_down = False
        cur = QCursor.pos()
        if self._press_global is not None or self._dragging_window:
            if lbtn_down:
                if not self._dragging_window and self._press_global is not None:
                    if abs(cur.x() - self._press_global[0]) + abs(cur.y() - self._press_global[1]) >= 6:
                        self._dragging_window = True
                        self._drag_last_global = cur.x(), cur.y()
                        if self._drag_origin_char:
                            try:
                                self.view.page().runJavaScript("window.__SUPPRESS_NEXT_CLICK__ = true;")
                            except Exception:
                                pass
                if self._dragging_window and self._drag_last_global is not None:
                    dx = cur.x() - self._drag_last_global[0]
                    dy = cur.y() - self._drag_last_global[1]
                    if dx or dy:
                        self.move(self.x() + dx, self.y() + dy)
                    self._drag_last_global = (cur.x(), cur.y())
                return
            was_dragging = self._dragging_window
            self._press_global = None
            self._dragging_window = False
            self._drag_last_global = None
            self._drag_origin_char = False
            if was_dragging:
                if not self._current_is_full:
                    self._dock_bust_to_nearest_edge()
                else:
                    scr = QGuiApplication.screenAt(QPoint(self.x() + self._win_w // 2, self.y() + self._win_h // 2)) or QGuiApplication.primaryScreen()
                    if scr:
                        avail = scr.availableGeometry()
                        snap_y = avail.top() + avail.height() - self._win_h
                        if abs(self.y() - snap_y) <= 48:
                            self.move(self.x(), snap_y)
            return
        if lbtn_down and self._is_click_through is False:
            lx0 = cur.x() - self.x()
            ly0 = cur.y() - self.y()
            in_b0, in_c0 = self._point_hits_ui(lx0, ly0)
            b = self._hitmap.get("bubble")
            on_close = isinstance(b, (list, tuple)) and len(b) == 4 and lx0 >= (b[0] + b[2] - 30) and ly0 <= (b[1] + 28)
            on_interactive = self._point_in_no_drag(lx0, ly0)
            if (in_b0 and not on_close and not on_interactive) or in_c0:
                self._press_global = (cur.x(), cur.y())
                self._drag_origin_char = bool(in_c0 and not in_b0)
            return  # Keep interactive during click/drag!

        # Follow tracked open window top border if peeking over it!
        if self._tracked_ledge_hwnd and sys.platform == "win32":
            self._sync_tracked_window_ledge()

        lx = cur.x() - self.x()
        ly = cur.y() - self.y()
        in_bubble, in_char = self._point_hits_ui(lx, ly)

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

        if in_bubble:
            if self._bubble_hover_since is None:
                self._bubble_hover_since = time.monotonic()
        else:
            self._bubble_hover_since = None
        self._set_click_through(not (in_bubble or in_char))

    def _on_sync_state(self, data: dict[str, Any]) -> None:
        if data.get("release_peek") and self._is_peeking:
            dx = data.get("dx")
            dy = data.get("dy")
            ox = int(round(dx)) if isinstance(dx, (int, float)) else self._peek_offset[0]
            oy = int(round(dy)) if isinstance(dy, (int, float)) else self._peek_offset[1]
            self._is_peeking = False
            self._tracked_ledge_hwnd = 0
            self._current_anchor = "bottom"
            nx = self.x() + ox
            ny = self.y() + oy
            scr_d = QGuiApplication.screenAt(QPoint(self.x() + self._win_w // 2, self.y() + self._win_h // 2)) or QGuiApplication.primaryScreen()
            if scr_d:
                av_d = scr_d.availableGeometry()
                nx = max(av_d.left() - 40, min(nx, av_d.left() + av_d.width() - self._win_w + 40))
                ny = max(av_d.top(), min(ny, av_d.top() + av_d.height() - self._win_h))
            self.move(nx, ny)

    def _on_petting_heartbeat(self) -> None:
        if self._pet_since is None:
            self._pet_since = time.monotonic()
        if (time.monotonic() - self._pet_since) < 16.0 and self._failsafe_timer.isActive():
            if self._failsafe_timer.remainingTime() < 5500:
                self._failsafe_timer.start(5500)

    def _on_failsafe_timeout(self) -> None:
        if self._bubble_hover_since is not None and (time.monotonic() - self._bubble_hover_since) < 18.0:
            self._failsafe_timer.start(1500)
            return
        self._on_dismissed()

    def _get_dwm_rect_phys(self, hwnd: int) -> tuple[int, int, int, int] | None:
        rc = _WIN32_RECT()
        w32 = _win32_apis()
        nh = _norm_hwnd(hwnd)
        if not nh:
            return None
        try:
            hr = w32["DwmGetWindowAttribute"](nh, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rc), ctypes.sizeof(rc))
            if hr == 0:
                return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
        except Exception:
            pass
        try:
            if w32["GetWindowRect"](nh, ctypes.byref(rc)):
                return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
        except Exception:
            pass
        return None

    def _find_open_window_ledge(self, win_h: int = WINDOW_H_FULL) -> tuple[int, QPoint, str, int] | None:
        """Find a real visible non-minimized, non-maximized floating desktop window and return (hwnd, pos, side, rel_x)."""
        if sys.platform != "win32":
            return None
        w32 = _win32_apis()
        my_pid = os.getpid()
        skip_classes = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}
        front_occluders: list[tuple[int, int, int, int]] = []
        candidates: list[tuple[int, int, int, int, int, list[tuple[int, int, int, int]]]] = []

        def cb(hwnd, _):
            h = _norm_hwnd(hwnd)
            if not h or not w32["IsWindowVisible"](h) or w32["IsIconic"](h):
                return True
            pid = wintypes.DWORD(0)
            w32["GetWindowThreadProcessId"](h, ctypes.byref(pid))
            if pid.value == my_pid:
                return True
            cls_buf = ctypes.create_unicode_buffer(128)
            w32["GetClassNameW"](h, cls_buf, 128)
            if cls_buf.value in skip_classes:
                return True
            cloaked = ctypes.c_int(0)
            try:
                w32["DwmGetWindowAttribute"](h, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if cloaked.value != 0:
                    return True
            except Exception:
                pass
            rc = self._get_dwm_rect_phys(h)
            if not rc:
                return True
            l_p, t_p, r_p, b_p = rc
            if (r_p - l_p) < 40 or (b_p - t_p) < 24:
                return True
            ex = int(w32["GetWindowLongPtrW"](h, GWL_EXSTYLE))
            is_tool = bool(ex & WS_EX_TOOLWINDOW)
            is_zoomed = bool(w32["IsZoomed"](h))
            if (not is_tool) and (not is_zoomed) and (r_p - l_p) >= 320 and (b_p - t_p) >= 180:
                candidates.append((h, l_p, t_p, r_p, b_p, list(front_occluders)))
            if not is_tool:
                front_occluders.append((l_p, t_p, r_p, b_p))
            return True

        w32["EnumWindows"](w32["WNDENUMPROC"](cb), 0)
        screens = QGuiApplication.screens()
        prim = QGuiApplication.primaryScreen() or (screens[0] if screens else None)
        if not prim:
            return None
        allowed_screens = resolve_target_screens(self.settings.get("monitor_mode", "display:1"))

        def _point_in_any(px: int, py: int, rects: list[tuple[int, int, int, int]]) -> bool:
            for ol, ot, or_, ob in rects:
                if ol <= px <= or_ and ot <= py <= ob:
                    return True
            return False

        def _screen_for_phys(px: int, py: int):
            prim_dpr = prim.devicePixelRatio() or 1.0
            for s in screens:
                sdpr = s.devicePixelRatio() or 1.0
                g = s.geometry()
                sl = int(round(g.left() * sdpr))
                st = int(round(g.top() * sdpr))
                sr = sl + int(round(g.width() * sdpr))
                sb = st + int(round(g.height() * sdpr))
                if sl <= px < sr and st <= py < sb:
                    return s, sdpr, g.left(), g.top(), sl, st
            mid_l = QPoint(int(round(px / prim_dpr)), int(round(py / prim_dpr)))
            s = QGuiApplication.screenAt(mid_l) or prim
            sdpr = s.devicePixelRatio() or 1.0
            g = s.geometry()
            return s, sdpr, g.left(), g.top(), int(round(g.left() * sdpr)), int(round(g.top() * sdpr))

        for hwnd, l_p, t_p, r_p, b_p, occluders_before in candidates:
            scr, dpr, g_left, g_top, s_phys_l, s_phys_t = _screen_for_phys((l_p + r_p) // 2, (t_p + b_p) // 2)
            if allowed_screens and scr not in allowed_screens:
                continue
            avail = scr.availableGeometry()
            wl = g_left + int(round((l_p - s_phys_l) / dpr))
            wt = g_top + int(round((t_p - s_phys_t) / dpr))
            if not (avail.top() + 120 <= wt <= avail.top() + avail.height() - 100):
                continue

            pad_p = int(round(90 * dpr))
            lo_x_p = l_p + pad_p
            hi_x_p = r_p - pad_p
            if hi_x_p < lo_x_p:
                pad_p = int(round(40 * dpr))
                lo_x_p = l_p + pad_p
                hi_x_p = r_p - pad_p
            if hi_x_p < lo_x_p:
                continue

            chosen_lx = None
            headroom_p = int(round(48 * dpr))
            for frac in (0.5, 0.32, 0.68, 0.22, 0.78):
                cx_p = int(round(lo_x_p + (hi_x_p - lo_x_p) * frac))
                title_y_p = t_p + 8
                head_y_p = t_p - headroom_p
                if _point_in_any(cx_p, title_y_p, occluders_before) or _point_in_any(cx_p, head_y_p, occluders_before):
                    continue
                hit_h = _norm_hwnd(w32["WindowFromPoint"](_WIN32_POINT(cx_p, title_y_p)))
                if hit_h:
                    root_h = _norm_hwnd(w32["GetAncestor"](hit_h, 2) or hit_h)  # GA_ROOT=2
                    if root_h != hwnd:
                        continue
                chosen_lx = g_left + int(round((cx_p - s_phys_l) / dpr))
                break
            if chosen_lx is None:
                continue

            # Position mascot window so scaled `ledgeY` aligns DEAD-FLUSH on `wt`!
            bubble_side = "left" if (chosen_lx > avail.center().x()) else "right"
            char_off_x = (self._win_w - self._char_w // 2) if bubble_side == "left" else (self._char_w // 2)
            wx = chosen_lx - char_off_x
            wx = max(avail.left() - 20, min(wx, avail.left() + avail.width() - self._win_w + 20))
            wy = wt - win_h + self._ledge_margin
            return hwnd, QPoint(wx, wy), bubble_side, (wx - wl)
        return None

    def _sync_tracked_window_ledge(self) -> None:
        hwnd = _norm_hwnd(self._tracked_ledge_hwnd)
        w32 = _win32_apis()
        if not hwnd or not w32["IsWindow"](hwnd) or w32["IsIconic"](hwnd) or not w32["IsWindowVisible"](hwnd):
            self._tracked_ledge_hwnd = 0
            return
        rc = self._get_dwm_rect_phys(hwnd)
        if not rc:
            self._tracked_ledge_hwnd = 0
            return
        scr = QGuiApplication.screenAt(QPoint(self.x() + self._win_w // 2, self.y() + self._win_h // 2)) or QGuiApplication.primaryScreen()
        dpr = (scr.devicePixelRatio() if scr else 1.0) or 1.0
        g_left = scr.geometry().left() if scr else 0
        g_top = scr.geometry().top() if scr else 0
        s_phys_l = int(round(g_left * dpr))
        s_phys_t = int(round(g_top * dpr))
        wl = g_left + int(round((rc[0] - s_phys_l) / dpr))
        wt = g_top + int(round((rc[1] - s_phys_t) / dpr))
        nx = wl + self._tracked_ledge_rel_x
        ny = wt - self._win_h + self._ledge_margin
        if nx != self.x() or ny != self.y():
            self.move(nx, ny)

    def _estimate_peek_offset(self, motion: str) -> tuple[int, int]:
        if motion in ("taskbar_eye_peek", "window_top_peek"):
            return (0, 415)
        if motion == "taskbar_bust_lean":
            return (0, 305)
        if motion == "edge_peek_right":
            return (-260, 175)
        if motion == "edge_peek_left":
            return (260, 175)
        if motion == "edge_hang_top":
            return (0, -350)
        return (0, 0)

    def _on_peek_offset_read(self, val: Any) -> None:
        if isinstance(val, dict):
            dx = val.get("dx")
            dy = val.get("dy")
            if isinstance(dx, (int, float)) and isinstance(dy, (int, float)):
                self._peek_offset = (int(round(dx)), int(round(dy)))

    def _dock_bust_to_nearest_edge(self) -> None:
        center = QPoint(self.x() + self._win_w // 2, self.y() + self._win_h // 2)
        scr = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        if not scr:
            return
        avail = scr.availableGeometry()
        dists = {
            "bottom": abs((avail.top() + avail.height()) - (self.y() + self._win_h)),
            "top": abs(self.y() - avail.top()),
            "left": abs(self.x() - avail.left()),
            "right": abs((avail.left() + avail.width()) - (self.x() + self._win_w)),
        }
        edge = min(dists, key=lambda k: dists[k])
        nx, ny = self.x(), self.y()
        if edge == "bottom":
            nx = max(avail.left(), min(nx, avail.left() + avail.width() - self._win_w))
            ny = avail.top() + avail.height() - self._win_h
            side = "right" if (nx + self._win_w / 2) < avail.center().x() else "left"
        elif edge == "top":
            nx = max(avail.left(), min(nx, avail.left() + avail.width() - self._win_w))
            ny = avail.top()
            side = "right" if (nx + self._win_w / 2) < avail.center().x() else "left"
        elif edge == "left":
            nx = avail.left()
            ny = max(avail.top(), min(ny, avail.top() + avail.height() - self._win_h))
            side = "right"
        else:
            nx = avail.left() + avail.width() - self._win_w
            ny = max(avail.top(), min(ny, avail.top() + avail.height() - self._win_h))
            side = "left"
        self.move(nx, ny)
        self._current_anchor = edge
        try:
            self.view.page().runJavaScript(
                f"window.setBustEdgeAnchor && window.setBustEdgeAnchor({json.dumps(edge)}, {json.dumps(side)});"
            )
        except Exception:
            pass

    def _load_settings(self) -> dict[str, Any]:
        defaults: dict[str, Any] = {
            "model_mode": "random",  # "random" or one of the 3 Fubuki Live2D ids
            "motion_mode": "random",  # "random" or specific motion key
            "framing_mode": "bust",  # "bust" (recommended for Live2D) or "full"
            "mascot_scale": 100,  # 60..150%
            "accessories": [],  # list of equipped Fubuki accessory IDs (1 per slot)
            "click_through": False,  # True = always pass all clicks through
            "mouse_tracking": True,  # Global desktop gaze tracking
            "head_patting": True,  # Head-patting reaction + particles
            "bubble_reply": True,  # Interactive quick reply inside speech bubble
            "voice_enabled": True,  # Authentic Fubuki voice pack playback + WebAudio lip-sync
            "voice_volume": 75,  # 0..100 playback volume
            "auto_update_check": True,  # Check GitHub Releases automatically on startup
            "monitor_mode": "display:1",  # "display:1", "display:2", ..., or "all"
            "duration_ms": 12000,  # 0 = manual close
            "theme_mode": "system",  # "system" | "dark" | "light"
            "dnd_enabled": False,
            "dnd_until_epoch": 0.0,
            "dnd_fullscreen": True,
            "quiet_hours_enabled": False,
            "quiet_hours_start": "23:00",
            "quiet_hours_end": "08:00",
            "muted_apps": [],
            "muted_keywords": [],
            "priority_keywords": ["긴급", "장애", "배터리"],
            "alarms": [],
            "monitor_battery": True,
            "battery_threshold": 20,
            "monitor_resources": False,
            "ram_threshold": 92,
            "disk_threshold_gb": 5,
            "watched_processes": [],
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
                            if nk == "ai_agents":
                                merged["ai_agents"] = bool(v)
                                for pk in AI_PERSONA_KEYS:
                                    merged[pk] = bool(v)
                            elif nk in DEFAULT_SOURCES:
                                merged[nk] = bool(v)
                        if "ai_agents" not in saved_sources:
                            merged["ai_agents"] = any(bool(merged.get(pk, True)) for pk in AI_PERSONA_KEYS)
                    defaults["sources"] = merged
            except Exception:
                pass
        if defaults.get("model_mode") != "random" and defaults.get("model_mode") not in FUBUKI_MODEL_IDS:
            defaults["model_mode"] = "random"
        if defaults.get("motion_mode") == "taskbar_walk":
            defaults["motion_mode"] = "random"
        try:
            defaults["mascot_scale"] = max(60, min(150, int(defaults.get("mascot_scale", 100))))
        except Exception:
            defaults["mascot_scale"] = 100
        defaults["accessories"] = normalize_accessories(defaults.get("accessories"))
        try:
            defaults["voice_volume"] = max(0, min(100, int(defaults.get("voice_volume", 75))))
        except Exception:
            defaults["voice_volume"] = 75
        defaults["voice_enabled"] = bool(defaults.get("voice_enabled", True))
        raw_mon = str(defaults.get("monitor_mode") or "display:1").strip().lower()
        if raw_mon == "primary":
            defaults["monitor_mode"] = normalize_monitor_mode("primary")
        elif raw_mon != "all" and not raw_mon.startswith("display:"):
            defaults["monitor_mode"] = "display:1"
        else:
            defaults["monitor_mode"] = raw_mon
        if defaults.get("theme_mode") not in ("system", "dark", "light"):
            defaults["theme_mode"] = "system"
        try:
            defaults["dnd_until_epoch"] = max(0.0, float(defaults.get("dnd_until_epoch") or 0.0))
        except Exception:
            defaults["dnd_until_epoch"] = 0.0
        for lk in ("muted_apps", "muted_keywords", "priority_keywords", "watched_processes"):
            raw_list = defaults.get(lk)
            if isinstance(raw_list, list):
                defaults[lk] = [str(x).strip() for x in raw_list if str(x).strip()]
            else:
                defaults[lk] = []
        if not isinstance(defaults.get("alarms"), list):
            defaults["alarms"] = []
        else:
            defaults["alarms"] = [dict(a) for a in defaults["alarms"] if isinstance(a, dict)]
        return defaults

    def is_source_enabled(self, source: str) -> bool:
        key = SOURCE_ALIASES.get(str(source or ""), str(source or ""))
        sources = self.settings.get("sources")
        if not isinstance(sources, dict):
            return True
        if key == "ai_agents":
            return bool(sources.get("ai_agents", True)) and any(bool(sources.get(pk, True)) for pk in AI_PERSONA_KEYS)
        if key in AI_PERSONA_KEYS:
            return bool(sources.get("ai_agents", True)) and bool(sources.get(key, True))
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
        self._load_retries = 0
        if not self.page_ready:
            self.page_ready = True
            if self.pending_payload:
                payload = self.pending_payload
                self.pending_payload = None
                self.handle_notification(payload)

    def _on_page_loaded(self, ok: bool) -> None:
        if self.page_ready:
            return
        if not ok:
            if self._load_retries < 8:
                self._load_retries += 1
                QTimer.singleShot(
                    400,
                    lambda: (
                        self.view.load(QUrl(f"http://{HOST}:{PORT}/index.html"))
                        if not self.page_ready
                        else None
                    ),
                )
            return
        self.page_obj.runJavaScript("Boolean(window.__MASCOT_READY__)", self._on_ready_probe)

    def _on_render_process_terminated(self, _status: Any = None, _exit_code: int = 0) -> None:
        self.page_ready = False
        self._load_retries = 0
        QTimer.singleShot(
            500,
            lambda: self.view.load(QUrl(f"http://{HOST}:{PORT}/index.html")),
        )

    def _on_ready_probe(self, ready: Any) -> None:
        if ready:
            self._on_module_ready()

    def _pick_model(
        self,
        requested_id: str | None,
        persona: str | None = None,
        framing_mode: str | None = None,
        requested_motion: str | None = None,
        mood: str | None = None,
        is_question: bool = False,
    ) -> dict[str, Any]:
        if not self.models:
            self.models = load_models()
        if requested_id and requested_id != "random":
            for m in self.models:
                if m["id"] == requested_id:
                    return m

        mode = self.settings.get("model_mode", "random")
        eff_framing = str(framing_mode or self.settings.get("framing_mode", "bust")).lower()

        if mode and mode != "random":
            pinned = next((m for m in self.models if m["id"] == mode), None)
            if pinned is not None:
                return pinned

        candidates = [m for m in self.models if m["id"] != self.last_model_id] or list(self.models)
        if eff_framing == "full":
            full_cands = [m for m in candidates if m.get("supportsFullBody", True)]
            if full_cands:
                candidates = full_cands

        # Favor glasses Fubuki slightly on explain/question notifications when randomizing
        if is_question or mood == "explain":
            weights = [2.2 if m.get("variant") == "glasses" or "glasses" in m["id"] else 1.0 for m in candidates]
            return random.choices(candidates, weights=weights, k=1)[0]
        return random.choice(candidates)

    def _pick_motion(self, requested_motion: str | None, model: dict[str, Any]) -> str:
        m = requested_motion or self.settings.get("motion_mode", "random")
        if m == "taskbar_walk":
            return "taskbar_bust_lean"
        if m and m != "random" and m in MOTION_LABELS:
            return m
        if str(self.settings.get("framing_mode", "bust")).lower() == "bust":
            weighted_pool = [
                ("taskbar_bust_lean", 48),
                ("taskbar_eye_peek", 16),
                ("window_top_peek", 12),
                ("edge_peek_right", 10),
                ("edge_peek_left", 10),
                ("edge_hang_top", 4),
            ]
        else:
            weighted_pool = [
                ("taskbar_bust_lean", 46),
                ("taskbar_eye_peek", 16),
                ("window_top_peek", 14),
                ("edge_peek_right", 10),
                ("edge_peek_left", 10),
                ("edge_hang_top", 4),
            ]
        keys = [k for k, _ in weighted_pool]
        weights = [w for _, w in weighted_pool]
        return random.choices(keys, weights=weights, k=1)[0]

    def _has_neighbor_screen(self, pt: QPoint, cur_screen: Any) -> bool:
        for s in QGuiApplication.screens():
            if s != cur_screen and s.geometry().contains(pt):
                return True
        return False

    def _compute_placement(self, motion: str, win_h: int = WINDOW_H_BUST) -> tuple[QPoint, str, str]:
        targets = resolve_target_screens(self.settings.get("monitor_mode", "display:1"))
        if not targets:
            return QPoint(200, 200), "right", "bottom"
        screen = random.choice(targets) if len(targets) > 1 else targets[0]

        win_w = self._win_w
        ledge_margin = self._ledge_margin
        full_geo = screen.geometry()
        avail = screen.availableGeometry()
        left_x = avail.left()
        right_x = avail.left() + avail.width() - win_w
        top_y = avail.top()
        bottom_y = avail.top() + avail.height() - win_h
        min_x = left_x + 12
        max_x = max(min_x, right_x - 12)
        min_y = top_y + 12
        max_y = max(min_y, bottom_y - 12)

        if motion in ("taskbar_eye_peek", "taskbar_bust_lean"):
            x = random.randint(min_x, max_x)
            y = bottom_y + ledge_margin
            bubble_side = "right" if (x + win_w / 2) < avail.center().x() else "left"
            anchor = "bottom"
        elif motion == "edge_peek_left":
            y = random.randint(min_y, max_y)
            x = full_geo.left() - ledge_margin
            bubble_side = "right"
            anchor = "left"
        elif motion == "edge_peek_right":
            y = random.randint(min_y, max_y)
            x = full_geo.left() + full_geo.width() - win_w + ledge_margin
            bubble_side = "left"
            anchor = "right"
        elif motion == "edge_hang_top":
            x = random.randint(min_x, max_x)
            y = top_y - ledge_margin
            bubble_side = "right" if (x + win_w / 2) < avail.center().x() else "left"
            anchor = "top"
        else:
            x = random.randint(min_x, max_x)
            y = bottom_y
            bubble_side = "right" if (x + win_w / 2) < avail.center().x() else "left"
            anchor = "bottom"

        return QPoint(x, y), bubble_side, anchor

    def push_live_accessories(self, extend_ms: int = 5200, summary: str = "") -> bool:
        """Hot-swap accessories on the currently visible Live2D mascot without re-sliding."""
        if not self.isVisible() or self._is_exiting or not self.page_ready:
            return False
        specs = resolve_accessory_specs(self.settings.get("accessories", []))
        try:
            self.view.page().runJavaScript(
                f"window.setAccessories && window.setAccessories({json.dumps(specs, ensure_ascii=False)}, {int(extend_ms)}, {json.dumps(str(summary or ''), ensure_ascii=False)});"
            )
            if extend_ms > 0 and self._failsafe_timer.isActive():
                self._failsafe_timer.start(int(extend_ms) + 3500)
            return True
        except Exception:
            return False

    def handle_notification(self, raw: dict[str, Any]) -> None:
        if (
            raw.get("live_if_visible")
            and not raw.get("question")
            and (self.broker is None or self.broker.active_question() is None)
            and self.push_live_accessories(int(raw.get("duration_ms") or 5200), summary=str(raw.get("summary") or ""))
        ):
            return
        raw_src = str(raw.get("source") or "").strip().lower()
        src = SOURCE_ALIASES.get(raw_src, raw_src) or "manual"
        raw_persona = str(raw.get("persona") or "").strip().lower()
        persona = SOURCE_ALIASES.get(raw_persona, raw_persona) if raw_persona else (src if src in AI_PERSONA_KEYS else None)
        via = str(raw.get("via") or "").strip().lower()
        force = bool(raw.get("force", False))
        skip_history = bool(raw.get("skip_history", False)) or bool(raw.get("is_demo", False))

        if src in DEFAULT_SOURCES or src == "ai_agents":
            if not force and not self.is_source_enabled(src):
                return
            if src in AI_PERSONA_KEYS or src == "ai_agents":
                dedup_key = persona or src
                if via == "hook":
                    self.last_direct_agent_ts[dedup_key] = time.monotonic()
                elif via == "codex_notify":
                    last_ts = self.last_direct_agent_ts.get("codex", 0.0)
                    if not force and last_ts and (time.monotonic() - last_ts) < 4.0:
                        return
                    self.last_direct_agent_ts["codex"] = time.monotonic()
                elif via == "toast":
                    last_ts = self.last_direct_agent_ts.get(dedup_key, 0.0)
                    if last_ts and (time.monotonic() - last_ts) < 6.0:
                        return

        allowed, gate_reason = evaluate_notification_gate(raw, self.settings)
        if gate_reason in ("muted_app", "muted_keyword"):
            return

        if not skip_history and self.history is not None:
            hist_item = dict(raw)
            hist_item["source"] = "ai_agents" if src in AI_PERSONA_KEYS else src
            self.history.record(
                hist_item,
                suppressed=not allowed,
                reason="" if allowed else gate_reason,
            )
            try:
                self.signals.history_updated.emit()
            except Exception:
                pass

        if not allowed:
            return

        if not self.page_ready:
            pending_copy = dict(raw)
            pending_copy["skip_history"] = True
            self.pending_payload = pending_copy
            return

        question_spec = raw.get("question") if isinstance(raw.get("question"), dict) else None
        has_question = question_spec is not None
        if question_spec is not None:
            self._active_question_id = str(question_spec.get("question_id") or "") or None
        else:
            if self._active_question_id and self.broker is not None:
                self.broker.resolve(
                    self._active_question_id,
                    {"action": "skip", "reason": "superseded"},
                    advance=False,
                    dismissing=True,
                )
            self._active_question_id = None
            self._set_input_focus(False)

        self.last_notification = dict(raw)
        self._notif_seq += 1
        cur_seq = self._notif_seq
        req_framing = str(raw.get("framing_mode") or self.settings.get("framing_mode", "bust")).lower()
        req_motion = raw.get("motion")
        mood = raw.get("mood") or ("explain" if has_question else "happy")
        if mood not in ("happy", "explain", "panic"):
            mood = "happy"

        model = self._pick_model(
            raw.get("model_id"),
            persona=persona,
            framing_mode=req_framing,
            requested_motion=req_motion,
            mood=mood,
            is_question=has_question,
        )
        self.last_model_id = model["id"]

        motion = self._pick_motion(req_motion, model)
        use_full = (req_framing == "full" and bool(model.get("supportsFullBody", True)))
        try:
            mascot_scale = max(60, min(150, int(raw.get("mascot_scale", self.settings.get("mascot_scale", 100)))))
        except Exception:
            mascot_scale = 100
        _sf, char_w, win_w, win_h, ledge_margin = compute_scaled_geometry(mascot_scale, use_full=use_full, has_question=has_question)
        self._char_w = char_w
        self._win_w = win_w
        self._win_h = win_h
        self._ledge_margin = ledge_margin
        self._current_is_full = use_full

        # Try real Win32 floating window top-border peek when requested!
        self._tracked_ledge_hwnd = 0
        self._tracked_ledge_rel_x = 0
        if motion == "window_top_peek":
            found = self._find_open_window_ledge(win_h)
            if found is not None:
                self._tracked_ledge_hwnd, pos, bubble_side, self._tracked_ledge_rel_x = found
                anchor = "bottom"
            else:
                motion = "taskbar_eye_peek"
                pos, bubble_side, anchor = self._compute_placement(motion, win_h)
        else:
            pos, bubble_side, anchor = self._compute_placement(motion, win_h)

        self._current_anchor = anchor
        self._current_motion = motion
        self._is_peeking = motion in (
            "taskbar_eye_peek", "taskbar_bust_lean", "window_top_peek",
            "edge_peek_right", "edge_peek_left", "edge_hang_top",
        )
        self._peek_offset = self._estimate_peek_offset(motion) if (self._is_peeking and use_full) else (0, 0)

        greet_map = model.get("greetings", {})
        greet_key = "question" if (has_question and greet_map.get("question")) else mood
        greetings = greet_map.get(greet_key) or greet_map.get(mood) or greet_map.get("happy") or [
            "콘콘키츠네~! 새 알림이 왔어요! 🌽"
        ]
        greeting = str(raw.get("title") or random.choice(greetings)).strip()
        raw_summary = str(raw.get("summary") or "").strip()
        summary = raw_summary if raw_summary else greeting
        duration_ms = 0 if has_question else raw.get("duration_ms")
        if duration_ms is None:
            duration_ms = self.settings.get("duration_ms", 12000)

        source_label = str(
            raw.get("source_label")
            or raw.get("app_name")
            or SOURCE_DISPLAY_LABELS.get(src, "")
        ).strip()
        voice_category = classify_voice_category(raw, src, mood, has_question)
        raw_accs = raw["accessories"] if "accessories" in raw else self.settings.get("accessories", [])
        acc_specs = resolve_accessory_specs(raw_accs)
        js_payload: dict[str, Any] = {
            "model": model,
            "mood": mood,
            "voice_category": voice_category,
            "mascot_scale": mascot_scale,
            "accessories": acc_specs,
            "motion": motion,
            "motion_label": MOTION_LABELS.get(motion, motion),
            "framing_mode": "full" if use_full else "bust",
            "bubble_side": bubble_side,
            "anchor": anchor,
            "greeting": greeting,
            "summary": summary,
            "source": src,
            "source_label": source_label,
            "timestamp": time.strftime("%H:%M"),
            "duration_ms": duration_ms,
            "voice_enabled": bool(self.settings.get("voice_enabled", True)),
            "voice_volume": max(0, min(100, int(self.settings.get("voice_volume", 75)))),
            "play_voice": True if raw.get("play_voice") is None else bool(raw.get("play_voice")),
        }
        if raw.get("voice_id"):
            js_payload["voice_id"] = str(raw["voice_id"])
        if raw.get("pose"):
            js_payload["pose"] = str(raw["pose"])
        if question_spec is not None:
            js_payload["question"] = question_spec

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
        self._press_global = None
        self._dragging_window = False
        self._drag_last_global = None
        self._drag_origin_char = False
        self._set_click_through(True, force=True)

        # Enforce exact scaled screen-edge geometry before and after show() (Qt6/DWM quirk fix)
        self.setFixedSize(win_w, win_h)
        self.setGeometry(pos.x(), pos.y(), win_w, win_h)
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
        if self._is_peeking and use_full:
            QTimer.singleShot(
                900,
                lambda seq=cur_seq: (
                    self.view.page().runJavaScript("window.__PEEK_OFFSET__", self._on_peek_offset_read)
                    if seq == self._notif_seq and self._is_peeking
                    else None
                ),
            )

    def _on_question_received(self, payload: dict[str, Any]) -> None:
        self.handle_notification(payload)

    def _on_question_answered(self, info: dict[str, Any]) -> None:
        self._set_input_focus(False)
        if (
            not info.get("blocking")
            and not info.get("is_demo")
            and info.get("action") in ("answer", "approve", "deny")
            and info.get("summary_answer")
        ):
            try:
                cb = QGuiApplication.clipboard()
                if cb is not None:
                    cb.setText(str(info["summary_answer"]))
            except Exception:
                pass
            origin_hwnd = int(info.get("origin_hwnd") or 0)
            if sys.platform == "win32" and origin_hwnd:
                try:
                    _win32_apis()["SetForegroundWindow"](_norm_hwnd(origin_hwnd))
                except Exception:
                    pass

        next_payload = info.get("next_payload")
        if isinstance(next_payload, dict):
            self.handle_notification(next_payload)
            return

        if self._active_question_id == info.get("question_id"):
            self._active_question_id = None
        if not info.get("dismissing"):
            self._failsafe_timer.start(4500)

    def _on_question_expired(self, question_id: str) -> None:
        if self._active_question_id != question_id:
            return
        self._active_question_id = None
        self._set_input_focus(False)
        try:
            self.view.page().runJavaScript("window.dismissExpiredQuestion && window.dismissExpiredQuestion();")
        except Exception:
            pass
        self._failsafe_timer.start(1200)

    def trigger_demo_question(self) -> None:
        demo_payload = {
            "source": "manual",
            "source_label": "빠른 응답 테스트",
            "via": "demo",
            "mood": "explain",
            "force": True,
            "is_demo": True,
            "skip_history": True,
            "summary": "집중 세션을 시작하기 전에 알림 모드를 어떻게 설정할까요?",
            "question": {
                "kind": "choice",
                "agent": "알림 허브",
                "badge": "빠른 응답 테스트",
                "is_demo": True,
                "questions": [
                    {
                        "question": "집중 세션을 시작하기 전에 알림 모드를 어떻게 설정할까요?",
                        "header": "알림 모드",
                        "options": [
                            {"label": "중요 알림만 허용", "description": "긴급 키워드·타이머만 표시"},
                            {"label": "모든 알림 유지", "description": "현재 카테고리 설정 유지"},
                            {"label": "30분 방해 금지", "description": "30분 동안 팝업 숨김"},
                        ],
                        "multi_select": False,
                        "allow_text": True,
                        "placeholder": "직접 메모 입력…",
                    }
                ],
            },
        }
        if self.broker is not None:
            self.broker.submit(demo_payload, wait=False, timeout_s=0.0)
        else:
            self.handle_notification(demo_payload)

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
        old_qid = self._active_question_id
        self._active_question_id = None
        self._set_input_focus(False)
        next_payload: dict[str, Any] | None = None
        if old_qid and self.broker is not None:
            info = self.broker.resolve(old_qid, {"action": "skip", "reason": "dismissed"}, advance=True, dismissing=True)
            if info and isinstance(info.get("next_payload"), dict):
                next_payload = info["next_payload"]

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
        self._press_global = None
        self._dragging_window = False
        self._drag_last_global = None
        self._drag_origin_char = False
        self._is_peeking = False
        self._tracked_ledge_hwnd = 0
        self._set_click_through(True)
        self.hide()
        if next_payload is not None:
            QTimer.singleShot(50, lambda p=next_payload: self.handle_notification(p))


def make_tray_icon() -> QIcon:
    for icon_src in (
        MODELS_DIR / "fubuki-live2d" / "icon.png",
        MODELS_DIR / "fubuki-live2d" / "thumb.png",
        ROOT_DIR / "installer" / "app_icon.ico",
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
        self._quitting: bool = False

        self.signals = BridgeSignals()
        LocalMascotHTTPHandler.signals = self.signals

        self.history = NotificationHistoryStore(HISTORY_PATH)
        LocalMascotHTTPHandler.history = self.history
        LocalMascotHTTPHandler.get_settings = lambda: {"sources": dict(DEFAULT_SOURCES)}
        LocalMascotHTTPHandler.get_models = load_models
        LocalMascotHTTPHandler.broker = None
        LocalMascotHTTPHandler.scheduler = None

        # Bind local HTTP server BEFORE instantiating MascotOverlayWindow so QtWebEngine
        # never races against port 47821 on cold start!
        self.server = ReusableThreadingHTTPServer((HOST, PORT), LocalMascotHTTPHandler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

        try:
            self.window = MascotOverlayWindow(self.signals)
            self.window.history = self.history
            self.broker = QuestionBroker(
                on_present=lambda payload: self.signals.question_received.emit(payload),
                on_expired=lambda qid: self.signals.question_expired.emit(qid),
                can_accept=self._can_accept_question,
            )
            self.window.broker = self.broker
            LocalMascotHTTPHandler.broker = self.broker
            LocalMascotHTTPHandler.get_settings = lambda: dict(self.window.settings)
            LocalMascotHTTPHandler.get_models = lambda: list(self.window.models)
            self.scheduler = HubScheduler(
                on_notify=lambda payload: self.signals.notify_received.emit(payload),
                get_settings=lambda: dict(self.window.settings),
                on_patch_settings=lambda patch: self.signals.settings_changed.emit(patch),
            )
            LocalMascotHTTPHandler.scheduler = self.scheduler
            self.signals.settings_changed.connect(self._apply_settings_patch)
            self.signals.history_updated.connect(self._on_history_updated)
            self.scheduler.start()

            # Pre-warm static model assets into RAM in background
            threading.Thread(target=_warm_asset_cache, daemon=True).start()

            def _on_watcher_notify(payload: dict[str, Any]) -> None:
                if isinstance(payload.get("question"), dict):
                    self.broker.submit(payload, wait=False, timeout_s=0.0)
                else:
                    self.signals.notify_received.emit(payload)

            self.watcher = WindowsNotificationWatcher(
                on_notify=_on_watcher_notify,
                is_source_enabled=self.window.is_source_enabled,
            )
            self.watcher.start()
        except Exception:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
            raise

        self.tray = QSystemTrayIcon(make_tray_icon(), self.app)
        self.tray.setToolTip(f"알림 허브 v{APP_VERSION}")
        self._available_update: updater.ReleaseInfo | None = None
        self._update_busy: bool = False
        self.panel = self._create_panel()
        self.signals.open_panel_requested.connect(self.open_panel)
        self.signals.quit_requested.connect(self._quit)
        self.signals.update_checked.connect(self._on_update_checked)
        self.signals.update_install_done.connect(self._on_update_install_done)
        self._build_menu()
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        if "--panel" in sys.argv:
            QTimer.singleShot(300, self.open_panel)

        if bool(self.window.settings.get("auto_update_check", True)):
            QTimer.singleShot(6000, lambda: self.check_for_updates(manual=False))

        # Optional startup greeting if --greet flag passed
        if "--greet" in sys.argv:
            QTimer.singleShot(
                900,
                lambda: self.window.handle_notification(
                    {
                        "mood": "happy",
                        "voice_category": "greeting",
                        "summary": "콘콘키츠네~! 시라카미 후부키가 시스템 트레이에서 대기 중이에요! 🌽✨\n알림이 오면 바로 뿅 등장해 알려드릴게요!",
                    }
                ),
            )

    def check_for_updates(self, manual: bool = True) -> None:
        if self._update_busy:
            return
        if manual and self._available_update is not None:
            self._prompt_install_update(self._available_update)
            return
        self._update_busy = True

        def _worker() -> None:
            try:
                info = updater.check_for_update(APP_VERSION)
                self.signals.update_checked.emit(info, manual, "")
            except Exception as exc:
                self.signals.update_checked.emit(None, manual, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_checked(self, info: Any, manual: bool, err: str) -> None:
        self._update_busy = False
        if err:
            if manual:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(self.panel if self.panel.isVisible() else None, "업데이트 확인", f"업데이트 확인 실패:\n{err}")
            if hasattr(self, "panel"):
                self.panel.set_update_available(self._available_update.version if self._available_update else None)
            return

        if info is not None:
            self._available_update = info
            if hasattr(self, "panel"):
                self.panel.set_update_available(info.version)
            self._build_menu()
            if manual:
                self._prompt_install_update(info)
            else:
                self.window.handle_notification(
                    {
                        "source": "system",
                        "source_label": "업데이트",
                        "mood": "happy",
                        "force": True,
                        "skip_history": True,
                        "summary": f"새 버전 v{info.version}가 준비되었어요. 설정의 [v{info.version} 업데이트] 버튼에서 적용할 수 있어요.",
                    }
                )
        else:
            self._available_update = None
            if hasattr(self, "panel"):
                self.panel.set_update_available(None)
            self._build_menu()
            if manual:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.information(
                    self.panel if self.panel.isVisible() else None,
                    "업데이트 확인",
                    f"이미 최신 버전(v{APP_VERSION})을 사용 중입니다.",
                )

    def _prompt_install_update(self, info: updater.ReleaseInfo) -> None:
        from PySide6.QtWidgets import QMessageBox
        notes_preview = (info.notes[:280] + "…") if len(info.notes) > 280 else info.notes
        can_silent = bool(IS_FROZEN and info.installer_url and sys.platform == "win32")
        can_git = bool((not IS_FROZEN) and (ROOT_DIR / ".git").exists())
        mode_hint = (
            "확인 시 최신 설치파일을 다운로드해 자동으로 덮어쓰기 업데이트 후 재실행합니다."
            if can_silent
            else ("확인 시 git pull --ff-only로 최신 코드를 내려받습니다." if can_git else "확인 시 GitHub Releases 다운로드 페이지를 엽니다.")
        )
        msg = f"새 버전 v{info.version} (현재 v{APP_VERSION})가 준비되었습니다.\n\n{mode_hint}"
        if notes_preview:
            msg += f"\n\n변경사항:\n{notes_preview}"
        ans = QMessageBox.question(
            self.panel if self.panel.isVisible() else None,
            f"안티그래비티-쨩 v{info.version} 업데이트",
            msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._start_update_install(info, can_silent=can_silent, can_git=can_git)

    def _start_update_install(self, info: updater.ReleaseInfo, *, can_silent: bool, can_git: bool) -> None:
        if not can_silent and not can_git:
            webbrowser.open(info.html_url)
            return
        self._update_busy = True
        if hasattr(self, "panel"):
            self.panel.btn_update.setEnabled(False)
            self.panel.btn_update.setText("업데이트 중...")

        def _worker() -> None:
            try:
                if can_silent:
                    installer_path = updater.download_and_verify_installer(info)
                    self.signals.update_install_done.emit(True, f"__INSTALLER__:{installer_path}")
                else:
                    ok, detail = updater.run_git_pull_update(ROOT_DIR)
                    self.signals.update_install_done.emit(ok, detail)
            except Exception as exc:
                self.signals.update_install_done.emit(False, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_install_done(self, ok: bool, detail: str) -> None:
        self._update_busy = False
        if hasattr(self, "panel"):
            self.panel.btn_update.setEnabled(True)
            self.panel.set_update_available(self._available_update.version if self._available_update else None)
        if ok and detail.startswith("__INSTALLER__:"):
            installer_path = Path(detail[len("__INSTALLER__:"):])
            self._shutdown_resources()
            try:
                updater.launch_windows_installer(installer_path)
            except Exception as exc:
                from PySide6.QtWidgets import QMessageBox
                QMessageBox.warning(
                    self.panel if self.panel.isVisible() else None,
                    "업데이트 실패",
                    f"설치파일을 실행하지 못했습니다:\n{exc}",
                )
                self.app.quit()
                return
            self.app.quit()
            return
        if ok and detail == "__QUIT_FOR_INSTALLER__":
            self._quit()
            return
        from PySide6.QtWidgets import QMessageBox
        if ok:
            QMessageBox.information(
                self.panel if self.panel.isVisible() else None,
                "업데이트 완료",
                f"최신 코드로 업데이트되었습니다!\n앱을 재실행하면 새 버전이 적용됩니다.\n\n{detail}",
            )
        else:
            QMessageBox.warning(
                self.panel if self.panel.isVisible() else None,
                "업데이트 실패",
                f"자동 업데이트 중 오류가 발생했습니다:\n{detail}",
            )

    def _can_accept_question(self, persona: str | None, force: bool, via: str) -> bool:
        if force:
            return True
        if bool(self.window.settings.get("click_through", False)):
            return False
        if not bool(self.window.settings.get("bubble_reply", True)):
            return False
        if persona and not self.window.is_source_enabled(persona):
            return False
        if via == "codex_notify":
            last_ts = self.window.last_direct_agent_ts.get("codex", 0.0)
            if last_ts and (time.monotonic() - last_ts) < 4.0:
                return False
        elif via == "toast" and persona in AI_PERSONA_KEYS:
            last_ts = self.window.last_direct_agent_ts.get(persona, 0.0)
            if last_ts and (time.monotonic() - last_ts) < 6.0:
                return False
        return True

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

    def _handle_panel_trigger(self, payload: dict[str, Any]) -> None:
        if isinstance(payload.get("question"), dict):
            self.broker.submit(payload, wait=False, timeout_s=0.0)
        else:
            self.window.handle_notification(payload)

    def _preview_voice(self) -> None:
        if not self.window.page_ready:
            return
        mid = self.window.settings.get("model_mode", "random")
        if mid == "random":
            mid = self.window.last_model_id or "fubuki-live2d"
        model = next((m for m in self.window.models if m["id"] == mid), None) or (self.window.models[0] if self.window.models else {"id": "fubuki-live2d", "voiceProfile": "shirakami"})
        if not self.window.isVisible():
            self.window.handle_notification(
                {
                    "model_id": model["id"],
                    "mood": "happy",
                    "voice_category": "greeting",
                    "summary": "콘콘키츠네~! 후부키 보이스 테스트예요! 🌽🔊",
                    "force": True,
                    "play_voice": True,
                }
            )
            return
        try:
            self.window.view.page().runJavaScript(
                f"window.playFubukiVoiceSample && window.playFubukiVoiceSample({json.dumps(model, ensure_ascii=False)}, 'greeting');"
            )
        except Exception:
            pass

    def _create_panel(self):
        from control_panel import ControlPanelWindow
        autostart_cmd = f'"{sys.executable}"' if IS_FROZEN else f'"{sys.executable}" "{Path(__file__).resolve()}"'
        return ControlPanelWindow(
            get_models=lambda: list(self.window.models),
            get_settings=lambda: dict(self.window.settings),
            on_patch_settings=self._apply_settings_patch,
            on_trigger=self._handle_panel_trigger,
            on_reload_models=self._reload_models,
            root_dir=ROOT_DIR,
            models_dir=MODELS_DIR,
            motions=MOTIONS,
            source_items=SOURCE_MENU_ITEMS,
            autostart_cmd=autostart_cmd,
            app_icon=make_tray_icon(),
            on_install_hooks=self._install_hooks_from_panel,
            app_version=APP_VERSION,
            on_check_update=self.check_for_updates,
            on_preview_voice=self._preview_voice,
            get_monitors=list_display_monitors,
            get_accessory_catalog=load_accessory_catalog,
            history_store=self.history,
            scheduler=self.scheduler,
        )

    def open_panel(self, page: int | str | None = None) -> None:
        if page is not None and hasattr(self.panel, "open_page"):
            self.panel.open_page(page)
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

    def _quick_set_dnd(self, minutes: int | None) -> None:
        if minutes is None:
            self._apply_settings_patch({"dnd_enabled": False, "dnd_until_epoch": 0.0})
            msg = "방해 금지 모드를 해제했어요."
        elif minutes <= 0:
            self._apply_settings_patch({"dnd_enabled": True, "dnd_until_epoch": 0.0})
            msg = "방해 금지 모드를 켰어요. 해제할 때까지 팝업을 숨기고 기록만 남깁니다."
        else:
            until_ep = time.time() + (minutes * 60)
            self._apply_settings_patch({"dnd_enabled": True, "dnd_until_epoch": until_ep})
            msg = f"{minutes}분 동안 방해 금지 모드를 켰어요."
        self.window.handle_notification(
            {
                "source": "system",
                "source_label": "방해 금지",
                "mood": "explain" if minutes is not None else "happy",
                "summary": msg,
                "duration_ms": 3500,
                "force": True,
                "skip_history": True,
            }
        )

    def _quick_start_timer(self, seconds: int, label: str) -> None:
        self.scheduler.start_timer(seconds, label)
        self.window.handle_notification(
            {
                "source": "timers",
                "source_label": "타이머",
                "mood": "happy",
                "summary": f"{label}을(를) 시작했어요.",
                "duration_ms": 3500,
                "force": True,
                "skip_history": True,
            }
        )

    def _quick_start_pomodoro(self) -> None:
        self.scheduler.start_pomodoro(25, 5, auto_dnd=True)
        self._build_menu()
        self.window.handle_notification(
            {
                "source": "timers",
                "source_label": "집중 세션",
                "mood": "explain",
                "summary": "25분 집중 세션(뽀모도로)을 시작했어요. 집중 중에는 방해 금지가 자동으로 켜집니다.",
                "duration_ms": 4000,
                "force": True,
                "skip_history": True,
            }
        )

    def _quick_cancel_timers(self) -> None:
        self.scheduler.cancel_timer()
        self.scheduler.stop_pomodoro()
        self._build_menu()
        self.window.handle_notification(
            {
                "source": "timers",
                "source_label": "타이머",
                "mood": "explain",
                "summary": "실행 중인 타이머와 집중 세션을 취소했어요.",
                "duration_ms": 3000,
                "force": True,
                "skip_history": True,
            }
        )

    def _trigger_demo(self, model_id: str | None = None) -> None:
        samples = [
            "새 알림이 정상적으로 표시되고 있어요.",
            "타이머, 메신저, 시스템 상태 알림을 한곳에서 확인할 수 있어요.",
            "알림 기록 탭에서 놓친 알림을 언제든 다시 볼 수 있어요.",
        ]
        self.window.handle_notification(
            {
                "source": "manual",
                "source_label": "테스트 알림",
                "app_name": "알림 허브",
                "model_id": model_id,
                "mood": random.choice(["happy", "explain"]),
                "summary": random.choice(samples),
                "force": True,
            }
        )

    def _build_menu(self) -> None:
        menu = QMenu()

        act_panel = QAction("알림 허브 열기", menu)
        act_panel.triggered.connect(lambda: self.open_panel(0))
        menu.addAction(act_panel)

        today_cnt = self.history.today_count() if hasattr(self, "history") and self.history is not None else 0
        hist_lbl = f"알림 기록 보기 ({today_cnt}건)" if today_cnt else "알림 기록 보기"
        act_hist = QAction(hist_lbl, menu)
        act_hist.triggered.connect(lambda: self.open_panel(1))
        menu.addAction(act_hist)
        menu.addSeparator()

        # Do Not Disturb Submenu
        dnd_on = bool(self.window.settings.get("dnd_enabled", False))
        dnd_until = float(self.window.settings.get("dnd_until_epoch") or 0.0)
        dnd_title = "방해 금지 모드 (켜짐)" if (dnd_on and (dnd_until <= 0.0 or dnd_until > time.time())) else "방해 금지 모드"
        dnd_menu = QMenu(dnd_title, menu)
        for mins, lbl in ((None, "끄기"), (30, "30분 동안 켜기"), (60, "1시간 동안 켜기"), (0, "계속 켜기")):
            act = QAction(lbl, dnd_menu)
            act.triggered.connect(functools.partial(self._quick_set_dnd, mins))
            dnd_menu.addAction(act)
        menu.addMenu(dnd_menu)

        # Quick Timer / Focus Session Submenu
        timer_menu = QMenu("빠른 타이머 · 집중", menu)
        for secs, lbl in ((300, "5분 타이머"), (600, "10분 타이머"), (1800, "30분 타이머")):
            act = QAction(lbl, timer_menu)
            act.triggered.connect(functools.partial(self._quick_start_timer, secs, lbl))
            timer_menu.addAction(act)
        timer_menu.addSeparator()
        act_pomo = QAction("25분 집중 세션 (뽀모도로)", timer_menu)
        act_pomo.triggered.connect(self._quick_start_pomodoro)
        timer_menu.addAction(act_pomo)
        act_cancel_t = QAction("실행 중인 타이머 취소", timer_menu)
        act_cancel_t.triggered.connect(self._quick_cancel_timers)
        timer_menu.addAction(act_cancel_t)
        menu.addMenu(timer_menu)

        menu.addSeparator()

        act_test = QAction("테스트 알림 보내기", menu)
        act_test.triggered.connect(lambda: self._trigger_demo())
        menu.addAction(act_test)

        act_qtest = QAction("빠른 응답 말풍선 테스트", menu)
        act_qtest.triggered.connect(self.window.trigger_demo_question)
        menu.addAction(act_qtest)

        menu.addSeparator()

        # Notification Source Categories Submenu
        src_menu = QMenu("알림 카테고리", menu)
        cur_sources = self.window.settings.get("sources", DEFAULT_SOURCES)
        for key, label, _short in SOURCE_MENU_ITEMS:
            act = QAction(label, src_menu, checkable=True)
            act.setChecked(bool(cur_sources.get(key, True)))
            act.triggered.connect(functools.partial(self._toggle_source, key))
            src_menu.addAction(act)
        menu.addMenu(src_menu)

        # Model / Style Submenu
        style_menu = QMenu("마스코트 모델", menu)
        style_group = QActionGroup(style_menu)
        style_group.setExclusive(True)

        cur_model = self.window.settings.get("model_mode", "random")
        act_rand_m = QAction("매번 자동 순환 (기본)", style_menu, checkable=True)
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

        # Fubuki Accessory Wardrobe Submenu
        acc_cat = load_accessory_catalog()
        acc_items = list(acc_cat.get("accessories") or [])
        acc_presets = list(acc_cat.get("presets") or [])
        if acc_items:
            acc_menu = QMenu("후부키 악세사리", menu)
            cur_accs = set(normalize_accessories(self.window.settings.get("accessories", []), acc_cat))
            for pr in acc_presets:
                p_items = [str(x) for x in (pr.get("items") or [])]
                p_name = str(pr.get("name") or pr.get("id") or "세트")
                act_p = QAction(f"추천 세트 · {p_name}", acc_menu)
                act_p.triggered.connect(functools.partial(self._set_accessory_preset_and_preview, p_items, p_name))
                acc_menu.addAction(act_p)
            act_acc_clear = QAction("전부 해제", acc_menu)
            act_acc_clear.setEnabled(bool(cur_accs))
            act_acc_clear.triggered.connect(functools.partial(self._set_accessory_preset_and_preview, [], "전부 해제"))
            acc_menu.addAction(act_acc_clear)
            acc_menu.addSeparator()

            slot_groups = (
                ("head",),
                ("eyewear",),
                ("ear_side", "face", "neck"),
                ("mic", "shoulder_r", "shoulder_l"),
            )
            def _group_idx(slot_name: str) -> int:
                for gi, grp in enumerate(slot_groups):
                    if slot_name in grp:
                        return gi
                return len(slot_groups)

            prev_grp = None
            for acc in acc_items:
                aid = str(acc.get("id") or "")
                aname = str(acc.get("name") or aid)
                aicon = str(acc.get("icon") or "")
                gidx = _group_idx(str(acc.get("slot") or "head"))
                if prev_grp is not None and gidx != prev_grp:
                    acc_menu.addSeparator()
                prev_grp = gidx
                lbl = f"{aicon} {aname}".strip()
                act_a = QAction(lbl, acc_menu, checkable=True)
                act_a.setChecked(aid in cur_accs)
                act_a.triggered.connect(functools.partial(self._toggle_accessory_and_preview, aid, aname))
                acc_menu.addAction(act_a)
            menu.addMenu(acc_menu)

        # Mascot Scale Submenu
        scale_menu = QMenu("마스코트 크기", menu)
        scale_group = QActionGroup(scale_menu)
        scale_group.setExclusive(True)
        cur_scale = max(60, min(150, int(self.window.settings.get("mascot_scale", 100))))
        for pct, lbl in ((75, "75% (작게)"), (90, "90%"), (100, "100% (기본)"), (115, "115%"), (130, "130% (크게)"), (150, "150% (최대)")):
            act_sc = QAction(lbl, scale_menu, checkable=True)
            act_sc.setChecked(abs(cur_scale - pct) <= 2)
            act_sc.triggered.connect(functools.partial(self._set_scale_and_preview, pct))
            scale_group.addAction(act_sc)
            scale_menu.addAction(act_sc)
        menu.addMenu(scale_menu)

        # Windows Display 1, 2, ... Submenu
        disp_menu = QMenu("표시할 디스플레이", menu)
        disp_group = QActionGroup(disp_menu)
        disp_group.setExclusive(True)
        monitors = list_display_monitors()
        cur_mon = normalize_monitor_mode(self.window.settings.get("monitor_mode", "display:1"), monitors)
        for mon in monitors:
            act_d = QAction(str(mon["label"]), disp_menu, checkable=True)
            act_d.setChecked(cur_mon == mon["id"])
            act_d.triggered.connect(functools.partial(self._set_monitor_and_preview, mon["id"], mon["label"]))
            disp_group.addAction(act_d)
            disp_menu.addAction(act_d)
        disp_menu.addSeparator()
        act_all = QAction("모든 디스플레이", disp_menu, checkable=True)
        act_all.setChecked(cur_mon == "all")
        act_all.triggered.connect(functools.partial(self._set_monitor_and_preview, "all", "모든 디스플레이"))
        disp_group.addAction(act_all)
        disp_menu.addAction(act_all)
        menu.addMenu(disp_menu)

        act_voice = QAction("음성 사용", menu, checkable=True)
        act_voice.setChecked(bool(self.window.settings.get("voice_enabled", True)))
        act_voice.triggered.connect(lambda checked: self._apply_settings_patch({"voice_enabled": bool(checked)}))
        menu.addAction(act_voice)

        menu.addSeparator()

        upd_label = (
            f"새 버전 v{self._available_update.version} 업데이트..."
            if self._available_update is not None
            else f"업데이트 확인... (v{APP_VERSION})"
        )
        act_update = QAction(upd_label, menu)
        act_update.triggered.connect(lambda: self.check_for_updates(manual=True))
        menu.addAction(act_update)

        act_quit = QAction("종료", menu)
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)

    def _toggle_accessory_and_preview(self, acc_id: str, label: str) -> None:
        cat = load_accessory_catalog()
        nxt = toggle_accessory_id(self.window.settings.get("accessories", []), acc_id, cat)
        equipped = acc_id in nxt
        self._apply_settings_patch({"accessories": nxt, "_skip_live_push": True})
        self.window.handle_notification(
            {
                "source": "manual",
                "source_label": "악세사리 변경",
                "mood": "happy",
                "motion": "taskbar_bust_lean",
                "framing_mode": "bust",
                "voice_category": "info",
                "play_voice": False,
                "live_if_visible": True,
                "summary": f"{label}을(를) {'착용했어요!' if equipped else '해제했어요.'}",
                "duration_ms": 4800,
                "force": True,
                "skip_history": True,
            }
        )

    def _set_accessory_preset_and_preview(self, items: list[str], label: str) -> None:
        nxt = normalize_accessories(items)
        self._apply_settings_patch({"accessories": nxt, "_skip_live_push": True})
        self.window.handle_notification(
            {
                "source": "manual",
                "source_label": "악세사리 변경",
                "mood": "happy",
                "motion": "taskbar_bust_lean",
                "framing_mode": "bust",
                "voice_category": "info",
                "play_voice": False,
                "live_if_visible": True,
                "summary": f"'{label}' 적용 완료!" if nxt else "모든 악세사리를 해제했어요.",
                "duration_ms": 4800,
                "force": True,
                "skip_history": True,
            }
        )

    def _set_scale_and_preview(self, pct: int) -> None:
        clamped = max(60, min(150, int(pct)))
        self._apply_settings_patch({"mascot_scale": clamped})
        self.window.handle_notification(
            {
                "source": "manual",
                "source_label": "크기 변경",
                "mood": "happy",
                "voice_category": "info",
                "summary": f"후부키 크기를 {clamped}%로 조절했어요!",
                "duration_ms": 3800,
                "force": True,
                "skip_history": True,
            }
        )

    def _set_monitor_and_preview(self, mode_id: str, label: str) -> None:
        self._apply_settings_patch({"monitor_mode": mode_id})
        self.window.handle_notification(
            {
                "source": "manual",
                "source_label": "디스플레이 변경",
                "mood": "happy",
                "voice_category": "info",
                "summary": f"{label}에 표시되도록 설정했어요!",
                "duration_ms": 3800,
                "force": True,
                "skip_history": True,
            }
        )

    def _sync_ui_views(self) -> None:
        self._build_menu()
        if hasattr(self, "panel") and self.panel.isVisible():
            if hasattr(self.panel, "schedule_refresh"):
                self.panel.schedule_refresh()
            else:
                self.panel.refresh_all()

    def _set_setting(self, key: str, val: Any) -> None:
        self.window.settings[key] = val
        self.window.save_settings()
        self._sync_ui_views()

    def _on_history_updated(self) -> None:
        if hasattr(self, "panel") and self.panel.isVisible() and hasattr(self.panel, "refresh_history"):
            try:
                self.panel.refresh_history()
            except Exception:
                pass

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
                    sources["ai_agents"] = bool(v)
                    for pk in AI_PERSONA_KEYS:
                        sources[pk] = bool(v)
                elif nk in DEFAULT_SOURCES:
                    sources[nk] = bool(v)
                    if nk in AI_PERSONA_KEYS:
                        sources["ai_agents"] = any(bool(sources.get(pk, True)) for pk in AI_PERSONA_KEYS)
            self.window.settings["sources"] = sources
        bool_keys = (
            "click_through",
            "mouse_tracking",
            "head_patting",
            "bubble_reply",
            "auto_update_check",
            "voice_enabled",
            "dnd_enabled",
            "dnd_fullscreen",
            "quiet_hours_enabled",
            "monitor_battery",
            "monitor_resources",
        )
        str_keys = ("model_mode", "motion_mode", "framing_mode", "monitor_mode", "theme_mode", "quiet_hours_start", "quiet_hours_end")
        int_clamp_keys = {
            "mascot_scale": (60, 150, 100),
            "voice_volume": (0, 100, 75),
            "battery_threshold": (5, 90, 20),
            "ram_threshold": (60, 99, 92),
            "disk_threshold_gb": (1, 100, 5),
        }
        list_str_keys = ("muted_apps", "muted_keywords", "priority_keywords", "watched_processes")
        for key in (*str_keys, "duration_ms", "dnd_until_epoch", *int_clamp_keys.keys(), *bool_keys):
            if key in patch:
                if key in bool_keys:
                    self.window.settings[key] = bool(patch[key])
                elif key in int_clamp_keys:
                    lo, hi, fallback = int_clamp_keys[key]
                    try:
                        self.window.settings[key] = max(lo, min(hi, int(patch[key])))
                    except Exception:
                        self.window.settings[key] = fallback
                elif key == "dnd_until_epoch":
                    try:
                        self.window.settings[key] = max(0.0, float(patch[key] or 0.0))
                    except Exception:
                        self.window.settings[key] = 0.0
                elif key == "theme_mode":
                    val = str(patch[key] or "system").strip().lower()
                    self.window.settings[key] = val if val in ("system", "dark", "light") else "system"
                elif key == "model_mode":
                    val = str(patch[key] or "random").strip()
                    self.window.settings[key] = val if (val == "random" or val in FUBUKI_MODEL_IDS) else "random"
                elif key == "monitor_mode":
                    self.window.settings[key] = normalize_monitor_mode(patch[key])
                elif key in str_keys:
                    self.window.settings[key] = str(patch[key])
                else:
                    self.window.settings[key] = patch[key]
        if "click_through" in patch and bool(self.window.settings.get("click_through", False)):
            self.window._set_input_focus(False)
            self.window._set_click_through(True, force=True)
        for lk in list_str_keys:
            if lk in patch and isinstance(patch[lk], list):
                cleaned: list[str] = []
                for item in patch[lk]:
                    s = str(item or "").strip()
                    if s and s not in cleaned:
                        cleaned.append(s)
                self.window.settings[lk] = cleaned
        if "alarms" in patch and isinstance(patch["alarms"], list):
            self.window.settings["alarms"] = [dict(a) for a in patch["alarms"] if isinstance(a, dict)]
        if "accessories" in patch:
            self.window.settings["accessories"] = normalize_accessories(patch["accessories"])
            if not patch.get("_skip_live_push"):
                self.window.push_live_accessories(5200)
        if "voice_enabled" in patch or "voice_volume" in patch:
            ve = bool(self.window.settings.get("voice_enabled", True))
            vv = max(0, min(100, int(self.window.settings.get("voice_volume", 75))))
            try:
                self.window.view.page().runJavaScript(
                    f"window.setVoiceSettings && window.setVoiceSettings({json.dumps(ve)}, {vv});"
                )
            except Exception:
                pass
        self.window.save_settings()
        self._sync_ui_views()

    def _set_framing_and_preview(self, mode: str) -> None:
        self._set_setting("framing_mode", mode)
        mid = self.window.last_model_id
        self.window.handle_notification(
            {
                "model_id": mid,
                "framing_mode": mode,
                "motion": "taskbar_bust_lean",
                "mood": "happy",
                "voice_category": "info",
                "summary": "확대 모드로 전환했어요!" if mode == "full" else "상반신 모드로 전환했어요!",
                "duration_ms": 4500,
                "force": True,
                "skip_history": True,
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
        if key == "ai_agents":
            for pk in AI_PERSONA_KEYS:
                sources[pk] = bool(checked)
        elif key in AI_PERSONA_KEYS:
            sources["ai_agents"] = any(bool(sources.get(pk, True)) for pk in AI_PERSONA_KEYS)
        self.window.settings["sources"] = sources
        self.window.save_settings()
        self._sync_ui_views()
        short_label = dict((k, s) for k, _, s in SOURCE_MENU_ITEMS).get(key, key)
        msg = f"{short_label} 알림을 켰어요." if checked else f"{short_label} 알림을 껐어요."
        self.window.handle_notification(
            {
                "mood": "happy" if checked else "explain",
                "voice_category": "info",
                "summary": msg,
                "duration_ms": 3500,
                "force": True,
                "skip_history": True,
            }
        )

    def _select_and_preview_model(self, model_id: str) -> None:
        self._set_setting("model_mode", model_id)
        self._trigger_demo(model_id=model_id)

    def _reload_models(self) -> None:
        self.window.reload_models()
        self._sync_ui_views()

    def _shutdown_resources(self) -> None:
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        try:
            self.scheduler.stop()
        except Exception:
            pass
        try:
            self.broker.clear_all_skip()
        except Exception:
            pass
        try:
            self.watcher.stop()
        except Exception:
            pass
        try:
            self.tray.hide()
        except Exception:
            pass
        try:
            self.window._hit_timer.stop()
            self.window._failsafe_timer.stop()
            self.window.hide()
            self.window.view.load(QUrl("about:blank"))
        except Exception:
            pass
        try:
            self.server.shutdown()
        except Exception:
            pass
        try:
            self.server.server_close()
        except Exception:
            pass

    def _quit(self) -> None:
        self._shutdown_resources()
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
