"""
Multi-Agent Global Lifecycle Hook -> Antigravity-chan Desktop Mascot Bridge.

Supports:
- Antigravity (`Stop`, `PreToolUse` on `ask_question`)
- Claude Code (`Stop`, `PreToolUse` on `AskUserQuestion`/`ExitPlanMode`, `PermissionRequest`, `Elicitation`)
- OpenAI Codex CLI (`notify` argv JSON, `Stop`, `PermissionRequest`)
- Gemini CLI (`prompt_response`, `transcript_path`)

Respects `settings.json -> sources.ai_agents`, per-persona toggles, and `bubble_reply`.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import io
import json
import os
import re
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


def _safe_emit_json_str(text: str) -> None:
    out = sys.stdout
    if out is None:
        return
    try:
        out.write(text + "\n")
        out.flush()
    except UnicodeEncodeError:
        try:
            obj = json.loads(text)
            out.write(json.dumps(obj, ensure_ascii=True) + "\n")
            out.flush()
        except Exception:
            pass
    except Exception:
        pass


_ensure_safe_stdio()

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

_KO_QUESTION_RE = re.compile(
    r"(?:할까요|드릴까요|좋을까요|원하시나요|진행할까요|계속할까요|적용할까요|변경할까요|"
    r"선택해\s*주세요|선택해주세요|알려\s*주세요|알려주세요|어떻게\s*할까요|어느\s*것)"
)
_EN_QUESTION_RE = re.compile(
    r"\b(?:would you like|should i|do you want|which option|please choose|let me know which)\b",
    re.IGNORECASE,
)
_YESNO_RE = re.compile(
    r"(?:진행할까요|계속할까요|적용할까요|할까요\??$|드릴까요\??$|괜찮을까요|동의하시나요|"
    r"^\s*(?:would you like|should i|do you want)\b)",
    re.IGNORECASE,
)
_OPTION_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+?)\s*$")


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


def _load_settings() -> dict[str, Any]:
    if not SETTINGS_PATH.exists():
        return {}
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def is_persona_enabled(persona: str) -> bool:
    data = _load_settings()
    sources = data.get("sources")
    if isinstance(sources, dict):
        if "ai_agents" in sources and not bool(sources["ai_agents"]):
            return False
        if persona in sources:
            return bool(sources[persona])
    return True


def is_bubble_reply_enabled() -> bool:
    data = _load_settings()
    if bool(data.get("click_through", False)):
        return False
    if "bubble_reply" in data:
        return bool(data["bubble_reply"])
    return True


def get_foreground_hwnd() -> int:
    if sys.platform != "win32":
        return 0
    try:
        get_fg = ctypes.windll.user32.GetForegroundWindow
        get_fg.argtypes = []
        get_fg.restype = wintypes.HWND
        hwnd = get_fg()
        return (int(hwnd) & 0xFFFFFFFFFFFFFFFF) if hwnd else 0
    except Exception:
        return 0


def emit_no_decision(persona: str, event_name: str) -> None:
    if persona == "claude" and event_name in ("PreToolUse", "PermissionRequest", "Elicitation"):
        return
    _safe_emit_json_str("{}")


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
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.MULTILINE)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return "작업 완료했어요! ✨"
    first = lines[0]
    m = re.split(
        r"(?:(?<!\d)(?<=[.!?。！？])(?!\d)|(?:(?<=(?:습니다|입니다|랍니다|할게요|거든요|잖아요))|(?<=드릴게요)|(?<=(?:했다|됐다|였다|겠다|네요|어요|아요|해요|세요|군요)))(?![.!?。！？]))\s+",
        first,
        maxsplit=1,
    )
    sent = m[0].strip() if m and m[0].strip() else first
    if len(sent) > max_chars:
        sent = sent[: max_chars - 1].rstrip() + "…"
    return sent


def extract_raw_latest_assistant_text(hook_data: dict[str, Any]) -> str:
    for key in ("last_assistant_message", "last-assistant-message", "prompt_response"):
        val = hook_data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()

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
                                return val.strip()
                    # Claude Code / generic JSONL assistant message
                    if entry.get("type") == "assistant" or entry.get("role") == "assistant":
                        msg = entry.get("message") or entry
                        content = msg.get("content") if isinstance(msg, dict) else None
                        if isinstance(content, str) and content.strip():
                            return content.strip()
                        if isinstance(content, list):
                            texts = [
                                str(blk["text"])
                                for blk in content
                                if isinstance(blk, dict) and blk.get("type") == "text" and blk.get("text")
                            ]
                            if texts:
                                return "\n".join(texts).strip()
            except Exception as exc:
                log_debug(f"Transcript parse error: {exc}")
    return ""


def _strip_inline_md(s: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = s.replace("**", "").replace("__", "").replace("`", "")
    return re.sub(r"\s+", " ", s).strip()


def _is_question_sentence(line: str) -> bool:
    s = _strip_inline_md(line)
    if not s:
        return False
    if s.endswith("?") or s.endswith("？"):
        return True
    if _KO_QUESTION_RE.search(s) or _EN_QUESTION_RE.search(s):
        return True
    return False


def extract_question_from_text(raw_text: str) -> dict[str, Any] | None:
    """Detect whether an agent's final response asks the user a question or choice."""
    if not raw_text:
        return None
    stripped_code = re.sub(r"```[\s\S]*?```", "", raw_text)
    lines = [ln.strip() for ln in stripped_code.splitlines() if ln.strip()]
    if not lines:
        return None

    tail = lines[-14:]
    # Case A: trailing bullet/numbered options right after a question prompt
    end_idx = len(tail) - 1
    trailing_opts: list[str] = []
    while end_idx >= 0:
        m = _OPTION_LINE_RE.match(tail[end_idx])
        if m:
            lbl = _strip_inline_md(m.group(1))
            if 1 <= len(lbl) <= 60:
                trailing_opts.append(lbl)
                end_idx -= 1
                continue
        break
    trailing_opts.reverse()

    if 2 <= len(trailing_opts) <= 5 and end_idx >= 0 and _is_question_sentence(tail[end_idx]):
        prompt = _strip_inline_md(tail[end_idx])
        if len(prompt) > 140:
            prompt = prompt[:139].rstrip() + "…"
        return {"prompt": prompt, "options": trailing_opts}

    # Case B: final line is a question; check if options immediately preceded it
    last_line = tail[-1]
    if _is_question_sentence(last_line):
        prompt = _strip_inline_md(last_line)
        if len(prompt) > 140:
            prompt = prompt[:139].rstrip() + "…"
        pre_opts: list[str] = []
        idx = len(tail) - 2
        while idx >= 0:
            m = _OPTION_LINE_RE.match(tail[idx])
            if m:
                lbl = _strip_inline_md(m.group(1))
                if 1 <= len(lbl) <= 60:
                    pre_opts.append(lbl)
                    idx -= 1
                    continue
            break
        pre_opts.reverse()
        if 2 <= len(pre_opts) <= 5:
            return {"prompt": prompt, "options": pre_opts}
        if _YESNO_RE.search(prompt) and "어떤" not in prompt and "무엇" not in prompt and "which" not in prompt.lower():
            return {"prompt": prompt, "options": ["네, 진행해주세요", "아니요, 수정할게요"]}
        return {"prompt": prompt, "options": []}

    return None


