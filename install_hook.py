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


def _load_json(path: Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def install_antigravity(python_exe: Path, frozen_exe: Path | None = None) -> None:
    command = f'"{frozen_exe}" --hook --agent Antigravity' if frozen_exe else f'"{python_exe}" "{HOOK_SCRIPT}" --agent Antigravity'
    HOOKS_JSON.parent.mkdir(parents=True, exist_ok=True)
    data = _load_json(HOOKS_JSON)
    data["antigravity-chan-notifier"] = {
        "enabled": True,
        "Stop": [
            {
                "type": "command",
                "command": command,
                "timeout": 10,
            }
        ],
    }
    HOOKS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Installed Antigravity Stop hook in {HOOKS_JSON}")
    print(f"     command: {command}")


def install_claude_code(python_exe: Path, frozen_exe: Path | None = None) -> None:
    command = f'"{frozen_exe}" --hook --agent "Claude Code"' if frozen_exe else f'"{python_exe}" "{HOOK_SCRIPT}" --agent "Claude Code"'
    CLAUDE_DIR.mkdir(parents=True, exist_ok=True)
    data = _load_json(CLAUDE_SETTINGS_JSON)
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    stop_list = hooks.get("Stop") if isinstance(hooks.get("Stop"), list) else []

    filtered = [
        item for item in stop_list
        if "antigravity_stop_hook.py" not in json.dumps(item) and "--hook --agent" not in json.dumps(item)
    ]
    filtered.append(
        {
            "hooks": [
                {
                    "type": "command",
                    "command": command,
                    "timeout": 10,
                }
            ]
        }
    )
    hooks["Stop"] = filtered
    data["hooks"] = hooks
    CLAUDE_SETTINGS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Installed Claude Code Stop hook in {CLAUDE_SETTINGS_JSON}")
    print(f"     command: {command}")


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
        lines = content.splitlines()
        replaced = False
        new_lines: list[str] = []
        in_section = False
        for ln in lines:
            stripped = ln.strip()
            if stripped.startswith("["):
                in_section = True
            if not in_section and stripped.startswith("notify") and "=" in stripped:
                new_lines.append(notify_line)
                replaced = True
            else:
                new_lines.append(ln)
        if not replaced:
            new_lines.insert(0, notify_line)
        CODEX_CONFIG_TOML.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    else:
        CODEX_CONFIG_TOML.write_text(notify_line + "\n", encoding="utf-8")
    print(f"[OK] Installed Codex CLI notify hook in {CODEX_CONFIG_TOML}")
    print(f"     {notify_line}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Install AI agent Stop/notify hooks for Antigravity-chan / Codex-chan / Claude Code-chan")
    parser.add_argument("--claude", action="store_true", help="Install Claude Code Stop hook (~/.claude/settings.json)")
    parser.add_argument("--codex", action="store_true", help="Install OpenAI Codex CLI notify hook (~/.codex/config.toml)")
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
