"""
CLI helper to trigger Antigravity-chan, run a multi-style showcase, or toggle notification sources.

Examples:
  python tools/trigger_test.py --summary "빌드 완료! 에러 0건!"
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
LAUNCH_VBS = ROOT / "launch_daemon_silent.vbs"
SETTINGS_PATH = ROOT / "settings.json"
DAEMON_BASE = "http://127.0.0.1:47821"
SOURCE_KEYS = ("antigravity", "codex", "claude", "messengers", "phone_link")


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
    p = argparse.ArgumentParser(description="Trigger Antigravity-chan desktop mascot & toggle notification sources")
    p.add_argument(
        "--model",
        default=None,
        help="Model ID (antigravity-3d, codex-3d, claude-3d, antigravity-a/b, codex-a/b, claude-a/b, hisui-tenya, fubuki-live2d, fubuki-glasses-live2d, fubuki-kurokami-live2d)",
    )
    p.add_argument(
        "--motion",
        default=None,
        help="Motion key (taskbar_eye_peek, taskbar_bust_lean, window_top_peek, taskbar_walk, edge_peek_right, edge_peek_left, edge_hang_top)",
    )
    p.add_argument("--framing", default=None, choices=["bust", "full"], help="One-shot framing override (bust or full)")
    p.add_argument("--set-framing", default=None, choices=["bust", "full"], help="Persist default framing_mode (bust or full)")
    p.add_argument("--mood", default="happy", choices=["happy", "explain", "panic"])
    p.add_argument("--persona", default=None, choices=["antigravity", "codex", "claude"], help="Route notification by AI agent persona")
    p.add_argument("--source", default="manual", choices=["manual", "ai_agents", "antigravity", "codex", "claude", "messengers", "phone_link"], help="Notification source category for gating tests")
    p.add_argument("--title", default=None, help="Custom greeting line")
    p.add_argument("--summary", default="테스트 작업이 성공적으로 완료되었어요! ✨")
    p.add_argument("--duration", type=int, default=12000, help="Duration in ms (0 = manual close)")
    p.add_argument("--showcase", action="store_true", help="Cycle through active 3D cartoon walk, 2D rigged peek, and Fubuki Live2D models")
    p.add_argument("--status", action="store_true", help="Print current notification source settings")
    p.add_argument("--enable", choices=[*SOURCE_KEYS, "ai_agents", "all"], default=None, help="Enable a notification source")
    p.add_argument("--disable", choices=[*SOURCE_KEYS, "ai_agents", "all"], default=None, help="Disable a notification source")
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

    if args.enable or args.disable:
        patch: dict[str, bool] = {}
        if args.enable:
            targets = SOURCE_KEYS if args.enable == "all" else (("antigravity", "codex", "claude") if args.enable == "ai_agents" else (args.enable,))
            for k in targets:
                patch[k] = True
        if args.disable:
            targets = SOURCE_KEYS if args.disable == "all" else (("antigravity", "codex", "claude") if args.disable == "ai_agents" else (args.disable,))
            for k in targets:
                patch[k] = False
        try:
            res = _http_json("/api/settings", "POST", {"sources": patch})
            print(json.dumps(res, ensure_ascii=False, indent=2))
        except Exception:
            res = _update_local_settings(patch)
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

    if args.showcase:
        demos = [
            ("antigravity-3d", "taskbar_walk", "happy", "full", "안티그래비티-쨩 3D 카툰 산책! ✨"),
            ("codex-3d", "taskbar_walk", "explain", "full", "코덱스-쨩 3D 카툰 산책! 🟢"),
            ("claude-3d", "taskbar_walk", "explain", "full", "클로드코드-쨩 3D 카툰 산책! ✳"),
            ("antigravity-a", "taskbar_eye_peek", "happy", "full", "안티그래비티-쨩 손만 빼꼼! ✨"),
            ("codex-a", "window_top_peek", "explain", "full", "코덱스-쨩 창 상단 빼꼼! 🟢"),
            ("claude-a", "edge_peek_right", "explain", "full", "클로드코드-쨩 우측 베젤 빼꼼! ✳"),
            ("hisui-tenya", "taskbar_bust_lean", "happy", "full", "히스이 텐야 작업표시줄 빼꼼! 🐉"),
            ("fubuki-live2d", "taskbar_eye_peek", "happy", "bust", "콘콘키츠네~! 후부키 빼꼼! 🌽"),
            ("fubuki-glasses-live2d", "edge_peek_left", "happy", "bust", "만능 안경 후부키! 👓"),
            ("fubuki-kurokami-live2d", "edge_hang_top", "explain", "bust", "쿠로카미 반중력 빼꼼! 🖤"),
        ]
        for mid, mot, mood, frm, text in demos:
            send({"model_id": mid, "motion": mot, "mood": mood, "framing_mode": frm, "summary": text, "duration_ms": 5500, "force": True})
            time.sleep(6.0)
    else:
        payload = {"mood": args.mood, "summary": args.summary, "duration_ms": args.duration}
        if args.source != "manual":
            payload["source"] = args.source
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
