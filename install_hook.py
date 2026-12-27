"""
One-click Stop hook installer for Antigravity-chan.

Installs:
- Antigravity global Stop hook into `~/.gemini/config/hooks.json`
- Claude Code Stop hook into `~/.claude/settings.json` (if `~/.claude` exists or `--claude` flag is passed)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
HOOK_SCRIPT = ROOT_DIR / "hooks" / "antigravity_stop_hook.py"
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
HOOKS_JSON = Path.home() / ".gemini" / "config" / "hooks.json"
CLAUDE_DIR = Path.home() / ".claude"
CLAUDE_SETTINGS_JSON = CLAUDE_DIR / "settings.json"
CODEX_DIR = Path.home() / ".codex"
CODEX_CONFIG_TOML = CODEX_DIR / "config.toml"
CODEX_HOOKS_JSON = CODEX_DIR / "hooks.json"


def _load_json(path: Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _is_our_hook(item: object) -> bool:
    blob = json.dumps(item)
    return "antigravity_stop_hook.py" in blob or "--hook --agent" in blob


def _upsert_hook_group(event_list: object, entry: dict) -> list:
    existing = event_list if isinstance(event_list, list) else []
    filtered = [item for item in existing if not _is_our_hook(item)]
    filtered.append(entry)
    return filtered


def _base_hook_cmd(python_exe: Path, agent: str, frozen_exe: Path | None = None) -> str:
    agent_arg = f'"{agent}"' if " " in agent else agent
    if frozen_exe:
        return f'"{frozen_exe}" --hook --agent {agent_arg}'
    return f'"{python_exe}" "{HOOK_SCRIPT}" --agent {agent_arg}'


def install_antigravity(python_exe: Path, frozen_exe: Path | None = None) -> None:
    base_cmd = _base_hook_cmd(python_exe, "Antigravity", frozen_exe=frozen_exe)
    HOOKS_JSON.parent.mkdir(parents=True, exist_ok=True)
    data = _load_json(HOOKS_JSON)
    data["antigravity-chan-notifier"] = {
        "enabled": True,
        "PreToolUse": [
            {
                "matcher": "ask_question",
                "hooks": [
                    {
                        "type": "command",
                        "command": f"{base_cmd} --event PreToolUse",
                        "timeout": 180,
                    }
                ],
            }
        ],
        "Stop": [
            {
                "type": "command",
                "command": f"{base_cmd} --event Stop",
                "timeout": 60,
            }
        ],
    }
    HOOKS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Installed Antigravity hooks (PreToolUse + Stop) in {HOOKS_JSON}")
    print(f"     base command: {base_cmd}")


def install_claude_code(python_exe: Path, frozen_exe: Path | None = None) -> None:
    base_cmd = _base_hook_cmd(python_exe, "Claude Code", frozen_exe=frozen_exe)
    CLAUDE_DIR.mkdir(parents=True, exist_ok=True)
    data = _load_json(CLAUDE_SETTINGS_JSON)
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}

    hooks["PreToolUse"] = _upsert_hook_group(
        hooks.get("PreToolUse"),
        {
            "matcher": "AskUserQuestion|ExitPlanMode",
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} --event PreToolUse",
                    "timeout": 180,
                }
            ],
        },
    )
    hooks["PermissionRequest"] = _upsert_hook_group(
        hooks.get("PermissionRequest"),
        {
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} --event PermissionRequest",
                    "timeout": 180,
                }
            ]
        },
    )
    hooks["Elicitation"] = _upsert_hook_group(
        hooks.get("Elicitation"),
        {
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} --event Elicitation",
                    "timeout": 180,
                }
            ]
        },
    )
    hooks["Stop"] = _upsert_hook_group(
        hooks.get("Stop"),
        {
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} --event Stop",
                    "timeout": 60,
                }
            ]
        },
    )
    data["hooks"] = hooks
    CLAUDE_SETTINGS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Installed Claude Code hooks (PreToolUse + PermissionRequest + Elicitation + Stop) in {CLAUDE_SETTINGS_JSON}")
    print(f"     base command: {base_cmd}")


def _strip_toml_comment_and_count_brackets(line: str) -> int:
    """Count net `[` minus `]` outside quoted strings and comments on a TOML line."""
    depth = 0
    in_quote: str | None = None
    escaped = False
    for ch in line:
        if escaped:
            escaped = False
            continue
        if in_quote == '"':
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_quote = None
            continue
        if in_quote == "'":
            if ch == "'":
                in_quote = None
            continue
        if ch == "#":
            break
        if ch in ('"', "'"):
            in_quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
    return depth


def _is_top_level_notify_assignment(stripped: str) -> bool:
    if not stripped.startswith("notify"):
        return False
    rest = stripped[len("notify"):]
    if not rest:
        return False
    if rest[0] not in (" ", "\t", "="):
        return False
    return "=" in rest


def install_codex(python_exe: Path, frozen_exe: Path | None = None) -> None:
    CODEX_DIR.mkdir(parents=True, exist_ok=True)
    if frozen_exe:
        exe_toml = str(frozen_exe).replace("\\", "\\\\")
        notify_line = f'notify = ["{exe_toml}", "--hook", "--agent", "Codex"]'
    else:
        py_toml = str(python_exe).replace("\\", "\\\\")
        hook_toml = str(HOOK_SCRIPT).replace("\\", "\\\\")
        notify_line = f'notify = ["{py_toml}", "{hook_toml}", "--agent", "Codex"]'
    if CODEX_CONFIG_TOML.exists():
        content = CODEX_CONFIG_TOML.read_text(encoding="utf-8")
        orig_valid_toml = False
        try:
            import tomllib
            tomllib.loads(content)
            orig_valid_toml = True
        except Exception:
            tomllib = None  # type: ignore[assignment]
        lines = content.splitlines()
        replaced = False
        new_lines: list[str] = []
        in_section = False
        skipping_bracket_depth = 0
        for ln in lines:
            if skipping_bracket_depth > 0:
                skipping_bracket_depth += _strip_toml_comment_and_count_brackets(ln)
                if skipping_bracket_depth < 0:
                    skipping_bracket_depth = 0
                continue
            stripped = ln.strip()
            if stripped.startswith("["):
                in_section = True
            if not in_section and _is_top_level_notify_assignment(stripped):
                new_lines.append(notify_line)
                replaced = True
                rhs = ln.split("=", 1)[1]
                depth = _strip_toml_comment_and_count_brackets(rhs)
                if depth > 0:
                    skipping_bracket_depth = depth
            else:
                new_lines.append(ln)
        if not replaced:
            new_lines.insert(0, notify_line)
        updated = "\n".join(new_lines) + "\n"
        if orig_valid_toml and tomllib is not None:
            tomllib.loads(updated)
        CODEX_CONFIG_TOML.write_text(updated, encoding="utf-8")
    else:
        CODEX_CONFIG_TOML.write_text(notify_line + "\n", encoding="utf-8")

    base_cmd = _base_hook_cmd(python_exe, "Codex", frozen_exe=frozen_exe)
    hooks_data = _load_json(CODEX_HOOKS_JSON)
    hooks = hooks_data.get("hooks") if isinstance(hooks_data.get("hooks"), dict) else {}
    hooks["PermissionRequest"] = _upsert_hook_group(
        hooks.get("PermissionRequest"),
        {
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} --event PermissionRequest",
                    "timeout": 180,
                }
            ]
        },
    )
    hooks["Stop"] = _upsert_hook_group(
        hooks.get("Stop"),
        {
            "hooks": [
                {
                    "type": "command",
                    "command": f"{base_cmd} --event Stop",
                    "timeout": 60,
                }
            ]
        },
    )
    hooks_data["hooks"] = hooks
    CODEX_HOOKS_JSON.write_text(json.dumps(hooks_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Installed Codex CLI notify hook in {CODEX_CONFIG_TOML} and hooks in {CODEX_HOOKS_JSON}")
    print(f"     {notify_line}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Install AI agent lifecycle/question hooks for Antigravity-chan / Codex-chan / Claude Code-chan")
    parser.add_argument("--claude", action="store_true", help="Install Claude Code hooks (~/.claude/settings.json)")
    parser.add_argument("--codex", action="store_true", help="Install OpenAI Codex CLI notify + hooks (~/.codex/config.toml & hooks.json)")
    parser.add_argument("--all", action="store_true", help="Install hooks for Antigravity, Claude Code, and Codex")
    args = parser.parse_args()

    python_exe = VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable)
    install_antigravity(python_exe)
    if args.all or args.claude or CLAUDE_DIR.exists():
        install_claude_code(python_exe)
    if args.all or args.codex or CODEX_DIR.exists():
        install_codex(python_exe)


if __name__ == "__main__":
    main()
