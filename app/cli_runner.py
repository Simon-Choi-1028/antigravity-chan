"""
Lightweight stdlib-only CLI dispatcher for Antigravity-chan / Fubuki Notification Hub.

Runs BEFORE importing PySide6 so CLI commands complete in < 40ms:
- `--notify "배포 완료!" [--title "빌드"] [--app "CI"] [--mood happy|explain|panic] [--priority]`
- `--run [--label "웹 빌드"] -- npm run build` (runs any command, measures duration, notifies pass/fail)
- `--timer 10m [--label "홍차"]` or `--timer cancel`
- `--dnd on|off|30m|1h`
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any


def _ensure_safe_stdio() -> None:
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

from notification_hub import parse_duration_spec

CLI_TRIGGER_FLAGS = ("--notify", "--run", "--timer", "--dnd")
DAEMON_BASE = "http://127.0.0.1:47821"


def format_elapsed(sec: float) -> str:
    if sec < 60.0:
        return f"{sec:.1f}초"
    m = int(sec // 60)
    s = int(round(sec % 60))
    if m < 60:
        return f"{m}분 {s}초"
    h = m // 60
    rm = m % 60
    return f"{h}시간 {rm}분"


def is_daemon_alive(base_url: str = DAEMON_BASE) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url}/health", timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def ensure_daemon_running(root_dir: Path, base_url: str = DAEMON_BASE) -> bool:
    if is_daemon_alive(base_url):
        return True
    is_frozen = getattr(sys, "frozen", False)
    creation_flags = (0x00000008 | 0x08000000) if sys.platform == "win32" else 0
    try:
        if is_frozen:
            subprocess.Popen(
                [sys.executable],
                cwd=str(Path(sys.executable).parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
                close_fds=True,
            )
        else:
            launch_vbs = root_dir / "launch_daemon_silent.vbs"
            if sys.platform == "win32" and launch_vbs.exists():
                subprocess.Popen(
                    ["wscript.exe", "//B", str(launch_vbs)],
                    cwd=str(root_dir),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
            else:
                venv_pyw = root_dir / ".venv" / "Scripts" / "pythonw.exe"
                venv_py = root_dir / ".venv" / "Scripts" / "python.exe"
                exe = venv_pyw if venv_pyw.exists() else (venv_py if venv_py.exists() else Path(sys.executable))
                subprocess.Popen(
                    [str(exe), str(root_dir / "app" / "mascot_app.py")],
                    cwd=str(root_dir),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creation_flags,
                    close_fds=True,
                )
    except Exception:
        return False

    for _ in range(30):
        time.sleep(0.15)
        if is_daemon_alive(base_url):
            return True
    return False


def post_json(path: str, payload: dict[str, Any], base_url: str = DAEMON_BASE) -> dict[str, Any]:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=raw,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=3.0) as resp:
        body = resp.read().decode("utf-8", errors="ignore")
        return json.loads(body) if body.strip() else {"ok": True}


def _safe_print_json(obj: dict[str, Any]) -> None:
    if sys.stdout is None:
        return
    txt = json.dumps(obj, ensure_ascii=False)
    try:
        sys.stdout.write(txt + "\n")
        sys.stdout.flush()
    except UnicodeEncodeError:
        sys.stdout.write(json.dumps(obj, ensure_ascii=True) + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def run_cli(argv: list[str], *, root_dir: Path, base_url: str = DAEMON_BASE, auto_spawn: bool = True) -> int:
    _ensure_safe_stdio()
    # Split `--run ... -- <cmd...>` cleanly before argparse eats child flags
    run_cmd: list[str] = []
    parse_args = list(argv)
    if "--run" in parse_args:
        r_idx = parse_args.index("--run")
        if "--" in parse_args[r_idx + 1:]:
            sep_idx = parse_args.index("--", r_idx + 1)
            run_cmd = parse_args[sep_idx + 1:]
            parse_args = parse_args[:sep_idx]
        else:
            # Everything after `--run` that isn't `--label` / `--app` is treated as the command
            tail = parse_args[r_idx + 1:]
            parse_args = parse_args[:r_idx + 1]
            i = 0
            while i < len(tail):
                if tail[i] in ("--label", "--app", "--title") and (i + 1) < len(tail):
                    parse_args.extend([tail[i], tail[i + 1]])
                    i += 2
                else:
                    run_cmd = tail[i:]
                    break

    p = argparse.ArgumentParser(prog="Antigravity-chan", description="Fubuki Windows Notification Hub CLI")
    p.add_argument("--notify", nargs="?", const="", default=None, help="Send an immediate desktop notification")
    p.add_argument("--run", action="store_true", help="Run a command and notify on completion or failure")
    p.add_argument("--timer", default=None, help="Start or cancel a countdown timer (e.g. 10m, 90s, 25:00, cancel)")
    p.add_argument("--dnd", default=None, help="Set Do-Not-Disturb mode (on, off, 30m, 1h, 2h)")
    p.add_argument("--title", default=None, help="Notification title")
    p.add_argument("--summary", default=None, help="Notification body summary")
    p.add_argument("--label", default=None, help="Timer or watched command label")
    p.add_argument("--app", default=None, help="Source app/category display name")
    p.add_argument("--mood", default=None, choices=["happy", "explain", "panic"], help="Mascot reaction mood")
    p.add_argument("--priority", action="store_true", help="Bypass Do-Not-Disturb mode")
    args = p.parse_args(parse_args)

    if args.run:
        if not run_cmd:
            print("[ERROR] 실행할 명령어를 지정해 주세요. 예: --run -- npm run build", file=sys.stderr)
            return 2
        cmd_display = args.label or args.app or " ".join(run_cmd[:3])
        t0 = time.monotonic()
        use_shell = (sys.platform == "win32" and len(run_cmd) == 1)
        try:
            proc = subprocess.run(run_cmd[0] if use_shell else run_cmd, shell=use_shell)
            rc = int(proc.returncode)
        except FileNotFoundError as exc:
            print(f"[ERROR] 명령을 찾을 수 없습니다: {exc}", file=sys.stderr)
            rc = 127
        elapsed_str = format_elapsed(time.monotonic() - t0)
        if auto_spawn:
            ensure_daemon_running(root_dir, base_url=base_url)
        try:
            if rc == 0:
                post_json(
                    "/notify",
                    {
                        "source": "cli_webhook",
                        "source_label": "명령 완료",
                        "app_name": cmd_display,
                        "app_id": "CLI.Run",
                        "title_text": cmd_display,
                        "mood": args.mood or "happy",
                        "priority": bool(args.priority),
                        "summary": f"{cmd_display} 완료 ({elapsed_str})",
                    },
                    base_url=base_url,
                )
            else:
                post_json(
                    "/notify",
                    {
                        "source": "cli_webhook",
                        "source_label": "명령 실패",
                        "app_name": cmd_display,
                        "app_id": "CLI.Run",
                        "title_text": cmd_display,
                        "mood": args.mood or "panic",
                        "priority": True,
                        "summary": f"{cmd_display} 실패 · 코드 {rc} ({elapsed_str})",
                    },
                    base_url=base_url,
                )
        except Exception:
            pass
        return rc

    if auto_spawn and not ensure_daemon_running(root_dir, base_url=base_url):
        print("[ERROR] 알림 데몬을 시작할 수 없습니다.", file=sys.stderr)
        return 1

    if args.dnd is not None:
        val = str(args.dnd).strip().lower()
        if val in ("off", "0", "false"):
            patch = {"dnd_enabled": False, "dnd_until_epoch": 0.0}
        elif val in ("on", "1", "true"):
            patch = {"dnd_enabled": True, "dnd_until_epoch": 0.0}
        else:
            sec = parse_duration_spec(val)
            patch = {"dnd_enabled": True, "dnd_until_epoch": time.time() + sec}
        res = post_json("/api/settings", patch, base_url=base_url)
        _safe_print_json(res)
        return 0

    if args.timer is not None:
        spec = str(args.timer).strip().lower()
        if spec in ("cancel", "stop", "off"):
            res = post_json("/api/timers", {"action": "cancel_timer"}, base_url=base_url)
        else:
            sec = parse_duration_spec(spec)
            lbl = args.label or args.title or f"타이머 ({format_elapsed(sec)})"
            res = post_json("/api/timers", {"action": "start_timer", "seconds": sec, "label": lbl}, base_url=base_url)
        _safe_print_json(res)
        return 0

    if args.notify is not None:
        msg = (args.notify or args.summary or args.title or "새 알림이 도착했어요!").strip()
        app_lbl = (args.app or args.label or "CLI 알림").strip()
        res = post_json(
            "/notify",
            {
                "source": "cli_webhook",
                "source_label": app_lbl,
                "app_name": app_lbl,
                "app_id": "CLI.Notify",
                "title_text": (args.title or app_lbl).strip(),
                "mood": args.mood or "happy",
                "priority": bool(args.priority),
                "summary": msg,
            },
            base_url=base_url,
        )
        _safe_print_json(res)
        return 0

    return 0
