"""
General-Purpose Notification Hub Engine for Antigravity-chan (Fubuki Notification Hub).

Provides zero-dependency cross-platform (Win32 native + Linux/macOS stdlib fallback):
1. Do-Not-Disturb (DND), timed Focus sessions, overnight Quiet Hours, and Fullscreen auto-DND
2. App & Keyword filtering (muted apps, muted keywords, DND-bypassing priority keywords)
3. Persistent Notification History (`history.json`, max 200 items) with search/replay/mute helpers
4. Countdown Timers, Pomodoro Focus/Break state machine, and Scheduled Alarms/Reminders
5. PC System Status Monitor (battery low, RAM/disk threshold, watched process exit detection)
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import datetime as _dt
import json
import os
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable


DEFAULT_HUB_SOURCES: dict[str, bool] = {
    "messengers": True,
    "phone_link": True,
    "mail_calendar": True,
    "browsers": True,
    "dev_tools": True,
    "media_games": True,
    "system": True,
    "other_apps": True,
    "timers": True,
    "cli_webhook": True,
    "pc_monitor": True,
    "ai_agents": True,
    # Legacy per-agent sub-toggles preserved for hook compatibility
    "antigravity": True,
    "codex": True,
    "claude": True,
}

SOURCE_DISPLAY_LABELS: dict[str, str] = {
    "messengers": "메신저 · 채팅",
    "phone_link": "휴대폰과 연결",
    "mail_calendar": "메일 · 캘린더",
    "browsers": "브라우저 · 웹",
    "dev_tools": "개발 · 터미널",
    "media_games": "미디어 · 게임",
    "system": "Windows 시스템",
    "other_apps": "기타 앱",
    "timers": "타이머 · 알람",
    "cli_webhook": "명령어 · 웹훅",
    "pc_monitor": "PC 상태 모니터",
    "ai_agents": "AI 에이전트",
    "antigravity": "Antigravity",
    "codex": "Codex",
    "claude": "Claude Code",
    "manual": "직접 알림",
}


def parse_hhmm(val: str, fallback: tuple[int, int] = (23, 0)) -> tuple[int, int]:
    try:
        parts = str(val or "").strip().split(":")
        if len(parts) >= 2:
            h = int(parts[0])
            m = int(parts[1])
            if 0 <= h <= 23 and 0 <= m <= 59:
                return h, m
    except Exception:
        pass
    return fallback


def is_in_quiet_hours(now_time: _dt.time, start_hhmm: str, end_hhmm: str) -> bool:
    sh, sm = parse_hhmm(start_hhmm, (23, 0))
    eh, em = parse_hhmm(end_hhmm, (8, 0))
    cur_min = now_time.hour * 60 + now_time.minute
    start_min = sh * 60 + sm
    end_min = eh * 60 + em
    if start_min == end_min:
        return False
    if start_min < end_min:
        return start_min <= cur_min < end_min
    return cur_min >= start_min or cur_min < end_min


def parse_duration_spec(spec: str | int | float) -> int:
    """Parse flexible timer specs like `10m`, `90s`, `1h30m`, `25:00`, or integer seconds."""
    if isinstance(spec, (int, float)):
        return max(1, int(round(float(spec))))
    s = str(spec or "").strip().lower()
    if not s:
        raise ValueError("Empty duration")
    if ":" in s:
        parts = [int(p) for p in s.split(":")]
        if len(parts) == 2:
            return max(1, parts[0] * 60 + parts[1])
        if len(parts) == 3:
            return max(1, parts[0] * 3600 + parts[1] * 60 + parts[2])
    import re
    tokens = re.findall(r"(\d+(?:\.\d+)?)\s*([hms분초시간]?)", s)
    if not tokens:
        raise ValueError(f"Invalid duration: {spec}")
    # Pure number without unit defaults to seconds if >= 1
    if len(tokens) == 1 and tokens[0][1] == "":
        return max(1, int(round(float(tokens[0][0]))))
    total = 0.0
    for num_s, unit in tokens:
        val = float(num_s)
        if unit in ("h", "시간"):
            total += val * 3600.0
        elif unit in ("m", "분"):
            total += val * 60.0
        else:
            total += val
    return max(1, int(round(total)))


_WIN32_HUB_APIS_CACHE: dict[str, Any] | None = None


def _norm_win32_handle(h: Any) -> int:
    return (int(h) & 0xFFFFFFFFFFFFFFFF) if h else 0


def _win32_hub_apis() -> dict[str, Any]:
    """Configure explicit 64-bit Win32 ctypes argtypes/restype so HANDLE/HWND/HMONITOR never truncate to c_int."""
    global _WIN32_HUB_APIS_CACHE
    if _WIN32_HUB_APIS_CACHE is not None:
        return _WIN32_HUB_APIS_CACHE
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    get_fg = user32.GetForegroundWindow
    get_fg.argtypes = []
    get_fg.restype = wintypes.HWND

    get_cls = user32.GetClassNameW
    get_cls.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    get_cls.restype = ctypes.c_int

    get_pid = user32.GetWindowThreadProcessId
    get_pid.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    get_pid.restype = wintypes.DWORD

    get_rect = user32.GetWindowRect
    get_rect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    get_rect.restype = wintypes.BOOL

    mon_from_win = user32.MonitorFromWindow
    mon_from_win.argtypes = [wintypes.HWND, wintypes.DWORD]
    mon_from_win.restype = wintypes.HANDLE

    get_mon_info = user32.GetMonitorInfoW
    get_mon_info.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    get_mon_info.restype = wintypes.BOOL

    get_pwr = kernel32.GetSystemPowerStatus
    get_pwr.argtypes = [ctypes.c_void_p]
    get_pwr.restype = wintypes.BOOL

    glob_mem = kernel32.GlobalMemoryStatusEx
    glob_mem.argtypes = [ctypes.c_void_p]
    glob_mem.restype = wintypes.BOOL

    create_snap = kernel32.CreateToolhelp32Snapshot
    create_snap.argtypes = [wintypes.DWORD, wintypes.DWORD]
    create_snap.restype = wintypes.HANDLE

    proc_first = kernel32.Process32FirstW
    proc_first.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    proc_first.restype = wintypes.BOOL

    proc_next = kernel32.Process32NextW
    proc_next.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    proc_next.restype = wintypes.BOOL

    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL

    _WIN32_HUB_APIS_CACHE = {
        "GetForegroundWindow": get_fg,
        "GetClassNameW": get_cls,
        "GetWindowThreadProcessId": get_pid,
        "GetWindowRect": get_rect,
        "MonitorFromWindow": mon_from_win,
        "GetMonitorInfoW": get_mon_info,
        "GetSystemPowerStatus": get_pwr,
        "GlobalMemoryStatusEx": glob_mem,
        "CreateToolhelp32Snapshot": create_snap,
        "Process32FirstW": proc_first,
        "Process32NextW": proc_next,
        "CloseHandle": close_handle,
    }
    return _WIN32_HUB_APIS_CACHE


def is_foreground_fullscreen() -> bool:
    """Detect whether the user is currently in a fullscreen game/video/presentation on Windows."""
    if sys.platform != "win32":
        return False
    try:
        w32 = _win32_hub_apis()
        hwnd = _norm_win32_handle(w32["GetForegroundWindow"]())
        if not hwnd:
            return False
        cls_buf = ctypes.create_unicode_buffer(64)
        w32["GetClassNameW"](hwnd, cls_buf, 64)
        if cls_buf.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            return False
        pid = wintypes.DWORD(0)
        w32["GetWindowThreadProcessId"](hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return False
        rc = wintypes.RECT()
        if not w32["GetWindowRect"](hwnd, ctypes.byref(rc)):
            return False
        MONITOR_DEFAULTTONEAREST = 2
        hmon = _norm_win32_handle(w32["MonitorFromWindow"](hwnd, MONITOR_DEFAULTTONEAREST))
        if not hmon:
            return False

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not w32["GetMonitorInfoW"](hmon, ctypes.byref(mi)):
            return False
        mr = mi.rcMonitor
        return (
            rc.left <= mr.left
            and rc.top <= mr.top
            and rc.right >= mr.right
            and rc.bottom >= mr.bottom
        )
    except Exception:
        return False


def get_battery_status() -> dict[str, Any] | None:
    """Return `{"percent": int, "charging": bool}` or None if no battery is present."""
    if sys.platform == "win32":
        try:
            class _SYSTEM_POWER_STATUS(ctypes.Structure):
                _fields_ = [
                    ("ACLineStatus", ctypes.c_byte),
                    ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte),
                    ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", wintypes.DWORD),
                    ("BatteryFullLifeTime", wintypes.DWORD),
                ]

            st = _SYSTEM_POWER_STATUS()
            if not _win32_hub_apis()["GetSystemPowerStatus"](ctypes.byref(st)):
                return None
            # BatteryFlag 128 = No system battery; BatteryLifePercent 255 = Unknown
            if (st.BatteryFlag & 128) or st.BatteryLifePercent < 0 or st.BatteryLifePercent > 100:
                return None
            return {
                "percent": int(st.BatteryLifePercent),
                "charging": bool(st.ACLineStatus == 1 or (st.BatteryFlag & 8)),
            }
        except Exception:
            return None

    # Linux sysfs fallback
    ps_root = Path("/sys/class/power_supply")
    if ps_root.exists():
        for bat in sorted(ps_root.glob("BAT*")):
            try:
                cap = int((bat / "capacity").read_text().strip())
                status = (bat / "status").read_text().strip().lower()
                return {"percent": cap, "charging": status in ("charging", "full")}
            except Exception:
                continue
    return None


def get_memory_usage_percent() -> float | None:
    """Return system RAM usage percentage (0..100)."""
    if sys.platform == "win32":
        try:
            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", wintypes.DWORD),
                    ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            ms = _MEMORYSTATUSEX()
            ms.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if _win32_hub_apis()["GlobalMemoryStatusEx"](ctypes.byref(ms)) and ms.ullTotalPhys > 0:
                used = ms.ullTotalPhys - ms.ullAvailPhys
                return round((used / ms.ullTotalPhys) * 100.0, 1)
        except Exception:
            return None

    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            vals: dict[str, int] = {}
            for ln in meminfo.read_text().splitlines():
                if ":" in ln:
                    k, rest = ln.split(":", 1)
                    num = rest.strip().split()[0]
                    vals[k.strip()] = int(num)
            tot = vals.get("MemTotal", 0)
            avail = vals.get("MemAvailable", 0)
            if tot > 0:
                return round(((tot - avail) / tot) * 100.0, 1)
        except Exception:
            pass
    return None


def get_disk_free_gb(target: Path | None = None) -> float | None:
    try:
        p = target or Path.home()
        usage = shutil.disk_usage(str(p))
        return round(usage.free / (1024 ** 3), 2)
    except Exception:
        return None


def list_running_process_names() -> set[str]:
    """Return lowercase executable names currently running on the host (fast, zero console flash)."""
    out: set[str] = set()
    if sys.platform == "win32":
        TH32CS_SNAPPROCESS = 0x00000002
        INVALID_HANDLE_VALUE = _norm_win32_handle(ctypes.c_void_p(-1).value)

        class _PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        try:
            w32 = _win32_hub_apis()
            snap = _norm_win32_handle(w32["CreateToolhelp32Snapshot"](TH32CS_SNAPPROCESS, 0))
            if snap == INVALID_HANDLE_VALUE or not snap:
                return out
            try:
                pe = _PROCESSENTRY32W()
                pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
                if w32["Process32FirstW"](snap, ctypes.byref(pe)):
                    while True:
                        nm = str(pe.szExeFile or "").strip().lower()
                        if nm:
                            out.add(nm)
                        if not w32["Process32NextW"](snap, ctypes.byref(pe)):
                            break
            finally:
                w32["CloseHandle"](snap)
        except Exception:
            return out
        return out

    proc_dir = Path("/proc")
    if proc_dir.exists():
        for sub in proc_dir.iterdir():
            if not sub.name.isdigit():
                continue
            try:
                comm = (sub / "comm").read_text(errors="ignore").strip().lower()
                if comm:
                    out.add(comm)
            except Exception:
                continue
    return out


class NotificationHistoryStore:
    """Thread-safe ring buffer of recent notifications persisted to `history.json`."""

    def __init__(self, path: Path, max_items: int = 200) -> None:
        self.path = path
        self.max_items = max_items
        self._lock = threading.Lock()
        self._items: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._items = [x for x in raw if isinstance(x, dict)][-self.max_items:]
        except Exception:
            self._items = []

    def _save_locked(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._items, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def record(self, payload: dict[str, Any], *, suppressed: bool = False, reason: str = "") -> dict[str, Any]:
        now = _dt.datetime.now()
        src = str(payload.get("source") or "manual").strip() or "manual"
        app_name = str(
            payload.get("app_name")
            or payload.get("source_label")
            or payload.get("app_id")
            or SOURCE_DISPLAY_LABELS.get(src, src)
        ).strip()
        summary = str(payload.get("summary") or payload.get("title") or "알림").strip()
        title_txt = str(payload.get("title_text") or payload.get("title") or app_name).strip()
        item: dict[str, Any] = {
            "id": f"n_{uuid.uuid4().hex[:10]}",
            "epoch": round(time.time(), 2),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "source": src,
            "source_label": SOURCE_DISPLAY_LABELS.get(src, src),
            "app_name": app_name,
            "app_id": str(payload.get("app_id") or app_name),
            "title": title_txt,
            "summary": summary,
            "mood": str(payload.get("mood") or "happy"),
            "suppressed": bool(suppressed),
            "suppress_reason": reason,
        }
        with self._lock:
            self._items.append(item)
            if len(self._items) > self.max_items:
                self._items = self._items[-self.max_items:]
            self._save_locked()
        return dict(item)

    def list_items(self, *, source: str | None = None, query: str = "", limit: int = 100) -> list[dict[str, Any]]:
        q = str(query or "").strip().lower()
        with self._lock:
            items = list(reversed(self._items))
        out: list[dict[str, Any]] = []
        for it in items:
            if source and source != "all" and it.get("source") != source:
                continue
            if q:
                blob = f"{it.get('app_name', '')} {it.get('title', '')} {it.get('summary', '')} {it.get('source_label', '')}".lower()
                if q not in blob:
                    continue
            out.append(dict(it))
            if len(out) >= limit:
                break
        return out

    def today_count(self) -> int:
        today = _dt.datetime.now().strftime("%Y-%m-%d")
        with self._lock:
            return sum(1 for it in self._items if it.get("date") == today)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._save_locked()


def evaluate_notification_gate(
    payload: dict[str, Any],
    settings: dict[str, Any],
    *,
    now_dt: _dt.datetime | None = None,
    fullscreen_checker: Callable[[], bool] = is_foreground_fullscreen,
) -> tuple[bool, str]:
    """
    Evaluate whether an incoming notification should pop up on screen.

    Returns `(allowed, reason)`:
    - `reason == "muted_app"` or `"muted_keyword"` -> completely dropped (not recorded in history)
    - `reason == "dnd"` / `"quiet_hours"` / `"fullscreen"` -> suppressed popup, but recorded in history!
    """
    if bool(payload.get("force", False)):
        return True, ""

    app_blob = f"{payload.get('app_id', '')} {payload.get('app_name', '')} {payload.get('source_label', '')}".lower()
    text_blob = f"{payload.get('title_text', '')} {payload.get('title', '')} {payload.get('summary', '')} {app_blob}".lower()

    muted_apps = [str(x).strip().lower() for x in (settings.get("muted_apps") or []) if str(x).strip()]
    for ma in muted_apps:
        if ma and ma in app_blob:
            return False, "muted_app"

    muted_kws = [str(x).strip().lower() for x in (settings.get("muted_keywords") or []) if str(x).strip()]
    for mk in muted_kws:
        if mk and mk in text_blob:
            return False, "muted_keyword"

    priority = bool(payload.get("priority", False))
    if not priority:
        prio_kws = [str(x).strip().lower() for x in (settings.get("priority_keywords") or []) if str(x).strip()]
        for pk in prio_kws:
            if pk and pk in text_blob:
                priority = True
                break

    if priority:
        return True, "priority"

    # Timed or manual Do-Not-Disturb
    now_epoch = time.time()
    dnd_until = float(settings.get("dnd_until_epoch") or 0.0)
    if bool(settings.get("dnd_enabled", False)):
        if dnd_until <= 0.0 or now_epoch < dnd_until:
            return False, "dnd"

    # Scheduled Quiet Hours
    cur_dt = now_dt or _dt.datetime.now()
    if bool(settings.get("quiet_hours_enabled", False)):
        q_start = str(settings.get("quiet_hours_start") or "23:00")
        q_end = str(settings.get("quiet_hours_end") or "08:00")
        if is_in_quiet_hours(cur_dt.time(), q_start, q_end):
            return False, "quiet_hours"

    # Fullscreen game / presentation auto-DND (timers still show unless manual DND is on)
    if bool(settings.get("dnd_fullscreen", False)) and payload.get("source") != "timers":
        if fullscreen_checker():
            return False, "fullscreen"

    return True, ""


class HubScheduler:
    """
    Background 1Hz scheduler for:
    - Countdown Timer
    - Pomodoro Focus/Break timer
    - Scheduled Alarms & Reminders (`HH:MM`, `daily` / `weekdays` / `once`)
    - PC System Status Monitor (Battery, Memory/Disk, Watched Process completion)
    """

    def __init__(
        self,
        *,
        on_notify: Callable[[dict[str, Any]], None],
        get_settings: Callable[[], dict[str, Any]],
        on_patch_settings: Callable[[dict[str, Any]], None] | None = None,
        process_lister: Callable[[], set[str]] = list_running_process_names,
        battery_reader: Callable[[], dict[str, Any] | None] = get_battery_status,
        ram_reader: Callable[[], float | None] = get_memory_usage_percent,
        disk_reader: Callable[[], float | None] = get_disk_free_gb,
    ) -> None:
        self._on_notify = on_notify
        self._get_settings = get_settings
        self._on_patch_settings = on_patch_settings
        self._process_lister = process_lister
        self._battery_reader = battery_reader
        self._ram_reader = ram_reader
        self._disk_reader = disk_reader

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        # Countdown timer state
        self._timer_active = False
        self._timer_paused = False
        self._timer_total_sec = 0
        self._timer_remaining_sec = 0.0
        self._timer_label = "타이머"
        self._timer_last_mono = 0.0

        # Pomodoro state
        self._pomo_active = False
        self._pomo_paused = False
        self._pomo_phase = "focus"  # "focus" | "break"
        self._pomo_cycle = 1
        self._pomo_focus_min = 25
        self._pomo_break_min = 5
        self._pomo_auto_dnd = False
        self._pomo_total_sec = 25 * 60
        self._pomo_remaining_sec = 0.0
        self._pomo_last_mono = 0.0

        # System monitor state
        self._last_sys_check_mono = 0.0
        self._battery_alerted = False
        self._last_ram_alert_mono = 0.0
        self._last_disk_alert_mono = 0.0
        self._seen_watched_procs: set[str] = set()
        self._proc_seeded = False

        # Track fired alarms by `alarm_id -> "YYYY-MM-DD HH:MM"`
        self._fired_alarm_slots: dict[str, str] = {}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="HubScheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception:
                pass
            self._stop_event.wait(0.5)

    # ---------------- Countdown Timer API ----------------
    def start_timer(self, seconds: int, label: str = "타이머") -> dict[str, Any]:
        sec = max(1, int(seconds))
        lbl = str(label or "타이머").strip() or "타이머"
        with self._lock:
            self._timer_active = True
            self._timer_paused = False
            self._timer_total_sec = sec
            self._timer_remaining_sec = float(sec)
            self._timer_label = lbl
            self._timer_last_mono = time.monotonic()
        return self.get_state()

    def pause_timer(self, paused: bool | None = None) -> dict[str, Any]:
        with self._lock:
            if self._timer_active:
                now = time.monotonic()
                if not self._timer_paused:
                    self._timer_remaining_sec = max(0.0, self._timer_remaining_sec - (now - self._timer_last_mono))
                next_p = (not self._timer_paused) if paused is None else bool(paused)
                self._timer_paused = next_p
                self._timer_last_mono = now
        return self.get_state()

    def cancel_timer(self) -> dict[str, Any]:
        with self._lock:
            self._timer_active = False
            self._timer_paused = False
            self._timer_remaining_sec = 0.0
        return self.get_state()

    # ---------------- Pomodoro API ----------------
    def start_pomodoro(self, focus_min: int = 25, break_min: int = 5, auto_dnd: bool = False) -> dict[str, Any]:
        fm = max(1, min(180, int(focus_min)))
        bm = max(1, min(60, int(break_min)))
        with self._lock:
            self._pomo_active = True
            self._pomo_paused = False
            self._pomo_phase = "focus"
            self._pomo_cycle = 1
            self._pomo_focus_min = fm
            self._pomo_break_min = bm
            self._pomo_auto_dnd = bool(auto_dnd)
            self._pomo_total_sec = fm * 60
            self._pomo_remaining_sec = float(fm * 60)
            self._pomo_last_mono = time.monotonic()
        if auto_dnd and self._on_patch_settings is not None:
            self._on_patch_settings({"dnd_enabled": True, "dnd_until_epoch": 0.0})
        return self.get_state()

    def pause_pomodoro(self, paused: bool | None = None) -> dict[str, Any]:
        with self._lock:
            if self._pomo_active:
                now = time.monotonic()
                if not self._pomo_paused:
                    self._pomo_remaining_sec = max(0.0, self._pomo_remaining_sec - (now - self._pomo_last_mono))
                next_p = (not self._pomo_paused) if paused is None else bool(paused)
                self._pomo_paused = next_p
                self._pomo_last_mono = now
        return self.get_state()

    def stop_pomodoro(self) -> dict[str, Any]:
        was_auto_dnd = False
        with self._lock:
            was_auto_dnd = self._pomo_active and self._pomo_auto_dnd
            self._pomo_active = False
            self._pomo_paused = False
            self._pomo_remaining_sec = 0.0
        if was_auto_dnd and self._on_patch_settings is not None:
            self._on_patch_settings({"dnd_enabled": False, "dnd_until_epoch": 0.0})
        return self.get_state()

    def get_state(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            t_rem = self._timer_remaining_sec
            if self._timer_active and not self._timer_paused:
                t_rem = max(0.0, t_rem - (now - self._timer_last_mono))
            p_rem = self._pomo_remaining_sec
            if self._pomo_active and not self._pomo_paused:
                p_rem = max(0.0, p_rem - (now - self._pomo_last_mono))
            return {
                "timer": {
                    "active": self._timer_active,
                    "paused": self._timer_paused,
                    "label": self._timer_label,
                    "total_sec": self._timer_total_sec,
                    "remaining_sec": int(round(t_rem)),
                },
                "pomodoro": {
                    "active": self._pomo_active,
                    "paused": self._pomo_paused,
                    "phase": self._pomo_phase,
                    "cycle": self._pomo_cycle,
                    "focus_min": self._pomo_focus_min,
                    "break_min": self._pomo_break_min,
                    "auto_dnd": self._pomo_auto_dnd,
                    "total_sec": self._pomo_total_sec,
                    "remaining_sec": int(round(p_rem)),
                },
            }

    # ---------------- Core 1Hz Tick ----------------
    def tick(self, *, now_dt: _dt.datetime | None = None, force_sys_check: bool = False) -> None:
        now = time.monotonic()
        fire_events: list[dict[str, Any]] = []
        dnd_patch: dict[str, Any] | None = None

        with self._lock:
            # 1) Countdown Timer
            if self._timer_active and not self._timer_paused:
                elapsed = max(0.0, now - self._timer_last_mono)
                self._timer_last_mono = now
                self._timer_remaining_sec -= elapsed
                if self._timer_remaining_sec <= 0.0:
                    lbl = self._timer_label
                    self._timer_active = False
                    self._timer_remaining_sec = 0.0
                    fire_events.append(
                        {
                            "source": "timers",
                            "source_label": "타이머",
                            "app_name": "타이머",
                            "app_id": "FubukiHub.Timer",
                            "mood": "happy",
                            "priority": True,
                            "title_text": lbl,
                            "summary": f"{lbl} 시간이 다 되었어요!",
                        }
                    )

            # 2) Pomodoro
            if self._pomo_active and not self._pomo_paused:
                elapsed_p = max(0.0, now - self._pomo_last_mono)
                self._pomo_last_mono = now
                self._pomo_remaining_sec -= elapsed_p
                if self._pomo_remaining_sec <= 0.0:
                    if self._pomo_phase == "focus":
                        cyc = self._pomo_cycle
                        is_long = (cyc % 4 == 0)
                        brk_min = max(self._pomo_break_min * 3, 15) if is_long else self._pomo_break_min
                        self._pomo_phase = "break"
                        self._pomo_total_sec = brk_min * 60
                        self._pomo_remaining_sec = float(brk_min * 60)
                        if self._pomo_auto_dnd:
                            dnd_patch = {"dnd_enabled": False, "dnd_until_epoch": 0.0}
                        fire_events.append(
                            {
                                "source": "timers",
                                "source_label": "뽀모도로",
                                "app_name": "뽀모도로 타이머",
                                "app_id": "FubukiHub.Pomodoro",
                                "mood": "happy",
                                "priority": True,
                                "title_text": f"집중 {cyc}회차 완료",
                                "summary": f"집중 {cyc}회차 완료! {brk_min}분 동안 편하게 쉬어요.",
                            }
                        )
                    else:
                        self._pomo_cycle += 1
                        cyc = self._pomo_cycle
                        self._pomo_phase = "focus"
                        self._pomo_total_sec = self._pomo_focus_min * 60
                        self._pomo_remaining_sec = float(self._pomo_focus_min * 60)
                        if self._pomo_auto_dnd:
                            dnd_patch = {"dnd_enabled": True, "dnd_until_epoch": 0.0}
                        fire_events.append(
                            {
                                "source": "timers",
                                "source_label": "뽀모도로",
                                "app_name": "뽀모도로 타이머",
                                "app_id": "FubukiHub.Pomodoro",
                                "mood": "explain",
                                "priority": True,
                                "title_text": f"집중 {cyc}회차 시작",
                                "summary": f"휴식 끝! 집중 {cyc}회차({self._pomo_focus_min}분)를 시작할게요.",
                            }
                        )

        if dnd_patch is not None and self._on_patch_settings is not None:
            self._on_patch_settings(dnd_patch)

        settings = self._get_settings()
        sources = settings.get("sources") if isinstance(settings.get("sources"), dict) else {}

        # Auto-expire timed DND cleanly
        dnd_until = float(settings.get("dnd_until_epoch") or 0.0)
        if bool(settings.get("dnd_enabled", False)) and dnd_until > 0.0 and time.time() >= dnd_until:
            if self._on_patch_settings is not None:
                self._on_patch_settings({"dnd_enabled": False, "dnd_until_epoch": 0.0})

        # 3) Scheduled Alarms & Reminders
        cur_dt = now_dt or _dt.datetime.now()
        cur_hhmm = cur_dt.strftime("%H:%M")
        cur_date = cur_dt.strftime("%Y-%m-%d")
        slot_key = f"{cur_date} {cur_hhmm}"
        is_weekday = cur_dt.weekday() < 5
        raw_alarms = settings.get("alarms")
        if isinstance(raw_alarms, list) and raw_alarms and bool(sources.get("timers", True)):
            mutated_alarms = False
            new_alarms: list[dict[str, Any]] = []
            for al in raw_alarms:
                if not isinstance(al, dict):
                    continue
                al_copy = dict(al)
                aid = str(al_copy.get("id") or "")
                enabled = bool(al_copy.get("enabled", True))
                rep = str(al_copy.get("repeat") or "daily").lower()
                if (
                    enabled
                    and str(al_copy.get("time") or "") == cur_hhmm
                    and self._fired_alarm_slots.get(aid) != slot_key
                    and (rep != "weekdays" or is_weekday)
                ):
                    self._fired_alarm_slots[aid] = slot_key
                    lbl = str(al_copy.get("label") or "알람").strip() or "알람"
                    fire_events.append(
                        {
                            "source": "timers",
                            "source_label": f"알람 {cur_hhmm}",
                            "app_name": "알람 · 리마인더",
                            "app_id": "FubukiHub.Alarm",
                            "mood": "happy",
                            "priority": True,
                            "title_text": lbl,
                            "summary": f"[{cur_hhmm}] {lbl}",
                        }
                    )
                    if rep == "once":
                        al_copy["enabled"] = False
                        mutated_alarms = True
                new_alarms.append(al_copy)
            if mutated_alarms and self._on_patch_settings is not None:
                self._on_patch_settings({"alarms": new_alarms})

        # 4) PC System & Process Monitor (polled every 4s unless forced)
        if force_sys_check or (now - self._last_sys_check_mono) >= 4.0:
            self._last_sys_check_mono = now
            if bool(sources.get("pc_monitor", True)):
                self._check_pc_monitors(now, settings, fire_events)

        for ev in fire_events:
            if bool(sources.get(ev["source"], True)):
                self._on_notify(ev)

    def _check_pc_monitors(self, now_mono: float, settings: dict[str, Any], out_events: list[dict[str, Any]]) -> None:
        # A) Battery Low
        if bool(settings.get("monitor_battery", True)):
            thresh = max(5, min(90, int(settings.get("battery_threshold", 20))))
            bat = self._battery_reader()
            if bat is not None:
                pct = int(bat["percent"])
                charging = bool(bat["charging"])
                if charging or pct > (thresh + 5):
                    self._battery_alerted = False
                elif (not charging) and pct <= thresh and (not self._battery_alerted):
                    self._battery_alerted = True
                    out_events.append(
                        {
                            "source": "pc_monitor",
                            "source_label": "배터리 경고",
                            "app_name": "PC 상태 모니터",
                            "app_id": "FubukiHub.Battery",
                            "mood": "panic",
                            "priority": True,
                            "title_text": f"배터리 {pct}%",
                            "summary": f"배터리가 {pct}% 남았어요! 충전기를 연결해 주세요.",
                        }
                    )

        # B) High RAM / Low Disk Free (30-min cooldown)
        if bool(settings.get("monitor_resources", False)):
            ram_thresh = max(60, min(99, int(settings.get("ram_threshold", 92))))
            ram_pct = self._ram_reader()
            if ram_pct is not None and ram_pct >= ram_thresh and (now_mono - self._last_ram_alert_mono) >= 1800.0:
                self._last_ram_alert_mono = now_mono
                out_events.append(
                    {
                        "source": "pc_monitor",
                        "source_label": "메모리 경고",
                        "app_name": "PC 상태 모니터",
                        "app_id": "FubukiHub.Memory",
                        "mood": "panic",
                        "title_text": f"메모리 {ram_pct:.0f}%",
                        "summary": f"시스템 메모리 사용량이 {ram_pct:.0f}%에 도달했어요!",
                    }
                )

            disk_thresh_gb = max(1, min(100, int(settings.get("disk_threshold_gb", 5))))
            free_gb = self._disk_reader()
            if free_gb is not None and free_gb <= float(disk_thresh_gb) and (now_mono - self._last_disk_alert_mono) >= 1800.0:
                self._last_disk_alert_mono = now_mono
                out_events.append(
                    {
                        "source": "pc_monitor",
                        "source_label": "저장공간 경고",
                        "app_name": "PC 상태 모니터",
                        "app_id": "FubukiHub.Disk",
                        "mood": "panic",
                        "title_text": f"남은 용량 {free_gb:.1f}GB",
                        "summary": f"디스크 여유 공간이 {free_gb:.1f}GB밖에 남지 않았어요!",
                    }
                )

        # C) Watched Process Exit Detection
        watched = [str(p).strip().lower() for p in (settings.get("watched_processes") or []) if str(p).strip()]
        if not watched:
            self._seen_watched_procs.clear()
            self._proc_seeded = False
            return

        running = self._process_lister()
        currently_active: set[str] = set()
        for target in watched:
            target_stem = target[:-4] if target.endswith(".exe") else target
            if target in running or f"{target_stem}.exe" in running or target_stem in running:
                currently_active.add(target)

        if not self._proc_seeded:
            self._seen_watched_procs = currently_active
            self._proc_seeded = True
            return

        exited = self._seen_watched_procs - currently_active
        self._seen_watched_procs = currently_active
        for proc_name in sorted(exited):
            out_events.append(
                {
                    "source": "pc_monitor",
                    "source_label": "프로세스 종료",
                    "app_name": proc_name,
                    "app_id": f"Process:{proc_name}",
                    "mood": "happy",
                    "priority": True,
                    "title_text": proc_name,
                    "summary": f"감시 중이던 작업({proc_name}) 실행이 완료되었어요!",
                }
            )
