"""`chronicle setup AGENT --cli`: teach an agent chronicle-cli instead of MCP."""

import shutil
from pathlib import Path

from chronicle import config, setup_cli

_SKILL = Path(__file__).resolve().parent / "agent_skill" / "SKILL.md"


def _instructions() -> str:
    """The skill without its frontmatter, for agents that don't load skills."""
    return _SKILL.read_text(encoding="utf-8").split("---\n", 2)[2].strip()


def _install_skill(path: Path, dry_run: bool) -> str:
    text = _SKILL.read_text(encoding="utf-8")
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return f"The chronicle-cli skill in {path} is up to date."
    if dry_run:
        return f"Would write the chronicle-cli skill to {path}."
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        setup_cli._backup(path)
    path.write_text(text, encoding="utf-8")
    return f"Wrote the chronicle-cli skill to {path}."


def _reinstall_command() -> str:
    """Keeps the semantic extra: without it, a semantic-enabled setup stops working."""
    extra = "[semantic]" if config.semantic_enabled() else ""
    if setup_cli._is_clone(Path(setup_cli.__file__).resolve().parents[2]):
        return f'`uv tool install --editable ".{extra}" --force` in your clone'
    return f'`uv tool install "chronicle-memory{extra}" --force`'


def _has_chronicle(settings: object) -> bool:
    servers = settings.get("mcpServers") if isinstance(settings, dict) else None
    entry = servers.get("chronicle") if isinstance(servers, dict) else None
    # Chronicle's own repo ships a .mcp.json for its plugin; that isn't a setup.
    return entry is not None and "CLAUDE_PLUGIN_ROOT" not in str(entry)


def _mcp_notes(home: Path) -> list[str]:
    """Where Chronicle MCP is still configured; it is never removed for the user."""
    user = setup_cli._read_json(home / ".claude.json")
    folders = user.get("projects")
    local = folders.get(Path.cwd().as_posix()) if isinstance(folders, dict) else None
    scopes = {"user": user, "local": local, "project": setup_cli._read_json(Path.cwd() / ".mcp.json")}
    notes = [
        f"Chronicle MCP is still set up here ({scope} scope). To stop paying for both, run: "
        f"claude mcp remove --scope {scope} chronicle"
        for scope, settings in scopes.items() if _has_chronicle(settings)
    ]
    return notes + ["Check with /mcp in Claude Code that Chronicle MCP is off; a plugin can also add it."]


def setup_agent_cli(agent: str, dry_run: bool, hook: bool) -> list[str]:
    if agent == "claude-desktop":
        raise SystemExit("chronicle setup: Claude Desktop has no shell, so it needs MCP. Run it without --cli.")
    if shutil.which("chronicle-cli") is None:
        raise SystemExit(
            "chronicle setup: chronicle-cli is not on PATH; nothing was changed. "
            f"Reinstall Chronicle first: {_reinstall_command()}."
        )
    if agent != "claude-code":
        return [f"Paste this into the instructions file {agent} reads (for example AGENTS.md):", "", _instructions()]

    home = Path.home()
    lines = [_install_skill(home / ".claude" / "skills" / "chronicle-cli" / "SKILL.md", dry_run)]
    if hook:
        install_dir = Path(setup_cli.__file__).resolve().parents[2]
        command = setup_cli._recall_hook_command(None, install_dir)
        lines.append(setup_cli._merge_hook(home / ".claude" / "settings.json", command, dry_run))
    return lines + _mcp_notes(home)