def extract_latest_summary(hook_data: dict, agent_name: str, error_msg: str) -> str:
    if error_msg:
        return clean_markdown(f"🤖 {agent_name} · 오류: {error_msg}", max_chars=62)

    raw_text = extract_raw_latest_assistant_text(hook_data)
    if raw_text:
        return clean_markdown(raw_text)

    last_user_input = str(hook_data.get("lastUserInput") or "")
    if not last_user_input:
        inp_msgs = hook_data.get("input-messages") or hook_data.get("input_messages")
        if isinstance(inp_msgs, list):
            for item in reversed(inp_msgs):
                if isinstance(item, str) and item.strip():
                    last_user_input = item.strip()
                    break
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


def ask_daemon_question(payload: dict[str, Any], wait: bool = True, timeout_s: float = 170.0) -> dict[str, Any] | None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    url = f"{DAEMON_BASE}/api/question?wait={'1' if wait else '0'}&timeout={timeout_s:.1f}"
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    http_timeout = (timeout_s + 5.0) if wait else 3.0
    try:
        with urllib.request.urlopen(req, timeout=http_timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            obj = json.loads(raw) if raw.strip() else {}
            return obj if isinstance(obj, dict) else None
    except Exception as exc:
        log_debug(f"Question broker request failed: {exc}")
        return None


def _format_answers_text(res: dict[str, Any]) -> str:
    answers = res.get("answers")
    if isinstance(answers, dict) and answers:
        if len(answers) == 1:
            return str(next(iter(answers.values())))
        return "; ".join(f"{k}: {v}" for k, v in answers.items())
    txt = str(res.get("text") or "").strip()
    if txt:
        return txt
    sel = res.get("selected")
    if isinstance(sel, list) and sel:
        return ", ".join(str(x) for x in sel if str(x).strip())
    return ""


def _normalize_hook_questions(raw_qs: Any) -> list[dict[str, Any]]:
    norm: list[dict[str, Any]] = []
    if not isinstance(raw_qs, list):
        return norm
    for item in raw_qs:
        if not isinstance(item, dict):
            continue
        q_text = str(item.get("question") or "").strip()
        header = str(item.get("header") or "").strip()
        opts = item.get("options") if isinstance(item.get("options"), list) else []
        multi = bool(item.get("is_multi_select") or item.get("isMultiSelect") or item.get("multiSelect") or item.get("multi_select"))
        norm.append(
            {
                "question": q_text,
                "header": header,
                "options": opts,
                "multi_select": multi,
                "allow_text": True,
            }
        )
    return norm


def handle_antigravity_pre_tool_use(hook_data: dict[str, Any], agent_name: str, persona: str) -> None:
    tool_call = hook_data.get("toolCall") if isinstance(hook_data.get("toolCall"), dict) else {}
    tool_name = str(tool_call.get("name") or "")
    if tool_name != "ask_question" or not is_bubble_reply_enabled():
        _safe_emit_json_str("{}")
        return
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
    qs = _normalize_hook_questions(args.get("questions"))
    if not qs:
        _safe_emit_json_str("{}")
        return
    if not ensure_daemon_running():
        _safe_emit_json_str("{}")
        return
    res = ask_daemon_question(
        {
            "source": persona,
            "persona": persona,
            "via": "hook",
            "app_id": agent_name,
            "mood": "explain",
            "summary": qs[0]["question"],
            "question": {
                "kind": "choice",
                "agent": agent_name,
                "persona": persona,
                "badge": f"질문 · {agent_name}",
                "origin_hwnd": get_foreground_hwnd(),
                "questions": qs,
            },
        },
        wait=True,
        timeout_s=170.0,
    )
    if res and res.get("action") == "answer":
        formatted = _format_answers_text(res)
        if formatted:
            _safe_emit_json_str(
                json.dumps(
                    {
                        "decision": "deny",
                        "reason": f"User answered via Antigravity-chan speech bubble: {formatted}",
                    },
                    ensure_ascii=False,
                )
            )
            return
    _safe_emit_json_str("{}")


def handle_claude_pre_tool_use(hook_data: dict[str, Any], agent_name: str, persona: str) -> None:
    tool_name = str(hook_data.get("tool_name") or "")
    tool_input = hook_data.get("tool_input") if isinstance(hook_data.get("tool_input"), dict) else {}
    if not is_bubble_reply_enabled():
        emit_no_decision(persona, "PreToolUse")
        return

    if tool_name == "AskUserQuestion":
        qs = _normalize_hook_questions(tool_input.get("questions"))
        if not qs or not ensure_daemon_running():
            emit_no_decision(persona, "PreToolUse")
            return
        res = ask_daemon_question(
            {
                "source": persona,
                "persona": persona,
                "via": "hook",
                "app_id": agent_name,
                "mood": "explain",
                "summary": qs[0]["question"],
                "question": {
                    "kind": "choice",
                    "agent": agent_name,
                    "persona": persona,
                    "badge": f"질문 · {agent_name}",
                    "origin_hwnd": get_foreground_hwnd(),
                    "questions": qs,
                },
            },
            wait=True,
            timeout_s=170.0,
        )
        if res and res.get("action") == "answer":
            updated = dict(tool_input)
            updated["answers"] = res.get("answers") or {}
            _safe_emit_json_str(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "allow",
                            "updatedInput": updated,
                        }
                    },
                    ensure_ascii=False,
                )
            )
            return
        emit_no_decision(persona, "PreToolUse")
        return

    if tool_name == "ExitPlanMode":
        if not ensure_daemon_running():
            emit_no_decision(persona, "PreToolUse")
            return
        plan_text = str(tool_input.get("plan") or "").strip()
        summary = clean_markdown(plan_text, max_chars=120) if plan_text else "계획을 승인하고 실행할까요?"
        res = ask_daemon_question(
            {
                "source": persona,
                "persona": persona,
                "via": "hook",
                "app_id": agent_name,
                "mood": "explain",
                "summary": summary,
                "question": {
                    "kind": "plan",
                    "agent": agent_name,
                    "persona": persona,
                    "badge": f"계획 승인 · {agent_name}",
                    "approve_label": "승인 · 실행",
                    "deny_label": "수정 요청",
                    "origin_hwnd": get_foreground_hwnd(),
                    "questions": [{"question": summary, "options": [], "allow_text": True}],
                },
            },
            wait=True,
            timeout_s=170.0,
        )
        if res and res.get("action") == "approve":
            _safe_emit_json_str(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "allow",
                            "updatedInput": tool_input,
                        }
                    },
                    ensure_ascii=False,
                )
            )
            return
        if res and res.get("action") == "deny":
            reason = str(res.get("text") or "").strip() or "User requested plan revision via Antigravity-chan speech bubble."
            _safe_emit_json_str(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": reason,
                        }
                    },
                    ensure_ascii=False,
                )
            )
            return
        emit_no_decision(persona, "PreToolUse")
        return

    emit_no_decision(persona, "PreToolUse")


