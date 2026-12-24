"""GitHub Copilot CLI/app setup helpers"""

import json
import os
from pathlib import Path

from chronicle import setup_cli


def copilot_home() -> Path:
    return Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")


def copilot_installed() -> bool:
    return setup_cli.shutil.which("copilot") is not None or copilot_home().is_dir()


def write_hook_file(path: Path, command: str, dry_run: bool) -> str:
    config = {"version": 1, "hooks": {"sessionStart": [{
        "type": "command", "command": command, "timeoutSec": 10,
    }]}}
    if dry_run:
        return f"Would write {path}:\n{json.dumps(config, indent=2)}"
    if path.exists():
        setup_cli._backup(path)
    setup_cli._write_json_atomic(path, config)
    return f"Set the session-start recall hook in {path}."
