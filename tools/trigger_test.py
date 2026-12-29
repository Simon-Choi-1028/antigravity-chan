"""
CLI helper to trigger Antigravity-chan Notification Hub, run a multi-style showcase,
toggle notification categories, set DND, or start timers.

Examples:
  python tools/trigger_test.py --summary "빌드 완료! 에러 0건!" --app "빌드 스크립트"
  python tools/trigger_test.py --timer 10m --title "휴식 타이머"
  python tools/trigger_test.py --dnd 30m
  python tools/trigger_test.py --status
  python tools/trigger_test.py --disable phone_link
  python tools/trigger_test.py --enable all
  python tools/trigger_test.py --showcase
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from notification_hub import DEFAULT_HUB_SOURCES, parse_duration_spec

LAUNCH_VBS = ROOT / "launch_daemon_silent.vbs"
SETTINGS_PATH = ROOT / "settings.json"
DAEMON_BASE = "http://127.0.0.1:47821"
SOURCE_KEYS = tuple(DEFAULT_HUB_SOURCES.keys())


def ensure_daemon() -> bool:
    try:
        with urllib.request.urlopen(f"{DAEMON_BASE}/health", timeout=0.6) as r:
            if r.status == 200:
                return True
    except Exception:
        pass
    if LAUNCH_VBS.exists():
        subprocess.Popen(
            ["wscript.exe", "//B", str(LAUNCH_VBS)],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    else:
        pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
        exe = pythonw if pythonw.exists() else Path(sys.executable)
        subprocess.Popen(
            [str(exe), str(ROOT / "app" / "mascot_app.py")],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x00000008 | 0x08000000,
        )
    for _ in range(30):
        time.sleep(0.2)
        try:
            with urllib.request.urlopen(f"{DAEMON_BASE}/health", timeout=0.6) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
    return False


def _http_json(path: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json; charset=utf-8"} if data is not None else {}
    req = urllib.request.Request(f"{DAEMON_BASE}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=3.0) as r:
        return json.loads(r.read().decode("utf-8"))


def _read_local_settings() -> dict:
    data: dict = {}
    if SETTINGS_PATH.exists():
        try:
            loaded = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    sources = {k: True for k in SOURCE_KEYS}
    if isinstance(data.get("sources"), dict):
        for k, v in data["sources"].items():
            if k in SOURCE_KEYS:
                sources[k] = bool(v)
    data["sources"] = sources
    return data


def _update_local_settings(sources_patch: dict[str, bool]) -> dict:
    data = _read_local_settings()
    data["sources"].update(sources_patch)
    SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def send(payload: dict) -> None:
    print(json.dumps(_http_json("/notify", "POST", payload), ensure_ascii=False))


def main() -> None:
    p = argparse.ArgumentParser(description="Trigger Antigravity-chan Notification Hub & configure sources/DND/timers")
    p.add_argument(
        "--model",
        default=None,
        help="Model ID (fubuki-live2d, fubuki-glasses-live2d, fubuki-kurokami-live2d)",
    )
    p.add_argument(
        "--motion",
        default=None,
        help="Motion key (taskbar_bust_lean, taskbar_eye_peek, window_top_peek, edge_peek_right, edge_peek_left, edge_hang_top)",
    )
    p.add_argument("--framing", default=None, choices=["bust", "full"], help="One-shot framing override (bust or full)")
    p.add_argument("--set-framing", default=None, choices=["bust", "full"], help="Persist default framing_mode (bust or full)")
    p.add_argument("--mood", default="happy", choices=["happy", "explain", "panic"])
    p.add_argument("--persona", default=None, choices=["antigravity", "codex", "claude"], help="Route notification by AI agent persona")
    p.add_argument("--source", default="manual", choices=["manual", *SOURCE_KEYS], help="Notification source category")
    p.add_argument("--app", dest="app_name", default=None, help="Display app/source label shown in the Fluent toast header")
    p.add_argument("--title", default=None, help="Custom greeting line / timer label")
    p.add_argument("--summary", default="알림 허브 테스트 메시지입니다.")
    p.add_argument("--duration", type=int, default=12000, help="Duration in ms (0 = manual close)")
    p.add_argument("--timer", default=None, help="Start a countdown timer (e.g. 10m, 90s, 1h30m, 25:00)")
    p.add_argument("--dnd", default=None, help="Set Do-Not-Disturb mode (on, off, 30m, 1h, ...)")
    p.add_argument("--showcase", action="store_true", help="Cycle through all 3 Fubuki Live2D variants across all 6 peek/lean motions")
    p.add_argument("--status", action="store_true", help="Print current notification hub settings")
    p.add_argument("--enable", choices=[*SOURCE_KEYS, "all"], default=None, help="Enable a notification source")
    p.add_argument("--disable", choices=[*SOURCE_KEYS, "all"], default=None, help="Disable a notification source")
    args = p.parse_args()

    if args.set_framing:
        try:
            res = _http_json("/api/settings", "POST", {"framing_mode": args.set_framing})
            print(json.dumps(res, ensure_ascii=False, indent=2))
        except Exception:
            data = _update_local_settings({})
            data["framing_mode"] = args.set_framing
            SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"ok": True, "offline": True, "framing_mode": args.set_framing}, ensure_ascii=False, indent=2))
        return

    if args.dnd is not None:
        raw_dnd = str(args.dnd).strip().lower()
        if raw_dnd in ("off", "0", "false", "disable"):
            patch = {"dnd_enabled": False, "dnd_until_epoch": 0.0}
        elif raw_dnd in ("on", "true", "enable"):
            patch = {"dnd_enabled": True, "dnd_until_epoch": 0.0}
        else:
            secs = parse_duration_spec(raw_dnd)
            patch = {"dnd_enabled": True, "dnd_until_epoch": time.time() + secs}
        try:
            res = _http_json("/api/settings", "POST", patch)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        except Exception:
            data = _read_local_settings()
            data.update(patch)
            SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({"ok": True, "offline": True, **patch}, ensure_ascii=False, indent=2))
        return

    if args.enable or args.disable:
        patch_src: dict[str, bool] = {}
        if args.enable:
            targets = SOURCE_KEYS if args.enable == "all" else (("ai_agents", "antigravity", "codex", "claude") if args.enable == "ai_agents" else (args.enable,))
            for k in targets:
                patch_src[k] = True
        if args.disable:
            targets = SOURCE_KEYS if args.disable == "all" else (("ai_agents", "antigravity", "codex", "claude") if args.disable == "ai_agents" else (args.disable,))
            for k in targets:
                patch_src[k] = False
        try:
            res = _http_json("/api/settings", "POST", {"sources": patch_src})
            print(json.dumps(res, ensure_ascii=False, indent=2))
        except Exception:
            res = _update_local_settings(patch_src)
            print(json.dumps({"ok": True, "offline": True, "sources": res["sources"]}, ensure_ascii=False, indent=2))
        return

    if args.status:
        try:
            res = _http_json("/api/settings", "GET")
            print(json.dumps(res, ensure_ascii=False, indent=2))
        except Exception:
            data = _read_local_settings()
            print(json.dumps({"offline": True, "sources": data["sources"]}, ensure_ascii=False, indent=2))
        return

    if not ensure_daemon():
        print("[ERROR] Could not start Antigravity-chan daemon.")
        sys.exit(1)

    if args.timer:
        secs = parse_duration_spec(args.timer)
        res = _http_json("/api/timers", "POST", {"action": "start_timer", "seconds": secs, "label": args.title or "타이머"})
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    if args.showcase:
        demos = [
            ("fubuki-live2d", "taskbar_bust_lean", "happy", "bust", "콘콘키츠네~! 작업표시줄 기대기! 🌽"),
            ("fubuki-live2d", "taskbar_eye_peek", "happy", "bust", "여~기~야~! 손만 빼꼼! 🦊"),
            ("fubuki-glasses-live2d", "window_top_peek", "explain", "bust", "안경은 만능! 창 상단 빼꼼! 👓"),
            ("fubuki-glasses-live2d", "edge_peek_left", "explain", "bust", "왼쪽 베젤에서 브리핑해요! 👓"),
            ("fubuki-kurokami-live2d", "edge_peek_right", "happy", "bust", "흥, 오른쪽 베젤에서 지켜보고 있다고. 🖤"),
            ("fubuki-kurokami-live2d", "edge_hang_top", "panic", "bust", "칫… 반중력 빼꼼이잖아! ⚡"),
        ]
        for mid, mot, mood, frm, text in demos:
            send({"model_id": mid, "motion": mot, "mood": mood, "framing_mode": frm, "source_label": "쇼케이스", "summary": text, "duration_ms": 5500, "force": True})
            time.sleep(6.0)
    else:
        payload: dict = {"mood": args.mood, "summary": args.summary, "duration_ms": args.duration}
        if args.source != "manual":
            payload["source"] = args.source
        if args.app_name:
            payload["app_name"] = args.app_name
            payload["source_label"] = args.app_name
        if args.persona:
            payload["persona"] = args.persona
        if args.model:
            payload["model_id"] = args.model
        if args.motion:
            payload["motion"] = args.motion
        if args.framing:
            payload["framing_mode"] = args.framing
        if args.title:
            payload["title"] = args.title
        send(payload)


if __name__ == "__main__":
    main()
