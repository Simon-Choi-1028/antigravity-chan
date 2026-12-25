"""
One-click Antigravity global Stop hook installer for Antigravity-chan.

Merges the `antigravity-chan-notifier` Stop hook into `~/.gemini/config/hooks.json`
without removing any existing hooks.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
HOOK_SCRIPT = ROOT_DIR / "hooks" / "antigravity_stop_hook.py"
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
HOOKS_JSON = Path.home() / ".gemini" / "config" / "hooks.json"


def main() -> None:
    python_exe = VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable)
    command = f'"{python_exe}" "{HOOK_SCRIPT}"'

    HOOKS_JSON.parent.mkdir(parents=True, exist_ok=True)
    if HOOKS_JSON.exists():
        try:
            data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
    else:
        data = {}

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

    HOOKS_JSON.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[OK] Installed Stop hook in {HOOKS_JSON}")
    print(f"     command: {command}")


if __name__ == "__main__":
    main()