def handle_permission_request(hook_data: dict[str, Any], agent_name: str, persona: str) -> None:
    tool_name = str(hook_data.get("tool_name") or "Tool")
    if persona == "claude" and tool_name in ("AskUserQuestion", "ExitPlanMode"):
        emit_no_decision(persona, "PermissionRequest")
        return
    if not is_bubble_reply_enabled() or not ensure_daemon_running():
        emit_no_decision(persona, "PermissionRequest")
        return
    tool_input = hook_data.get("tool_input") if isinstance(hook_data.get("tool_input"), dict) else {}
    desc = str(tool_input.get("description") or "").strip()
    cmd = str(tool_input.get("command") or "").strip()
    fpath = str(tool_input.get("file_path") or tool_input.get("path") or "").strip()
    detail = desc or cmd or fpath
    prompt = f"{tool_name} 실행을 허용할까요?"
    if detail:
        short_d = detail[:96].rstrip() + ("…" if len(detail) > 96 else "")
        prompt = f"{tool_name}: {short_d}"
    res = ask_daemon_question(
        {
            "source": persona,
            "persona": persona,
            "via": "hook",
            "app_id": agent_name,
            "mood": "explain",
            "summary": prompt,
            "question": {
                "kind": "permission",
                "agent": agent_name,
                "persona": persona,
                "badge": f"권한 요청 · {agent_name}",
                "approve_label": "허용",
                "deny_label": "거부",
                "origin_hwnd": get_foreground_hwnd(),
                "questions": [{"question": prompt, "options": [], "allow_text": True}],
            },
        },
        wait=True,
        timeout_s=170.0,
    )
    if res and res.get("action") == "approve":
        _safe_emit_json_str(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PermissionRequest",
                        "decision": {"behavior": "allow"},
                    }
                },
                ensure_ascii=False,
            )
        )
        return
    if res and res.get("action") == "deny":
        msg = str(res.get("text") or "").strip() or "Denied via Antigravity-chan speech bubble."
        _safe_emit_json_str(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PermissionRequest",
                        "decision": {"behavior": "deny", "message": msg},
                    }
                },
                ensure_ascii=False,
            )
        )
        return
    emit_no_decision(persona, "PermissionRequest")


