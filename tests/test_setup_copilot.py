import json
from pathlib import Path


def test_hook_file_replaced_with_backup(tmp_path):
    from chronicle.setup_copilot import write_hook_file

    path = tmp_path / "hooks" / "chronicle-recall.json"
    assert write_hook_file(path, "old-command", False) == f"Set the session-start recall hook in {path}."
    original = path.read_bytes()
    write_hook_file(path, "new-command", False)
    assert path.with_name(path.name + ".bak").read_bytes() == original
    assert json.loads(path.read_text()) == {"version": 1, "hooks": {"sessionStart": [{
        "type": "command", "command": "new-command", "timeoutSec": 10,
    }]}}


def test_copilot_home_ignores_empty_env(tmp_path, monkeypatch):
    from chronicle.setup_copilot import copilot_home

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("COPILOT_HOME", "")
    assert copilot_home() == tmp_path / ".copilot"


def test_hook_file_dry_run_preserves_existing_file(tmp_path):
    from chronicle.setup_copilot import write_hook_file

    path = tmp_path / "chronicle-recall.json"
    path.write_text("old-content")
    output = write_hook_file(path, "new-command", True)
    assert output.startswith(f"Would write {path}:\n")
    assert json.loads(output.split(":\n", 1)[1]) == {"version": 1, "hooks": {"sessionStart": [{
        "type": "command", "command": "new-command", "timeoutSec": 10,
    }]}}
    assert path.read_text() == "old-content"
    assert not path.with_name(path.name + ".bak").exists()
