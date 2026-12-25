"""
Multi-Agent Global Stop Hook -> Antigravity-chan Desktop Mascot Bridge.

Supports:
- Antigravity (`terminationReason`, `transcriptPath`, `lastUserInput`)
- Claude Code (`stop_hook_active`, `last_assistant_message`, `transcript_path`)
- Gemini CLI (`prompt_response`, `transcript_path`)

Respects `settings.json -> sources.ai_agents`. Always prints `{}` and exits 0.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

IS_FROZEN = getattr(sys, "frozen", False)
ROOT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
USER_DATA_DIR = (Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Antigravity-chan") if IS_FROZEN else ROOT_DIR
APP_SCRIPT = ROOT_DIR / "app" / "mascot_app.py"
LAUNCH_VBS = ROOT_DIR / "launch_daemon_silent.vbs"
SETTINGS_PATH = USER_DATA_DIR / "settings.json"
VENV_PYTHONW = ROOT_DIR / ".venv" / "Scripts" / "pythonw.exe"
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
LOG_PATH = USER_DATA_DIR / "hooks" / "last_hook.log"
DAEMON_BASE = "http://127.0.0.1:47821"


def log_debug(msg: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def resolve_persona(agent_name: str) -> str:
    low = (agent_name or "").lower()
    if "claude" in low or "anthropic" in low:
        return "claude"
    if "codex" in low or "openai" in low or "chatgpt" in low:
        return "codex"
    return "antigravity"


def is_persona_enabled(persona: str) -> bool:
    if not SETTINGS_PATH.exists():
        return True
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        sources = data.get("sources")
        if isinstance(sources, dict):
            if "ai_agents" in sources and not bool(sources["ai_agents"]):
                return False
            if persona in sources:
                return bool(sources[persona])
    except Exception:
        pass
    return True


def is_daemon_alive() -> bool:
    try:
        with urllib.request.urlopen(f"{DAEMON_BASE}/health", timeout=0.6) as resp:
            return resp.status == 200
    except Exception:
        return False


def ensure_daemon_running() -> bool:
    if is_daemon_alive():
        return True
    try:
        if IS_FROZEN:
            creation_flags = 0x00000008 | 0x08000000
            subprocess.Popen(
                [sys.executable],
                cwd=str(Path(sys.executable).parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
                close_fds=True,
            )
        elif LAUNCH_VBS.exists():
            subprocess.Popen(
                ["wscript.exe", "//B", str(LAUNCH_VBS)],
                cwd=str(ROOT_DIR),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
        else:
            exe = VENV_PYTHONW if VENV_PYTHONW.exists() else (VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable))
            creation_flags = 0x00000008 | 0x08000000  # DETACHED_PROCESS | CREATE_NO_WINDOW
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

    for _ in range(30):
        time.sleep(0.15)
        if is_daemon_alive():
            return True
    return False


def clean_markdown(text: str, max_chars: int = 62) -> str:
    if not text:
        return ""
    text = re.sub(r"```[\s\S]*?```", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*>]\s+", "", text, flags=re.MULTILINE)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "작업 완료했어요! ✨"
    first = lines[0]
    m = re.split(r"(?<=[.!?다요죠])\s+", first)
    sent = m[0].strip() if m and m[0].strip() else first
    if len(sent) > max_chars:
        sent = sent[: max_chars - 1].rstrip() + "…"
    return sent


def extract_latest_summary(hook_data: dict, agent_name: str, error_msg: str) -> str:
    if error_msg:
        return clean_markdown(f"🤖 {agent_name} · 오류: {error_msg}", max_chars=62)

    # Claude Code direct field
    last_msg = hook_data.get("last_assistant_message")
    if isinstance(last_msg, str) and last_msg.strip():
        return clean_markdown(last_msg)

    # OpenAI Codex CLI notify field (kebab-case)
    codex_msg = hook_data.get("last-assistant-message")
    if isinstance(codex_msg, str) and codex_msg.strip():
        return clean_markdown(codex_msg)

    # Gemini CLI direct field
    prompt_resp = hook_data.get("prompt_response")
    if isinstance(prompt_resp, str) and prompt_resp.strip():
        return clean_markdown(prompt_resp)

    transcript_path = str(hook_data.get("transcriptPath") or hook_data.get("transcript_path") or "")
    if transcript_path:
        p = Path(transcript_path)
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
                    # Antigravity schema
                    if entry.get("source") == "MODEL" and entry.get("type") == "PLANNER_RESPONSE":
                        for key in ("content", "response", "text", "message"):
                            val = entry.get(key)
                            if isinstance(val, str) and val.strip():
                                cleaned = clean_markdown(val)
                                if cleaned:
                                    return cleaned
                    # Claude Code / generic JSONL assistant message
                    if entry.get("type") == "assistant" or entry.get("role") == "assistant":
                        msg = entry.get("message") or entry
                        content = msg.get("content") if isinstance(msg, dict) else None
                        if isinstance(content, str) and content.strip():
                            return clean_markdown(content)
                        if isinstance(content, list):
                            for blk in content:
                                if isinstance(blk, dict) and blk.get("type") == "text" and blk.get("text"):
                                    return clean_markdown(str(blk["text"]))
            except Exception as exc:
                log_debug(f"Transcript parse error: {exc}")

    last_user_input = str(hook_data.get("lastUserInput") or "")
    if last_user_input:
        cleaned_req = clean_markdown(last_user_input, max_chars=48)
        return f"🤖 {agent_name} · 「{cleaned_req}」 완료!"
    return f"🤖 {agent_name} 작업이 완료되었어요!"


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
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--agent", default="Antigravity")
    args, rest = parser.parse_known_args()
    persona = resolve_persona(args.agent)

    # Check per-persona toggle FIRST — do not spawn daemon when muted!
    if not is_persona_enabled(persona):
        print("{}")
        return

    hook_data: dict = {}
    # OpenAI Codex CLI passes JSON payload as a trailing argv argument
    for tok in reversed(rest):
        if tok.strip().startswith("{"):
            try:
                hook_data = json.loads(tok)
                break
            except Exception:
                pass
    if not hook_data:
        try:
            raw_in = sys.stdin.read()
            hook_data = json.loads(raw_in) if raw_in.strip() else {}
        except Exception as exc:
            log_debug(f"Invalid stdin JSON: {exc}")
            hook_data = {}

    reason = str(hook_data.get("terminationReason", "NO_TOOL_CALL"))
    fully_idle = hook_data.get("fullyIdle", True)
    error_msg = str(hook_data.get("error", "") or "")

    if reason == "USER_CANCELED":
        print("{}")
        return
    if not fully_idle and reason != "ERROR" and not error_msg:
        print("{}")
        return

    mood = "panic" if (reason == "ERROR" or error_msg) else "explain"
    summary = extract_latest_summary(hook_data, args.agent, error_msg)

    try:
        if ensure_daemon_running():
            post_notification(
                {
                    "source": persona,
                    "persona": persona,
                    "via": "hook",
                    "app_id": args.agent,
                    "mood": mood,
                    "summary": summary,
                }
            )
            log_debug(f"Notified OK (persona={persona}, agent={args.agent}, reason={reason}, mood={mood}, len={len(summary)})")
        else:
            log_debug("Daemon could not be reached after spawn attempt.")
    except Exception as exc:
        log_debug(f"Notification failed: {exc}")

    print("{}")


if __name__ == "__main__":
    main()