def _coerce_schema_value(val: str, prop_schema: dict[str, Any]) -> Any:
    ptype = prop_schema.get("type")
    if ptype == "boolean":
        return str(val).strip().lower() in ("true", "1", "yes", "네", "예")
    if ptype == "integer":
        return int(float(str(val).strip()))
    if ptype == "number":
        return float(str(val).strip())
    return str(val)


def handle_claude_elicitation(hook_data: dict[str, Any], agent_name: str, persona: str) -> None:
    if hook_data.get("mode") != "form" or not is_bubble_reply_enabled():
        emit_no_decision(persona, "Elicitation")
        return
    req_schema = hook_data.get("requested_schema") if isinstance(hook_data.get("requested_schema"), dict) else {}
    props = req_schema.get("properties") if isinstance(req_schema.get("properties"), dict) else {}
    if not (1 <= len(props) <= 4):
        emit_no_decision(persona, "Elicitation")
        return
    scalar_types = {"string", "boolean", "integer", "number"}
    questions: list[dict[str, Any]] = []
    prop_keys: list[tuple[str, str, dict[str, Any]]] = []
    base_msg = str(hook_data.get("message") or "").strip()
    for p_name, p_schema in props.items():
        if not isinstance(p_schema, dict):
            emit_no_decision(persona, "Elicitation")
            return
        ptype = str(p_schema.get("type") or "string")
        if ptype not in scalar_types:
            emit_no_decision(persona, "Elicitation")
            return
        title = str(p_schema.get("title") or p_name).strip()
        q_label = f"{base_msg} ({title})" if base_msg and len(props) == 1 else (str(p_schema.get("description") or title).strip())
        opts: list[str] = []
        if isinstance(p_schema.get("enum"), list):
            opts = [str(v) for v in p_schema["enum"][:6]]
        elif ptype == "boolean":
            opts = ["true", "false"]
        questions.append(
            {
                "question": q_label,
                "header": title,
                "options": opts,
                "multi_select": False,
                "allow_text": ptype != "boolean",
            }
        )
        prop_keys.append((p_name, q_label, p_schema))

    if not ensure_daemon_running():
        emit_no_decision(persona, "Elicitation")
        return
    res = ask_daemon_question(
        {
            "source": persona,
            "persona": persona,
            "via": "hook",
            "app_id": agent_name,
            "mood": "explain",
            "summary": base_msg or questions[0]["question"],
            "question": {
                "kind": "choice" if any(q["options"] for q in questions) else "text",
                "agent": agent_name,
                "persona": persona,
                "badge": f"입력 요청 · {agent_name}",
                "origin_hwnd": get_foreground_hwnd(),
                "questions": questions,
            },
        },
        wait=True,
        timeout_s=170.0,
    )
    if res and res.get("action") == "answer":
        answers = res.get("answers") if isinstance(res.get("answers"), dict) else {}
        content: dict[str, Any] = {}
        try:
            for p_name, q_label, p_schema in prop_keys:
                if q_label in answers:
                    content[p_name] = _coerce_schema_value(str(answers[q_label]), p_schema)
                elif len(prop_keys) == 1:
                    fallback_v = _format_answers_text(res)
                    if fallback_v:
                        content[p_name] = _coerce_schema_value(fallback_v, p_schema)
        except Exception as exc:
            log_debug(f"Elicitation coercion error: {exc}")
            emit_no_decision(persona, "Elicitation")
            return
        if content:
            _safe_emit_json_str(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "Elicitation",
                            "action": "accept",
                            "content": content,
                        }
                    },
                    ensure_ascii=False,
                )
            )
            return
    if res and res.get("action") == "deny":
        _safe_emit_json_str(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "Elicitation",
                        "action": "decline",
                    }
                },
                ensure_ascii=False,
            )
        )
        return
    emit_no_decision(persona, "Elicitation")


