"""
CLI helper to trigger Antigravity-chan manually or run a multi-style showcase!

Examples:
  python tools/trigger_test.py --summary "빌드 완료! 에러 0건!"
  python tools/trigger_test.py --model gekkiga-manga --motion dramatic_slam --summary "작업 완료됐다!!"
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
DAEMON_BASE = "http://127.0.0.1:47821"


def ensure_daemon() -> bool:
    try:
        with urllib.request.urlopen(f"{DAEMON_BASE}/health", timeout=0.6) as r:
            if r.status == 200:
                return True
    except Exception:
        pass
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


def send(payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{DAEMON_BASE}/notify",
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=3.0) as r:
        print(r.read().decode("utf-8"))


def main() -> None:
    p = argparse.ArgumentParser(description="Trigger Antigravity-chan desktop mascot")
    p.add_argument("--model", default=None, help="Model ID (anime-rig2d, pixel-rig2d, anime-2d, chibi-3d, cyber-3d, pixel-retro, gekkiga-manga)")
    p.add_argument("--motion", default=None, help="Motion key (taskbar_climb, taskbar_pop, edge_peek_left, edge_peek_right, corner_bottom_right, corner_bottom_left, edge_hang_top, corner_dramatic_slam)")
    p.add_argument("--mood", default="happy", choices=["happy", "explain", "panic"])
    p.add_argument("--title", default=None, help="Custom greeting line")
    p.add_argument("--summary", default="테스트 작업이 성공적으로 완료되었어요! 클릭하면 관절 모션이 바뀌고, ↻ 버튼으로 스타일을 바로 전환할 수 있어요 ✨")
    p.add_argument("--duration", type=int, default=12000, help="Duration in ms (0 = manual close)")
    p.add_argument("--showcase", action="store_true", help="Cycle through rigged 2D, 3D, pixel, and gekkiga styles with edge/taskbar motions")
    args = p.parse_args()

    if not ensure_daemon():
        print("[ERROR] Could not start Antigravity-chan daemon.")
        sys.exit(1)

    if args.showcase:
        demos = [
            ("anime-rig2d", "taskbar_climb", "explain", "1/5 [2D 관절 리깅] 작업표시줄을 잡고 빼꼼→올라오기! 18관절 + 스프링 물리 + 깜빡임/립싱크 적용 ✨"),
            ("chibi-3d", "edge_peek_right", "happy", "2/5 [3D 치비] 오른쪽 화면 끝에서 빼꼼! Blender 5.1 리깅 8종 클립과 오버래핑 액션!"),
            ("cyber-3d", "corner_bottom_right", "happy", "3/5 [3D 사이버] 오른쪽 아래 모서리 등장! 궤도 링·홀로그램 날개 실시간 3D 애니메이션!"),
            ("pixel-rig2d", "edge_peek_left", "explain", "4/5 [픽셀 관절 리깅] 왼쪽 화면 끝에서 빼꼼! 16비트 도트도 18관절로 팔·머리·머리카락이 따로 움직여요!"),
            ("gekkiga-manga", "corner_dramatic_slam", "happy", "5/5 [극화체] 모서리 두둥!! 네가 명한 모든 작업이 완벽하게 완료됐다!! 지금 당장 확인하라!!"),
        ]
        for mid, mot, mood, text in demos:
            send({"model_id": mid, "motion": mot, "mood": mood, "summary": text, "duration_ms": 5500})
            time.sleep(6.0)
    else:
        payload = {"mood": args.mood, "summary": args.summary, "duration_ms": args.duration}
        if args.model:
            payload["model_id"] = args.model
        if args.motion:
            payload["motion"] = args.motion
        if args.title:
            payload["title"] = args.title
        send(payload)


if __name__ == "__main__":
    main()
