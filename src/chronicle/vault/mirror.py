"""Rebuildable Obsidian projection of explicitly opted-in projects."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path

from chronicle import config, registry
from chronicle.core.repository import HIDDEN_STATUSES
from chronicle.vault import catalog, settings
from chronicle.vault.paths import chronicle_root, inside_root, memory_file, project_dir, project_folder_name, safe_name
from chronicle.vault.projection import Projection, affected_memories, inbound
from chronicle.vault.render import render_index, render_log, render_memory, render_project
from chronicle.vault.state import read_status, record_status
from chronicle.vault.writer import delete_page, is_generated, write_page


@dataclass
class SyncResult:
    project: str
    written: int = 0
    unchanged: int = 0
    deleted: int = 0
    skipped: list[str] = field(default_factory=list)
    error: str | None = None

    def raise_for_error(self) -> None:
        if self.error is not None:
            raise RuntimeError(self.error)


def _folder(vault: Path, project: str) -> Path:
    expected = chronicle_root(vault) / project_folder_name(project)
    resolved = project_dir(vault, project)
    if resolved != expected:
        raise ValueError(f'refusing symlinked project folder: {expected}')
    return resolved


def _files(vault: Path, folder: Path):
    for current, directories, filenames in os.walk(folder, followlinks=False):
        directories[:] = [name for name in directories
                          if name != 'topics' and not (Path(current) / name).is_symlink()]
        for name in sorted(filenames):
            path = Path(current) / name
            inside_root(vault, path)
            if path.is_symlink():
                raise ValueError(f'refusing symlinked page: {path}')
            yield path


def _prune_legacy_folder(vault: Path, project: str) -> int:
    """Remove only this project's marked pages from its former uppercase folder."""
    name = safe_name(project, 80)
    if name != project or name == project_folder_name(project):
        return 0
    folder = chronicle_root(vault) / name
    if folder.is_symlink():
        raise ValueError(f'refusing symlinked legacy project folder: {folder}')
    deleted = 0
    for path in _files(vault, folder):
        if not is_generated(path):
            continue
        with path.open(encoding='utf-8') as stream:
            header = stream.read(8192).split('\n---', 1)[0]
        if f'project: {json.dumps(project, ensure_ascii=True)}' in header.splitlines():
            deleted += int(delete_page(vault, path))
    return deleted