def handle_stop_or_notify(hook_data: dict[str, Any], agent_name: str, persona: str, via_argv_notify: bool) -> None:
    reason = str(hook_data.get("terminationReason", "NO_TOOL_CALL"))
    fully_idle = hook_data.get("fullyIdle", True)
    error_msg = str(hook_data.get("error", "") or "")

    if reason == "USER_CANCELED":
        _safe_emit_json_str("{}")
        return
    if not fully_idle and reason != "ERROR" and not error_msg:
        _safe_emit_json_str("{}")
        return

    raw_text = extract_raw_latest_assistant_text(hook_data)
    q_info = extract_question_from_text(raw_text) if (reason != "ERROR" and not error_msg) else None
    try:
        exec_num = int(hook_data.get("executionNum") or 0)
    except Exception:
        exec_num = 0

    if q_info is not None and is_bubble_reply_enabled() and exec_num < 8:
        try:
            if ensure_daemon_running():
                q_payload = {
                    "source": persona,
                    "persona": persona,
                    "via": "codex_notify" if via_argv_notify else "hook",
                    "app_id": agent_name,
                    "mood": "explain",
                    "summary": q_info["prompt"],
                    "question": {
                        "kind": "choice" if q_info["options"] else "text",
                        "agent": agent_name,
                        "persona": persona,
                        "badge": f"질문 · {agent_name}",
                        "origin_hwnd": get_foreground_hwnd(),
                        "questions": [
                            {
                                "question": q_info["prompt"],
                                "options": q_info["options"],
                                "multi_select": False,
                                "allow_text": True,
                            }
                        ],
                    },
                }
                if via_argv_notify:
                    ask_daemon_question(q_payload, wait=False, timeout_s=0.0)
                    _safe_emit_json_str("{}")
                    return
                res = ask_daemon_question(q_payload, wait=True, timeout_s=45.0)
                if res and res.get("action") == "answer":
                    ans = _format_answers_text(res)
                    if ans:
                        if persona == "antigravity":
                            _safe_emit_json_str(
                                json.dumps(
                                    {
                                        "decision": "continue",
                                        "reason": f"User replied via Antigravity-chan speech bubble: {ans}",
                                    },
                                    ensure_ascii=False,
                                )
                            )
                        elif persona == "codex":
                            _safe_emit_json_str(json.dumps({"decision": "block", "reason": ans}, ensure_ascii=False))
                        else:
                            _safe_emit_json_str(
                                json.dumps(
                                    {
                                        "decision": "block",
                                        "reason": f"User replied via Antigravity-chan speech bubble: {ans}",
                                    },
                                    ensure_ascii=False,
                                )
                            )
                        return
                _safe_emit_json_str("{}")
                return
        except Exception as exc:
            log_debug(f"Stop question handling failed: {exc}")
        _safe_emit_json_str("{}")
        return

    mood = "panic" if (reason == "ERROR" or error_msg) else "explain"
    summary = extract_latest_summary(hook_data, agent_name, error_msg)
    try:
        if ensure_daemon_running():
            post_notification(
                {
                    "source": persona,
                    "persona": persona,
                    "via": "codex_notify" if via_argv_notify else "hook",
                    "app_id": agent_name,
                    "mood": mood,
                    "summary": summary,
                }
            )
            log_debug(f"Notified OK (persona={persona}, agent={agent_name}, reason={reason}, mood={mood}, len={len(summary)})")
        else:
            log_debug("Daemon could not be reached after spawn attempt.")
    except Exception as exc:
        log_debug(f"Notification failed: {exc}")

    _safe_emit_json_str("{}")


