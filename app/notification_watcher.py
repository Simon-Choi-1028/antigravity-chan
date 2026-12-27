"""
Windows Notification Watcher for Antigravity-chan.

Monitors (read-only, zero external dependencies):
1. Windows Action Center / Toast DB (%LOCALAPPDATA%\\Microsoft\\Windows\\Notifications\\wpndatabase.db + -wal)
   - Windows 휴대폰과의 연결 (Phone Link: SMS, mobile KakaoTalk, Discord, Telegram, Instagram, FileTransfer, etc.)
   - PC Messengers (Discord, Slack, Telegram, Teams, LINE, WhatsApp, Signal, browser web-messengers)
   - AI Agents (Antigravity, Claude, ChatGPT, Codex, Cursor, Windsurf, Copilot)
2. KakaoTalk PC custom popup windows (topmost EVA_Window_Dblclk popups outside the main KakaoTalk window rect)
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

PHONE_APP_MAP: list[tuple[str, str]] = [
    ("com.kakao.talk", "카카오톡"),
    ("yourphonemessages", "문자"),
    ("com.discord", "Discord"),
    ("org.telegram", "텔레그램"),
    ("com.instagram", "Instagram"),
    ("com.slack", "Slack"),
    ("com.whatsapp", "WhatsApp"),
    ("jp.naver.line", "LINE"),
    ("filetransfer", "휴대폰 파일"),
]

MESSENGER_PID_MAP: list[tuple[str, str]] = [
    ("discord", "Discord"),
    ("kakao", "카카오톡"),
    ("slack", "Slack"),
    ("telegram", "텔레그램"),
    ("msteams", "Teams"),
    ("teams", "Teams"),
    ("naver.line", "LINE"),
    ("lineapp", "LINE"),
    ("linedesktop", "LINE"),
    ("whatsapp", "WhatsApp"),
    ("signal", "Signal"),
    ("mattermost", "Mattermost"),
    ("zulip", "Zulip"),
    ("skype", "Skype"),
    ("wechat", "WeChat"),
    ("nateon", "네이트온"),
]

BROWSER_KEYS = ("chrome", "msedge", "microsoftedge", "microsoft.edge", "brave", "firefox", "whale", "vivaldi")
WEB_MESSENGER_MAP: list[tuple[str, str]] = [
    ("discord.com", "Discord"),
    ("slack.com", "Slack"),
    ("web.whatsapp.com", "WhatsApp"),
    ("web.telegram.org", "텔레그램"),
    ("teams.microsoft.com", "Teams"),
    ("teams.live.com", "Teams"),
    ("messenger.com", "Messenger"),
    ("instagram.com", "Instagram"),
    ("talk.kakao.com", "카카오톡"),
]

AI_AGENT_PID_MAP: list[tuple[str, str]] = [
    ("antigravity", "Antigravity"),
    ("claude", "Claude"),
    ("anthropic", "Claude"),
    ("chatgpt", "ChatGPT"),
    ("openai", "OpenAI"),
    ("codex", "Codex"),
    ("cursor", "Cursor"),
    ("windsurf", "Windsurf"),
    ("copilot", "Copilot"),
]


def parse_toast_xml(payload: bytes | str) -> tuple[list[str], str]:
    if not payload:
        return [], ""
    raw = payload.decode("utf-8", errors="ignore") if isinstance(payload, (bytes, bytearray)) else str(payload)
    texts: list[str] = []
    attrib = ""
    try:
        root = ET.fromstring(raw)
        for el in root.iter("text"):
            val = (el.text or "").strip()
            if not val:
                continue
            placement = (el.attrib.get("placement") or "").strip().lower()
            if placement == "attribution":
                if not attrib:
                    attrib = val
            else:
                texts.append(val)
    except Exception:
        pass
    return texts, attrib


def classify_toast(
    primary_id: str,
    display_name: str,
    texts: list[str],
    attrib: str,
    raw_xml: str,
) -> tuple[str, str, str | None] | None:
    pid_low = (primary_id or "").lower()
    disp = (display_name or "").strip()
    haystack = f"{pid_low} {disp} {attrib} {' '.join(texts)} {raw_xml}".lower()

    # Rule 1: Windows Phone Link (휴대폰과 연결 / CrossDevice)
    if "yourphone" in pid_low or "crossdevice" in pid_low:
        if ("yourphonedevicestatus" in pid_low or "yourphonesetup" in pid_low) and not texts:
            return None
        app_label = ""
        if disp and disp not in ("설정", "휴대폰과 연결"):
            app_label = disp
        else:
            for key, label in PHONE_APP_MAP:
                if key in pid_low:
                    app_label = label
                    break
        if not app_label:
            app_label = "휴대폰"
        return ("phone_link", f"📱 {app_label}", None)

    # Rule 2: Native PC Messengers
    for key, label in MESSENGER_PID_MAP:
        if key in pid_low:
            return ("messengers", f"💬 {label}", None)

    # Rule 2b: Browser Web-Messenger Toasts
    if any(b in pid_low for b in BROWSER_KEYS):
        for domain, label in WEB_MESSENGER_MAP:
            if domain in haystack:
                return ("messengers", f"💬 {label}", None)

    # Rule 3: AI Agent Persona Routing (match app identity or known browser AI domains — never unrelated body text!)
    app_identity = f"{pid_low} {disp} {attrib}".lower()
    is_browser = any(b in pid_low for b in BROWSER_KEYS)
    if is_browser:
        if any(d in haystack for d in ("claude.ai",)):
            return ("claude", "🟠 Claude Code", "claude")
        if any(d in haystack for d in ("chatgpt.com", "chat.openai.com", "platform.openai.com")):
            return ("codex", "🟢 Codex", "codex")
        if any(d in haystack for d in ("gemini.google.com", "aistudio.google.com")):
            return ("antigravity", "✨ Antigravity", "antigravity")

    if any(k in app_identity for k in ("claude", "anthropic", "클로드")):
        return ("claude", "🟠 Claude Code", "claude")
    if any(k in app_identity for k in ("codex", "openai", "chatgpt", "코덱스")):
        return ("codex", "🟢 Codex", "codex")
    is_ms_copilot_promo = ("microsoft.copilot" in pid_low or "windows.copilot" in pid_low)
    has_cursor_token = bool(re.search(r"(?:^|[^a-z0-9])cursor(?:$|[^a-z0-9])", app_identity))
    has_ag_token = any(k in app_identity for k in ("antigravity", "gemini", "windsurf", "안티그래비티"))
    has_ide_copilot = ("github.copilot" in app_identity or "copilot" in app_identity) and not is_ms_copilot_promo
    if has_ag_token or has_cursor_token or has_ide_copilot:
        return ("antigravity", "✨ Antigravity", "antigravity")

    return None


def _detect_toast_question(prefix_label: str, persona: str, texts: list[str]) -> dict[str, Any] | None:
    joined = " ".join(re.sub(r"\s+", " ", t).strip() for t in texts if t and t.strip()).strip()
    if not joined:
        return None
    q_re = re.compile(
        r"([?？]|할까요|드릴까요|좋을까요|원하시나요|진행할까요|계속할까요|선택해|알려\s*주세요|"
        r"\b(?:would you like|should i|do you want|needs?\s+(?:your\s+)?(?:approval|input|permission)|waiting for input)\b|"
        r"승인\s*필요|권한\s*요청|입력을\s*기다)",
        re.IGNORECASE,
    )
    if not q_re.search(joined):
        return None
    agent = re.sub(r"^[^\w가-힣]+", "", prefix_label).strip() or persona
    is_yesno = bool(re.search(r"(?:할까요|드릴까요|진행할까요|계속할까요|approval|permission|승인|권한)", joined, re.IGNORECASE))
    opts = ["네, 진행해주세요", "아니요, 수정할게요"] if is_yesno else []
    prompt = joined[:120].rstrip() + ("…" if len(joined) > 120 else "")
    return {
        "kind": "choice" if opts else "text",
        "agent": agent,
        "persona": persona,
        "badge": f"질문 · {agent}",
        "questions": [
            {
                "question": prompt,
                "options": opts,
                "multi_select": False,
                "allow_text": True,
            }
        ],
    }


def format_bubble_summary(prefix_label: str, texts: list[str], max_chars: int = 62) -> str:
    cleaned = [re.sub(r"\s+", " ", t).strip() for t in texts if t and t.strip()]
    if len(cleaned) >= 2:
        summary = f"{prefix_label} · {cleaned[0]}: {cleaned[1]}"
    elif len(cleaned) == 1:
        summary = f"{prefix_label} · {cleaned[0]}"
    else:
        summary = f"{prefix_label} · 새 알림이 도착했어요!"
    if len(summary) > max_chars:
        summary = summary[: max_chars - 1].rstrip() + "…"
    return summary


class WindowsNotificationWatcher:
    def __init__(
        self,
        on_notify: Callable[[dict[str, Any]], None],
        is_source_enabled: Callable[[str], bool],
        poll_interval: float = 1.2,
    ) -> None:
        self.on_notify = on_notify
        self.is_source_enabled = is_source_enabled
        self.poll_interval = poll_interval
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        local_app = os.environ.get("LOCALAPPDATA", "")
        self.wpn_dir = Path(local_app) / "Microsoft" / "Windows" / "Notifications" if local_app else Path("")
        self.wpn_db = self.wpn_dir / "wpndatabase.db"
        self.wpn_wal = self.wpn_dir / "wpndatabase.db-wal"

        self._last_sig: tuple[int, int, int] | None = None
        self.last_order: int = 0
        self._db_initialized = False

        self.seen_kakao_hwnds: set[int] = set()
        self._kakao_initialized = False
        self.last_kakao_ts: float = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="WinNotifWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        # Initial seed so existing old notifications/popups never replay on startup
        self._poll_wpn_db(seed_only=True)
        self._poll_kakaotalk_popup(seed_only=True)

        while not self._stop_event.is_set():
            try:
                self._poll_wpn_db(seed_only=False)
            except Exception:
                pass
            try:
                if self.is_source_enabled("messengers"):
                    self._poll_kakaotalk_popup(seed_only=False)
            except Exception:
                pass
            self._stop_event.wait(self.poll_interval)

    def _wpn_signature(self) -> tuple[int, int, int] | None:
        if not self.wpn_db.exists():
            return None
        try:
            db_m = self.wpn_db.stat().st_mtime_ns
            wal_m = self.wpn_wal.stat().st_mtime_ns if self.wpn_wal.exists() else 0
            wal_sz = self.wpn_wal.stat().st_size if self.wpn_wal.exists() else 0
            return (db_m, wal_m, wal_sz)
        except Exception:
            return None

    def _copy_wpn_snapshot(self) -> tuple[Path, Path] | None:
        if not self.wpn_db.exists():
            return None
        tmp = Path(tempfile.mkdtemp(prefix="ag_wpn_"))
        try:
            shutil.copy2(self.wpn_db, tmp / "wpndatabase.db")
            if self.wpn_wal.exists():
                shutil.copy2(self.wpn_wal, tmp / "wpndatabase.db-wal")
            return tmp, tmp / "wpndatabase.db"
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            return None

    def _poll_wpn_db(self, seed_only: bool) -> None:
        sig = self._wpn_signature()
        if sig is None:
            return
        if self._db_initialized and sig == self._last_sig:
            return

        snap = self._copy_wpn_snapshot()
        if snap is None:
            return
        tmp_dir, db_copy = snap
        con: sqlite3.Connection | None = None
        try:
            con = sqlite3.connect(str(db_copy), timeout=2.0)
            cur = con.cursor()
            if not self._db_initialized or seed_only:
                row = cur.execute("SELECT COALESCE(MAX([Order]), 0) FROM Notification").fetchone()
                self.last_order = int(row[0] or 0) if row else 0
                self._db_initialized = True
                self._last_sig = sig
                return

            rows = cur.execute(
                """
                SELECT n.[Order], nh.PrimaryId, ha.AssetValue, n.Payload
                FROM Notification n
                LEFT JOIN NotificationHandler nh ON n.HandlerId = nh.RecordId
                LEFT JOIN HandlerAssets ha ON ha.HandlerId = nh.RecordId AND ha.AssetKey = 'DisplayName'
                WHERE n.Type = 'toast' AND n.[Order] > ?
                ORDER BY n.[Order] ASC
                """,
                (self.last_order,),
            ).fetchall()

            self._last_sig = sig
            matched: list[tuple[str, str, str | None, str, list[str]]] = []
            for order_val, primary_id, display_name, payload in rows:
                try:
                    self.last_order = max(self.last_order, int(order_val))
                except Exception:
                    pass
                raw_xml = (
                    payload.decode("utf-8", errors="ignore")
                    if isinstance(payload, (bytes, bytearray))
                    else str(payload or "")
                )
                texts, attrib = parse_toast_xml(raw_xml)
                classified = classify_toast(
                    str(primary_id or ""),
                    str(display_name or ""),
                    texts,
                    attrib,
                    raw_xml,
                )
                if not classified:
                    continue
                category, prefix_label, persona = classified
                if not self.is_source_enabled(category):
                    continue
                matched.append((category, prefix_label, persona, str(primary_id or ""), texts))

            if matched:
                category, prefix_label, persona, app_id, texts = matched[-1]
                extra_cnt = len(matched) - 1
                suffix = f" (외 {extra_cnt}건)" if extra_cnt > 0 else ""
                summary = format_bubble_summary(prefix_label, texts, max_chars=max(24, 62 - len(suffix)))
                if suffix:
                    summary = f"{summary}{suffix}"
                mood = "explain" if persona is not None else "happy"
                notify_obj: dict[str, Any] = {
                    "source": category,
                    "persona": persona,
                    "via": "toast",
                    "app_id": app_id,
                    "mood": mood,
                    "summary": summary,
                }
                if persona is not None:
                    q_spec = _detect_toast_question(prefix_label, persona, texts)
                    if q_spec is not None:
                        notify_obj["question"] = q_spec
                self.on_notify(notify_obj)
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def _poll_kakaotalk_popup(self, seed_only: bool) -> None:
        if os.name != "nt":
            return
        user32 = ctypes.windll.user32
        get_class_name = user32.GetClassNameW
        get_class_name.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        get_class_name.restype = ctypes.c_int
        get_window_rect = user32.GetWindowRect
        get_window_rect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        get_window_rect.restype = wintypes.BOOL
        get_window_text = user32.GetWindowTextW
        get_window_text.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        get_window_text.restype = ctypes.c_int
        is_window_visible = user32.IsWindowVisible
        is_window_visible.argtypes = [wintypes.HWND]
        is_window_visible.restype = wintypes.BOOL
        get_ex_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        get_ex_style.argtypes = [wintypes.HWND, ctypes.c_int]
        get_ex_style.restype = ctypes.c_ssize_t

        main_rects: list[tuple[int, int, int, int]] = []
        candidates: list[tuple[int, int, int, int, int]] = []

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd: int, _lparam: int) -> bool:
            cls_buf = ctypes.create_unicode_buffer(128)
            get_class_name(hwnd, cls_buf, 128)
            cname = cls_buf.value
            if cname not in ("EVA_Window_Dblclk", "EVA_Window"):
                return True
            rc = wintypes.RECT()
            if not get_window_rect(hwnd, ctypes.byref(rc)):
                return True
            w = rc.right - rc.left
            h = rc.bottom - rc.top
            if w <= 0 or h <= 0:
                return True

            title_buf = ctypes.create_unicode_buffer(128)
            get_window_text(hwnd, title_buf, 128)
            title = title_buf.value
            ex_style = int(get_ex_style(hwnd, -20)) & 0xFFFFFFFF

            if title == "카카오톡" or (ex_style & 0x00040000) != 0:
                main_rects.append((rc.left, rc.top, rc.right, rc.bottom))
                return True

            is_vis = bool(is_window_visible(hwnd))
            is_topmost = (ex_style & 0x00000008) != 0
            if is_vis and is_topmost and (180 <= w <= 460) and (55 <= h <= 220):
                candidates.append((int(hwnd) & 0xFFFFFFFFFFFFFFFF, rc.left, rc.top, rc.right, rc.bottom))
            return True

        enum_windows = user32.EnumWindows
        enum_windows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
        enum_windows.restype = wintypes.BOOL
        enum_windows(WNDENUMPROC(enum_cb), 0)

        active_hwnds: set[int] = set()
        for hwnd, l, t, r, b in candidates:
            cx = (l + r) // 2
            cy = (t + b) // 2
            inside_main = any(ml <= cx <= mr and mt <= cy <= mb for ml, mt, mr, mb in main_rects)
            if not inside_main:
                active_hwnds.add(hwnd)

        if not self._kakao_initialized or seed_only:
            self.seen_kakao_hwnds = active_hwnds
            self._kakao_initialized = True
            return

        new_hwnds = active_hwnds - self.seen_kakao_hwnds
        self.seen_kakao_hwnds = active_hwnds
        if new_hwnds and (time.monotonic() - self.last_kakao_ts > 3.5):
            self.last_kakao_ts = time.monotonic()
            self.on_notify(
                {
                    "source": "messengers",
                    "via": "kakaotalk_popup",
                    "app_id": "KakaoTalk.Popup",
                    "mood": "happy",
                    "summary": "💬 카카오톡 · 새 메시지가 도착했어요!",
                }
            )