class VaultMirror:
    def __init__(self, service):
        self.service = service

    def _vault(self) -> Path | None:
        vault = settings.vault_path()
        if vault is not None and not vault.is_dir():
            raise FileNotFoundError(f'vault folder unavailable: {vault}')
        return vault.resolve() if vault is not None else None

    def _write(self, vault: Path, path: Path, text: str, result: SyncResult) -> None:
        if path.is_symlink():
            raise ValueError(f'refusing symlinked page: {path}')
        path = inside_root(vault, path)
        previous = path.read_text(encoding='utf-8') if path.exists() and is_generated(path) else None
        if not write_page(vault, path, text):
            result.skipped.append(str(path))
        elif previous == text:
            result.unchanged += 1
        else:
            result.written += 1

    def _render(self, vault: Path, project: str, projection: Projection,
                result: SyncResult, ids: set[str] | None = None) -> None:
        folder = _folder(vault, project)
        for path in projection.removed_paths(project):
            result.deleted += int(delete_page(vault, path))
        pages, links = projection.pages[project], projection.links
        for memory in pages:
            if ids is not None and not memory['_ids'] & ids and memory['id'] not in projection.new_files:
                continue
            path = memory_file(vault, project, links[memory['id']].stem, memory['_folder'])
            text = render_memory(memory, links, vault)
            if ids is not None and path.exists() and is_generated(path):
                # Keep the last sync's semantic graph until the next explicit sync.
                previous = path.read_text(encoding='utf-8').rsplit('\n\n## Links\n\n', 1)[-1]
                text += ''.join(line + '\n' for line in previous.splitlines()
                                if line.startswith('similar: ') and line not in text.splitlines())
            self._write(vault, path, text, result)
        self._write(vault, folder / f'{project_folder_name(project)}.md',
                    render_project(project, self._overview(project), pages, vault, links), result)
        self._write(vault, folder / 'log.md', render_log(project, pages, links), result)

    def on_memories_changed(self, ids: list[str]) -> None:
        try:
            if settings.vault_path() is None:
                return
            projects = settings.vault_projects()
            if not projects:
                return
            targets = self.service.repository.project_memory_ids(projects)
            relations = inbound(self.service, projects, targets)
            affected = affected_memories(self.service, ids, projects, relations)
            if not affected:
                return
            vault = self._vault()
            for project in affected:
                _folder(vault, project)
            write_ids = set().union(*affected.values())
            projection = Projection(self.service, vault, projects, list(affected), relations, write_ids)
            if projection.removed and settings.similarity_links():
                # Any page may carry a similarity link that names the removed one.
                for project in affected:
                    self.sync_project(project)
                return
            skipped = []
            for project, memory_ids in affected.items():
                result = SyncResult(project)
                self._render(vault, project, projection, result, memory_ids)
                skipped.extend(result.skipped)
            if (chronicle_root(vault) / 'index.md').exists():  # created by the first sync
                index = SyncResult('index')
                self._index(vault, index)
                skipped.extend(index.skipped)
            record_status(affected, skipped, refresh=True)
        except Exception as error:
            record_status(error=error, refresh=True)

    def add_project(self, project: str) -> SyncResult:
        if settings.vault_path() is None:
            raise ValueError('no vault configured; run chronicle vault set <path> first')
        if not self.service.repository.project_exists(project) and project not in registry.list_projects():
            raise ValueError(f'project does not exist: {project}')
        settings.add_project(project)
        return self.sync_project(project)

    def require_mirrored(self, project: str) -> None:
        if not settings.is_mirrored(project):
            raise ValueError(f'project is not opted in to vault: {project}')

    def sync_project(self, project: str) -> SyncResult:
        result = SyncResult(project)
        try:
            self.require_mirrored(project)
            vault = self._vault()
            folder = _folder(vault, project)
            projection = Projection(self.service, vault, settings.vault_projects(), [project])
            if settings.similarity_links() and config.semantic_enabled():
                projection.add_similarity(self.service, project)
            expected = {folder / f'{project_folder_name(project)}.md', folder / 'log.md', folder / 'files.md'}
            expected.update(memory_file(vault, project, projection.links[page['id']].stem, page['_folder'])
                            for page in projection.pages[project])
            self._render(vault, project, projection, result)
            entries, truncated = catalog.list_files(project, documents_only=True)
            self._write(vault, folder / 'files.md', catalog.render_files(project, entries, truncated), result)
            self._index(vault, result)
            for path in _files(vault, folder):
                if not is_generated(path):
                    result.skipped.append(str(path))
                elif path not in expected:
                    result.deleted += int(delete_page(vault, path))
            result.deleted += _prune_legacy_folder(vault, project)
            result.skipped = sorted(set(result.skipped))
            record_status([project], result.skipped)
        except Exception as error:
            result.error = str(error)
            record_status(skipped=result.skipped, error=error)
        return result

    def _overview(self, project: str) -> str | None:
        """The project's overview, also when it was saved as a plain memory with no name."""
        overview = self.service.get_document(project, project)
        if overview is None or overview['status'] in HIDDEN_STATUSES:
            overview = self.service.get_latest(project, 'overview')
        return overview['content'] if overview else None

    def _index(self, vault: Path, result: SyncResult) -> None:
        projects = []
        for project in settings.vault_projects():
            overview = self._overview(project)
            summary = overview.splitlines()[0].lstrip('# ') if overview else ''
            projects.append((project, summary))
        self._write(vault, chronicle_root(vault) / 'index.md', render_index(projects), result)

    def sync_all(self) -> list[SyncResult]:
        record_status()
        results = []
        last_error = None
        for project in settings.vault_projects():
            results.append(self.sync_project(project))
            last_error = results[-1].error or last_error
        if results:
            skipped = [path for result in results for path in result.skipped]
            record_status(skipped=skipped, error=RuntimeError(last_error) if last_error else None)
        return results

    def remove_project(self, project: str) -> int:
        result = SyncResult(project)
        try:
            settings.remove_project(project)
            vault = self._vault()
            if vault is not None:
                folder = _folder(vault, project)
                for path in _files(vault, folder):
                    if delete_page(vault, path):
                        result.deleted += 1
                    else:
                        result.skipped.append(str(path))
                self._remove_empty_dirs(folder)
            if vault is not None:
                self._index(vault, result)
            record_status(skipped=result.skipped)
        except Exception as error:
            failure = RuntimeError(f"generated files could not be deleted for project {project}: {error}")
            record_status(skipped=result.skipped, error=failure)
            raise failure from error
        return result.deleted

    @staticmethod
    def _remove_empty_dirs(folder: Path) -> None:
        for current, directories, filenames in os.walk(folder, topdown=False, followlinks=False):
            path = Path(current)
            if 'topics' in path.relative_to(folder).parts or path.is_symlink():
                continue
            if not any(path.iterdir()):
                path.rmdir()

    def status(self) -> dict:
        data = read_status()
        vault = settings.vault_path()
        data.update(vault=str(vault) if vault is not None else None, projects={})
        if vault is not None:
            for project in settings.vault_projects():
                try:
                    data['projects'][project] = sum(is_generated(path) for path in _files(vault, _folder(vault, project)))
                except Exception as error:
                    record_status(error=error)
                    data['last_error'] = str(error)
        return data


def mirror_for(service) -> VaultMirror:
    """Reuse the wired mirror, or construct one for a service without observers."""
    for observer in service.observers:
        mirror = getattr(observer, '__self__', None)
        if isinstance(mirror, VaultMirror):
            return mirror
    return VaultMirror(service)
