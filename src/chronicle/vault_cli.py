"""Command-line access to the rebuildable vault mirror."""

import argparse
from dataclasses import asdict
from pathlib import Path
import sys

from chronicle import registry
from chronicle.core.runtime import get_runtime
from chronicle.vault import settings
from chronicle.vault.mirror import mirror_for

_ADD_PROJECT_HINT = (
    "No projects mirrored yet: run `chronicle vault add <project>` "
    "(or `chronicle vault add` inside a registered project folder)."
)


def _print_result(result) -> None:
    result.raise_for_error()
    data = asdict(result)
    line = (f"{data['project']}: {data['written']} written, "
            f"{data['unchanged']} unchanged, {data['deleted']} deleted")
    if data['skipped']:
        line += f", {len(data['skipped'])} skipped"
    print(line)


def _print_status(data: dict) -> None:
    print(f"Vault: {data['vault'] or 'not configured'}")
    if data['vault'] and not data['projects']:
        print('Mirrored projects: none')
        print(_ADD_PROJECT_HINT)
    for project, count in data['projects'].items():
        print(f"{project}: {count} pages")
    for key in ('last_sync', 'last_refresh', 'last_error'):
        print(f"{key}: {data.get(key)}")
    skipped = sorted(set(data.get('skipped_user_files', []))
                     | set(data.get('last_refresh_skipped_user_files', [])))
    if skipped:
        print('Skipped user files:')
        for path in skipped:
            print(path)


def _project_name(args) -> str:
    """The named project, or the one registered for the current folder."""
    if args.project:
        return args.project
    name = registry.lookup(Path.cwd())
    if not name:
        raise ValueError(
            "no project given and this folder isn't a registered project; "
            f"run `chronicle vault {args.command} PROJECT` or `chronicle register --project NAME` first"
        )
    return name


def _run(args) -> None:
    if args.command == 'set':
        print(f"Vault: {settings.set_vault_path(Path(args.path))}")
        if not settings.vault_projects():
            print(_ADD_PROJECT_HINT)
        return
    mirror = mirror_for(get_runtime())
    if args.command == 'status':
        _print_status(mirror.status())
        return
    if args.command == 'add':
        _print_result(mirror.add_project(_project_name(args)))
    elif args.command == 'remove':
        project = _project_name(args)
        print(f'{project}: {mirror.remove_project(project)} deleted')
    else:
        results = [mirror.sync_project(args.project)] if args.project is not None else mirror.sync_all()
        if not results:
            print(_ADD_PROJECT_HINT)
        for result in results:
            _print_result(result)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog='chronicle vault')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('set', help='set the vault folder').add_argument('path')
    for command in ('add', 'remove'):
        commands.add_parser(command, help=f'{command} a mirrored project (default: the current folder)').add_argument('project', nargs='?')
    commands.add_parser('status', help='show mirror status and diagnostics')
    commands.add_parser('sync', help='rebuild mirrored pages').add_argument('project', nargs='?')
    args = parser.parse_args(argv)
    try:
        _run(args)
    except (ValueError, OSError, RuntimeError, registry.RegistryError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from error
