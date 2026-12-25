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


def _load_json(path: Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def install_antigravity(python_exe: Path) -> None:
    command = f'"{python_exe}" "{HOOK_SCRIPT}"'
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


def install_claude_code(python_exe: Path) -> None:
    command = f'"{python_exe}" "{HOOK_SCRIPT}" --agent "Claude Code"'
    CLAUDE_DIR.mkdir(parents=True, exist_ok=True)
    data = _load_json(CLAUDE_SETTINGS_JSON)
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    stop_list = hooks.get("Stop") if isinstance(hooks.get("Stop"), list) else []

    # Remove previous Antigravity-chan entry to keep idempotent
    filtered = [
        item for item in stop_list
        if "antigravity_stop_hook.py" not in json.dumps(item)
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Install AI agent Stop hooks for Antigravity-chan")
    parser.add_argument("--claude", action="store_true", help="Also install Claude Code Stop hook (~/.claude/settings.json)")
    args = parser.parse_args()

    python_exe = VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable)
    install_antigravity(python_exe)
    if args.claude or CLAUDE_DIR.exists():
        install_claude_code(python_exe)


if __name__ == "__main__":
    main()
