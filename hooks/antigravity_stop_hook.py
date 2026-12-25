"""
Antigravity Global Stop Hook -> Antigravity-chan Desktop Mascot Bridge.

Reads Antigravity Stop hook JSON payload from stdin, extracts a clean summary
of the just-completed task from transcript.jsonl, ensures the Antigravity-chan
desktop overlay daemon is running, and triggers a cute random pop-in notification!

Always prints `{}` on stdout and exits 0 so it never blocks Antigravity.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_SCRIPT = ROOT_DIR / "app" / "mascot_app.py"
VENV_PYTHONW = ROOT_DIR / ".venv" / "Scripts" / "pythonw.exe"
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
LOG_PATH = ROOT_DIR / "hooks" / "last_hook.log"
DAEMON_BASE = "http://127.0.0.1:47821"


def log_debug(msg: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def is_daemon_alive() -> bool:
    try:
        with urllib.request.urlopen(f"{DAEMON_BASE}/health", timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def ensure_daemon_running() -> bool:
    if is_daemon_alive():
        return True
    exe = VENV_PYTHONW if VENV_PYTHONW.exists() else (VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable))
    creation_flags = 0x00000008 | 0x08000000  # DETACHED_PROCESS | CREATE_NO_WINDOW
    try:
        subprocess.Popen(
            [str(exe), str(APP_SCRIPT)],
            cwd=str(ROOT_DIR),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
            close_fds=True,
        )
    except Exception as exc:
        log_debug(f"Failed launching daemon: {exc}")
        return False

    for _ in range(25):
        time.sleep(0.15)
        if is_daemon_alive():
            return True
    return False


def clean_markdown(text: str, max_chars: int = 62) -> str:
    if not text:
        return ""
    # Remove fenced code blocks, URLs, and markdown noise
    text = re.sub(r"```[\s\S]*?```", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*>]\s+", "", text, flags=re.MULTILINE)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    # Pick the first meaningful short sentence!
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "작업 완료했어요! ✨"
    first = lines[0]
    m = re.split(r"(?<=[.!?다요죠])\s+", first)
    sent = m[0].strip() if m and m[0].strip() else first
    if len(sent) > max_chars:
        sent = sent[: max_chars - 1].rstrip() + "…"
    return sent


def extract_latest_summary(transcript_path: str, last_user_input: str, error_msg: str) -> str:
    if error_msg:
        return clean_markdown(f"오류 내용: {error_msg}", max_chars=210)

    if transcript_path:
        p = Path(transcript_path)
        # Prefer transcript_full.jsonl if present so nothing is truncated
        full_p = p.with_name("transcript_full.jsonl")
        candidate = full_p if full_p.exists() else p
        if candidate.exists():
            try:
                lines = candidate.read_text(encoding="utf-8", errors="ignore").splitlines()
                for raw_line in reversed(lines[-120:]):
                    raw_line = raw_line.strip()
                    if not raw_line:
                        continue
                    try:
                        entry = json.loads(raw_line)
                    except Exception:
                        continue
                    if entry.get("source") != "MODEL" or entry.get("type") != "PLANNER_RESPONSE":
                        continue
                    # Extract assistant visible text (never internal thinking)
                    for key in ("content", "response", "text", "message"):
                        val = entry.get(key)
                        if isinstance(val, str) and val.strip():
                            cleaned = clean_markdown(val)
                            if cleaned:
                                return cleaned
            except Exception as exc:
                log_debug(f"Transcript parse error: {exc}")

    if last_user_input:
        cleaned_req = clean_markdown(last_user_input, max_chars=130)
        return f"요청하신 작업을 완료했어요!\n「{cleaned_req}」"
    return "Antigravity 작업이 완료되었습니다!"


def post_notification(payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{DAEMON_BASE}/notify",
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=2.5) as resp:
        resp.read()


def main() -> None:
    raw_in = ""
    try:
        raw_in = sys.stdin.read()
        hook_data = json.loads(raw_in) if raw_in.strip() else {}
    except Exception as exc:
        log_debug(f"Invalid stdin JSON: {exc}")
        hook_data = {}

    reason = str(hook_data.get("terminationReason", "NO_TOOL_CALL"))
    fully_idle = hook_data.get("fullyIdle", True)
    error_msg = str(hook_data.get("error", "") or "")
    transcript_path = str(hook_data.get("transcriptPath", "") or "")
    last_user_input = str(hook_data.get("lastUserInput", "") or "")

    # Skip if user manually canceled
    if reason == "USER_CANCELED":
        print("{}")
        return

    # Only pop up when finished (fully idle) or when an error happened
    if not fully_idle and reason != "ERROR" and not error_msg:
        print("{}")
        return

    mood = "panic" if (reason == "ERROR" or error_msg) else "explain"
    summary = extract_latest_summary(transcript_path, last_user_input, error_msg)

    try:
        if ensure_daemon_running():
            post_notification(
                {
                    "mood": mood,
                    "summary": summary,
                }
            )
            log_debug(f"Notified OK (reason={reason}, mood={mood}, len={len(summary)})")
        else:
            log_debug("Daemon could not be reached after spawn attempt.")
    except Exception as exc:
        log_debug(f"Notification failed: {exc}")

    # Always output valid empty Stop hook JSON so Antigravity proceeds cleanly
    print("{}")


if __name__ == "__main__":
    main()
