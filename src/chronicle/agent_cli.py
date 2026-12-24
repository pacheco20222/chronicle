"""`chronicle-cli`: Chronicle's memories for AI agents that have a shell.

One command per run, short text output. Admin commands stay in `chronicle`.
Must not import `chronicle.server`: loading the MCP stack takes seconds.
"""

import argparse
import json
import sys
from collections.abc import Callable

from chronicle import agent_format, application, config, project_resolution, registry
from chronicle.console import is_interactive, use_utf8_output
from chronicle.core.runtime import get_runtime
from chronicle.core.service import MemoryService

_FILE_LIMIT = 50
_READ_CHARS = 8000
_COMMANDS = """\
search QUERY [--type T] [-k N] [--semantic] [--all-projects]
get ID | latest TYPE | doc get NAME | scopes
add TYPE [--source S] [--replaces ID]    text from stdin or --file F
edit ID | doc set NAME --type T          text from stdin or --file F
status ID active|resolved|deleted|wrong
files [QUERY] | read PATH [--offset N]
All take --project NAME and --json. Details: chronicle-cli COMMAND --help"""

Result = tuple[str, object]  # the text to print, and the same data for --json


def _project(service: MemoryService, args) -> str:
    """The project to work in; a mistyped --project must not create a new one."""
    if args.project is None:
        return config.get_project()
    known = {scope["path"] for scope in service.list_scopes()} | registry.list_projects().keys()
    if args.project not in known:
        raise ValueError(f"no project '{args.project}'. Known: {', '.join(sorted(known)) or 'none'}")
    return args.project


def _read_content(path: str | None) -> str:
    if path is not None:
        from chronicle.documents import read_text_file

        text = read_text_file(path)
    elif is_interactive():
        raise ValueError("no text given: pipe it in, or pass --file PATH")
    else:
        try:
            text = sys.stdin.buffer.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("the piped text is not UTF-8: save it to a file and pass --file PATH") from None
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise ValueError("the text is empty: pipe it in, or pass --file PATH")
    return text


def _overview(service: MemoryService, args) -> Result:
    project = config.get_project()
    checkpoint = application.get_latest(service, "checkpoint", project)
    latest = None
    if checkpoint:
        latest = {key: value for key, value in agent_format.summary(checkpoint, "").items() if key != "snippet"}
    line = f"{latest['id']} {latest['date']} {latest['title']}" if latest else "none"
    text = f"Project: {project}\nLatest checkpoint: {line}\n\n{_COMMANDS}"
    return text, {"project": project, "latest_checkpoint": latest}


def _search(service: MemoryService, args) -> Result:
    if args.semantic and not config.semantic_enabled():
        raise ValueError("semantic search is off: search without --semantic, or run `chronicle semantic enable`")
    options = {"type_": args.type, "k": args.k, "semantic": args.semantic}
    if args.all_projects:
        found = application.search_all_projects(service, args.query, **options)
    else:
        found = application.search(service, args.query, scope_path=_project(service, args), **options)
    text = agent_format.search_results(found, args.query, show_project=args.all_projects)
    return text, [agent_format.summary(memory, args.query) for memory in found]


def _get(service: MemoryService, args) -> Result:
    project = None if args.all_projects else _project(service, args)
    memory = application.find_memory(service, args.id, project)
    return agent_format.full_memory(memory), memory


def _latest(service: MemoryService, args) -> Result:
    project = _project(service, args)
    memory = application.get_latest(service, args.type, project)
    if memory is None:
        raise ValueError(f"no {args.type} saved in project '{project}'")
    return agent_format.full_memory(memory), memory


def _saved(action: str, saved: dict) -> Result:
    text = f"{action} {agent_format.short_id(saved)} {saved['type']} in project {saved['project']}"
    return text, {key: saved[key] for key in ("id", "project", "type")}


def _add(service: MemoryService, args) -> Result:
    project = _project(service, args)
    replaced = application.find_memory(service, args.replaces, project)["id"] if args.replaces else None
    saved = application.add_memory(
        service, _read_content(args.file), args.type, supersedes=replaced, scope_path=project, source=args.source,
    )
    return _saved("Saved", saved)


def _edit(service: MemoryService, args) -> Result:
    memory = application.find_memory(service, args.id, _project(service, args))
    application.edit_memory(service, memory["id"], _read_content(args.file))
    return _saved("Edited", memory)


def _status(service: MemoryService, args) -> Result:
    memory = application.find_memory(service, args.id, _project(service, args))
    changed = application.set_status(service, memory["id"], args.status)
    return f"{agent_format.short_id(memory)} is now {args.status}", changed


def _doc_get(service: MemoryService, args) -> Result:
    project = _project(service, args)
    document = application.get_document(service, args.name, project)
    if document is None:
        raise ValueError(f"no document '{args.name}' in project '{project}'")
    return agent_format.full_memory(document), document