def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--agent", default="Antigravity")
    parser.add_argument("--event", default="auto")
    args, rest = parser.parse_known_args()
    persona = resolve_persona(args.agent)

    hook_data: dict[str, Any] = {}
    via_argv_notify = False
    # OpenAI Codex CLI passes JSON payload as a trailing argv argument
    for tok in reversed(rest):
        if tok.strip().startswith("{"):
            try:
                hook_data = json.loads(tok)
                via_argv_notify = True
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

    ev_arg = str(args.event or "auto").strip()
    detected_ev = str(hook_data.get("hookEventName") or hook_data.get("hook_event_name") or "").strip()
    event_name = detected_ev if (ev_arg.lower() == "auto" and detected_ev) else (ev_arg if ev_arg.lower() != "auto" else "Stop")

    # Check per-persona toggle FIRST — do not spawn daemon when muted!
    if not is_persona_enabled(persona):
        emit_no_decision(persona, event_name)
        return

    if event_name == "PreToolUse":
        if persona == "claude":
            handle_claude_pre_tool_use(hook_data, args.agent, persona)
        else:
            handle_antigravity_pre_tool_use(hook_data, args.agent, persona)
        return

    if event_name == "PermissionRequest":
        handle_permission_request(hook_data, args.agent, persona)
        return

    if event_name == "Elicitation":
        handle_claude_elicitation(hook_data, args.agent, persona)
        return

    handle_stop_or_notify(hook_data, args.agent, persona, via_argv_notify=via_argv_notify)


if __name__ == "__main__":
    main()
