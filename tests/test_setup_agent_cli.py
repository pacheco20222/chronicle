import json
import shutil
from pathlib import Path

import pytest

from chronicle import agent_cli, setup_cli


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(setup_cli, "_recall_hook_command", lambda project, install_dir: "chronicle-recall")
    return folder


def _skill(home: Path) -> Path:
    return home / ".claude" / "skills" / "chronicle-cli" / "SKILL.md"


def test_claude_code_gets_the_skill_and_hook_and_keeps_its_mcp_config(home, capsys):
    mcp = json.dumps({"mcpServers": {"chronicle": {"command": "chronicle"}}})
    (home / ".claude.json").write_text(mcp, encoding="utf-8")

    setup_cli.main(["claude-code", "--cli"])

    assert "name: chronicle-cli" in _skill(home).read_text(encoding="utf-8")
    assert "chronicle-recall" in (home / ".claude" / "settings.json").read_text(encoding="utf-8")
    assert (home / ".claude.json").read_text(encoding="utf-8") == mcp
    assert "claude mcp remove --scope user chronicle" in capsys.readouterr().out


def test_print_and_no_hook_are_honored(home):
    setup_cli.main(["claude-code", "--cli", "--print"])
    assert list(home.iterdir()) == []
    setup_cli.main(["claude-code", "--cli", "--no-hook"])
    assert _skill(home).is_file() and not (home / ".claude" / "settings.json").exists()


def test_mcp_is_found_in_every_scope_but_not_in_the_plugin_config(home, tmp_path, capsys):
    server = {"mcpServers": {"chronicle": {"command": "chronicle"}}}
    (home / ".claude.json").write_text(json.dumps({"projects": {tmp_path.as_posix(): server}}), encoding="utf-8")
    plugin = {"mcpServers": {"chronicle": {"args": ["--project", "${CLAUDE_PLUGIN_ROOT}"]}}}
    (tmp_path / ".mcp.json").write_text(json.dumps(plugin), encoding="utf-8")

    setup_cli.main(["claude-code", "--cli"])
    out = capsys.readouterr().out
    assert "--scope local chronicle" in out and "--scope project" not in out

    (tmp_path / ".mcp.json").write_text(json.dumps(server), encoding="utf-8")
    setup_cli.main(["claude-code", "--cli"])
    assert "--scope project chronicle" in capsys.readouterr().out


@pytest.mark.parametrize(("semantic", "package"), [("1", '".[semantic]"'), ("0", '"."')])
def test_the_reinstall_hint_keeps_the_semantic_extra(monkeypatch, semantic, package):
    monkeypatch.setenv("CHRONICLE_SEMANTIC", semantic)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="not on PATH") as caught:
        setup_cli.main(["claude-code", "--cli"])
    assert package in str(caught.value)


def test_an_edited_skill_is_backed_up(home):
    _skill(home).parent.mkdir(parents=True)
    _skill(home).write_text("mine", encoding="utf-8")
    setup_cli.main(["claude-code", "--cli"])
    assert _skill(home).with_name("SKILL.md.bak").read_text(encoding="utf-8") == "mine"


def test_other_agents_get_text_to_paste(home, capsys):
    setup_cli.main(["codex", "--cli"])
    out = capsys.readouterr().out
    assert "chronicle-cli latest checkpoint" in out and "name: chronicle-cli" not in out
    assert list(home.iterdir()) == []


def test_unusable_setups_change_nothing(home, monkeypatch):
    with pytest.raises(SystemExit, match="no shell"):
        setup_cli.main(["claude-desktop", "--cli"])
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="not on PATH"):
        setup_cli.main(["claude-code", "--cli"])
    for arguments in (["--cli"], ["--cli", "--global"]):
        with pytest.raises(SystemExit):
            setup_cli.main(arguments)
    assert list(home.iterdir()) == []


def test_every_command_the_skill_teaches_parses():
    """The skill is the CLI's only documentation for agents, so it must not drift."""
    import re
    import shlex

    text = (Path(agent_cli.__file__).parent / "agent_skill" / "SKILL.md").read_text(encoding="utf-8")
    commands = re.findall(r"`chronicle-cli ([^`]+)`", text)
    assert len(commands) >= 10
    for command in commands:
        agent_cli._parser().parse_args(shlex.split(command))
