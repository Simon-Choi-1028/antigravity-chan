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
    (".line", "LINE"),
    ("whatsapp", "WhatsApp"),
    ("signal", "Signal"),
    ("mattermost", "Mattermost"),
    ("zulip", "Zulip"),
    ("skype", "Skype"),
    ("wechat", "WeChat"),
    ("nateon", "네이트온"),
]

BROWSER_KEYS = ("chrome", "msedge", "microsoftedge", "brave", "firefox", "whale", "vivaldi")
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

    # Rule 3: AI Agent Persona Routing (Claude Code -> claude, Codex/OpenAI -> codex, Antigravity/others -> antigravity)
    if any(k in haystack for k in ("claude", "anthropic", "클로드")):
        return ("claude", "🟠 Claude Code", "claude")
    if any(k in haystack for k in ("codex", "openai", "chatgpt", "코덱스")):
        return ("codex", "🟢 Codex", "codex")
    if any(k in haystack for k in ("antigravity", "gemini", "cursor", "windsurf", "copilot", "안티그래비티")):
        return ("antigravity", "✨ Antigravity", "antigravity")

    return None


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
                summary = format_bubble_summary(prefix_label, texts)
                mood = "explain" if persona is not None else "happy"
                self.on_notify(
                    {
                        "source": category,
                        "persona": persona,
                        "via": "toast",
                        "app_id": str(primary_id or ""),
                        "mood": mood,
                        "summary": summary,
                    }
                )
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
        main_rects: list[tuple[int, int, int, int]] = []
        candidates: list[tuple[int, int, int, int, int]] = []

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd: int, _lparam: int) -> bool:
            cls_buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, cls_buf, 128)
            cname = cls_buf.value
            if cname not in ("EVA_Window_Dblclk", "EVA_Window"):
                return True
            rc = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
                return True
            w = rc.right - rc.left
            h = rc.bottom - rc.top
            if w <= 0 or h <= 0:
                return True

            title_buf = ctypes.create_unicode_buffer(128)
            user32.GetWindowTextW(hwnd, title_buf, 128)
            title = title_buf.value
            ex_style = user32.GetWindowLongW(hwnd, -20) & 0xFFFFFFFF

            if title == "카카오톡" or (ex_style & 0x00040000) != 0:
                main_rects.append((rc.left, rc.top, rc.right, rc.bottom))
                return True

            is_vis = bool(user32.IsWindowVisible(hwnd))
            is_topmost = (ex_style & 0x00000008) != 0
            if is_vis and is_topmost and (180 <= w <= 460) and (55 <= h <= 220):
                candidates.append((int(hwnd), rc.left, rc.top, rc.right, rc.bottom))
            return True

        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)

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
