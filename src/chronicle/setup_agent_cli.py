"""`chronicle setup AGENT --cli`: teach an agent chronicle-cli instead of MCP."""

import shutil
from pathlib import Path

from chronicle import setup_cli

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


def _mcp_notes(home: Path) -> list[str]:
    """Where Chronicle MCP is still configured; it is never removed for the user."""
    notes = []
    places = (
        (home / ".claude.json", "claude mcp remove --scope user chronicle"),
        (Path.cwd() / ".mcp.json", "claude mcp remove --scope project chronicle"),
    )
    for path, command in places:
        servers = setup_cli._read_json(path).get("mcpServers")
        if isinstance(servers, dict) and "chronicle" in servers:
            notes.append(f"Chronicle MCP is still configured in {path}. To stop paying for both, run: {command}")
    return notes


def setup_agent_cli(agent: str, dry_run: bool, hook: bool) -> list[str]:
    if agent == "claude-desktop":
        raise SystemExit("chronicle setup: Claude Desktop has no shell, so it needs MCP. Run it without --cli.")
    if shutil.which("chronicle-cli") is None:
        raise SystemExit(
            "chronicle setup: chronicle-cli is not on PATH; nothing was changed. Reinstall Chronicle "
            "first: `uv tool install --editable . --force` in your clone, or "
            "`uv tool upgrade chronicle-memory`."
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