def _doc_set(service: MemoryService, args) -> Result:
    project = _project(service, args)
    saved = application.set_document(service, args.name, _read_content(args.file), args.type, scope_path=project)
    return _saved("Saved", saved)


def _files(service: MemoryService, args) -> Result:
    result = application.list_files(args.query, _project(service, args), _FILE_LIMIT)
    return agent_format.file_list(result), result


def _read(service: MemoryService, args) -> Result:
    result = application.read_file(args.path, _project(service, args), args.offset, args.max_chars)
    return agent_format.file_page(result), result


def _scopes(service: MemoryService, args) -> Result:
    scopes = service.list_scopes()
    return "\n".join(scope["path"] for scope in scopes) or "No projects.", scopes


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _add_command(commands, name: str, run: Callable, summary: str, all_projects: bool = False):
    command = commands.add_parser(name, help=summary, description=summary)
    command.set_defaults(run=run)
    command.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print JSON")
    scope = command.add_mutually_exclusive_group()
    scope.add_argument("--project", help="another project or scope path (default: this folder's)")
    if all_projects:
        scope.add_argument("--all-projects", action="store_true", help="look in every project")
    return command


def _parser() -> argparse.ArgumentParser:
    types, statuses = sorted(config.VALID_TYPES), sorted(config.VALID_STATUSES)
    parser = argparse.ArgumentParser(prog="chronicle-cli", description="Chronicle memories for AI agents.")
    parser.set_defaults(run=_overview)
    parser.add_argument("--json", action="store_true", help="print JSON")
    commands = parser.add_subparsers(metavar="COMMAND")

    search = _add_command(commands, "search", _search, "find memories by keyword", all_projects=True)
    search.add_argument("query")
    search.add_argument("--type", choices=types)
    search.add_argument("-k", type=_positive, default=5, help="how many results (default 5)")
    search.add_argument("--semantic", action="store_true", help="also match by meaning (slower)")

    get = _add_command(commands, "get", _get, "print one memory in full", all_projects=True)
    get.add_argument("id")

    latest = _add_command(commands, "latest", _latest, "print the newest memory of a type")
    latest.add_argument("type", choices=types)

    add = _add_command(commands, "add", _add, "save a memory from stdin or --file")
    add.add_argument("type", choices=types)
    add.add_argument("--file")
    add.add_argument("--source", help="file or URL this came from")
    add.add_argument("--replaces", metavar="ID", help="memory this one supersedes")

    edit = _add_command(commands, "edit", _edit, "fix a typo in place; use add --replaces when the facts changed")
    edit.add_argument("id")
    edit.add_argument("--file")

    status = _add_command(commands, "status", _status, "change a memory's status")
    status.add_argument("id")
    status.add_argument("status", choices=statuses)

    doc = commands.add_parser("doc", help="get or set a named document").add_subparsers(metavar="ACTION", required=True)
    doc_get = _add_command(doc, "get", _doc_get, "print a named document")
    doc_get.add_argument("name")
    doc_set = _add_command(doc, "set", _doc_set, "replace a named document from stdin or --file")
    doc_set.add_argument("name")
    doc_set.add_argument("--type", choices=types, required=True)
    doc_set.add_argument("--file")

    files = _add_command(commands, "files", _files, "list documents in the project folder")
    files.add_argument("query", nargs="?")

    read = _add_command(commands, "read", _read, "print a project document, one page at a time")
    read.add_argument("path")
    read.add_argument("--offset", type=int, default=0)
    read.add_argument("--max-chars", type=_positive, default=_READ_CHARS)

    _add_command(commands, "scopes", _scopes, "list every project and scope")
    return parser


def _explain(error: Exception) -> str | None:
    """What to tell the agent, or None for an unexpected error (a bug)."""
    from chronicle import services

    if isinstance(error, project_resolution.ProjectNotFoundError):
        return f"{error}\nIn a shell, use `chronicle register NAME` instead of memory_register_project."
    if services.is_connection_failure(error) and not services.qdrant_is_reachable():
        return services.qdrant_down_message()
    if isinstance(error, (ValueError, RuntimeError, OSError, registry.RegistryError)):
        return str(error)
    return None


def main(argv: list[str] | None = None) -> None:
    use_utf8_output()
    args = _parser().parse_args(argv)
    try:
        text, data = args.run(get_runtime(), args)
    except Exception as error:
        message = _explain(error)
        if message is None:
            raise
        raise SystemExit(f"chronicle-cli: {message}") from None
    print(json.dumps(data, ensure_ascii=False) if args.json else text)
    notice = project_resolution.take_registration_notice()
    if notice is not None:
        print(f"[Chronicle] {notice}", file=sys.stderr)


if __name__ == "__main__":
    main()
