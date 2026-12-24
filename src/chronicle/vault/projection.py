"""Privacy-aware links, stable filenames, and scoped neighbor discovery."""
import json
import os
import re
from pathlib import Path

from chronicle.core.graph import build_graph_data, explicit_relations
from chronicle.vault.pages import DOCUMENTS, MEMORIES, build_pages, file_title, is_file, is_file_chunk
from chronicle.vault.paths import file_stem, inside_root, memory_stem, memory_title, project_dir, safe_name
from chronicle.vault.render import LinkTarget
from chronicle.vault.writer import is_generated


def page_id(path: Path) -> str | None:
    if not is_generated(path):
        return None
    with path.open(encoding='utf-8') as stream:
        header = stream.read(8192).split('\n---', 1)[0]
    for line in header.splitlines():
        if line.startswith('chronicle_id: '):
            try:
                value = json.loads(line.removeprefix('chronicle_id: '))
                return value if isinstance(value, str) else None
            except ValueError:
                return None
    return None


class StemIndex:
    """Scan each page directory once; validate only collisions and write targets."""
    def __init__(self, vault: Path, write_ids: set[str]):
        self.vault = vault
        self.scanned: dict[tuple[str, str], dict[str, list[Path]]] = {}
        self.write_ids = write_ids
        self.confirmed: dict[Path, str | None] = {}

    def _candidates(self, project: str, folder: str, id_: str) -> list[Path]:
        if (project, folder) not in self.scanned:
            self.scanned[project, folder] = self._scan(self.vault, project, folder)
        return sorted(self.scanned[project, folder].get(id_[:8].lower(), []))

    def _confirmed_id(self, path: Path) -> str | None:
        if path not in self.confirmed:
            self.confirmed[path] = page_id(path)
        return self.confirmed[path]

    @staticmethod
    def _scan(vault: Path, project: str, folder_name: str) -> dict[str, list[Path]]:
        folder = project_dir(vault, project) / folder_name
        if folder.resolve() != folder:
            raise ValueError(f'refusing symlinked {folder_name} folder: {folder}')
        candidates: dict[str, list[Path]] = {}
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    match = re.search(r'-([0-9a-fA-F]{8})\.md$', entry.name)
                    if not match:
                        continue
                    path = Path(entry.path)
                    if path.stem != safe_name(path.stem, 80):
                        continue
                    inside_root(vault, path)
                    if entry.is_symlink():
                        raise ValueError(f'refusing symlinked memory page: {path}')
                    if entry.is_file(follow_symlinks=False):
                        candidates.setdefault(match[1].lower(), []).append(path)
        except FileNotFoundError:
            pass
        return candidates

    def existing(self, page: dict) -> str | None:
        candidates = self._candidates(page['project'], page['_folder'], page['id'])
        for path in candidates:
            if len(candidates) > 1 or page['id'] in self.write_ids:
                if self._confirmed_id(path) != page['id']:
                    continue
            return path.stem
        return None

    def owned(self, project: str, folder: str, id_: str) -> list[Path]:
        return [path for path in self._candidates(project, folder, id_) if self._confirmed_id(path) == id_]


def mirrored_rows(service, ids, projects):
    ownership = service.repository.memory_projects(ids)
    allowed = [memory_id for memory_id, project in ownership.items() if project in projects]
    return service.repository.get_by_ids(allowed)


def inbound(service, projects, ids):
    return [relation for project in projects
            for relation in service.repository.inbound_relations(project, set(ids))]


def affected_memories(service, ids, projects, relations) -> dict[str, set[str]]:
    rows = mirrored_rows(service, ids, projects)
    affected = set(rows)
    for row in rows.values():
        affected.update(relation['target'] for relation in explicit_relations(service._serialize(row)))
    affected.update(source for source, _, target in relations if target in rows)
    ownership = service.repository.memory_projects(affected)
    result: dict[str, set[str]] = {}
    for memory_id, project in ownership.items():
        if project in projects:
            result.setdefault(project, set()).add(memory_id)
    return result


class Projection:
    """The pages of the selected projects, and where a link to any related memory goes."""
    def __init__(self, service, vault: Path, projects: list[str], selected: list[str], relations=None,
                 write_ids: set[str] | None = None):
        memories = {project: [service._serialize(row) for row in service.repository.all(project)]
                    for project in selected}
        records = {memory['id']: memory for rows in memories.values() for memory in rows}
        self.pages = {project: build_pages(rows) for project, rows in memories.items()}
        self.page_of = {id_: page for pages in self.pages.values() for page in pages for id_ in page['_ids']}
        if relations is None:
            relations = inbound(service, projects, records)
        targets = set(records)
        for page in self.page_of.values():
            page['_inbound'] = []
            targets.update(relation['target'] for relation in explicit_relations(page))
        for source, type_, target in relations:
            page = self.page_of.get(target)
            if page is None or (is_file(page) and source in page['_ids']):
                continue
            page['_inbound'].append({'source': source, 'type': type_})
            targets.add(source)
        ownership = service.repository.memory_projects(targets - records.keys())
        linked = self._linked_pages(service, [key for key, project in ownership.items() if project in projects])
        targets_of = {**linked, **self.page_of}
        written = {page['id'] for id_, page in self.page_of.items() if write_ids is None or id_ in write_ids}
        self._stems = StemIndex(vault, written)
        self.new_files: set[str] = set()
        self.links = {}
        for id_, page in targets_of.items():
            if page['id'] not in self.links:
                self.links[page['id']] = self._link(page)
            self.links[id_] = self.links[page['id']]
        for id_ in targets - self.links.keys():
            project = ownership.get(id_, 'unknown')
            gone = id_ in records or project in projects
            self.links[id_] = LinkTarget(project, None, '', gone=gone)
        self.removed = [records[id_] for id_ in write_ids or () if id_ in records and id_ not in self.page_of]

    @staticmethod
    def _linked_pages(service, ids: list[str]) -> dict[str, dict]:
        """Pages in other mirrored projects; a file needs all its chunks to know if it still has one."""
        rows = {}
        for id_, row in service.repository.get_by_ids(ids).items():
            memory = service._serialize(row)
            siblings = service.repository.get_by_source(row.source_id) if is_file_chunk(memory) else [row]
            rows.update({sibling.id: service._serialize(sibling) for sibling in siblings})
        return {id_: page for page in build_pages(list(rows.values())) for id_ in page['_ids']}

    def _link(self, page: dict) -> LinkTarget:
        title = file_title(page['source']) if is_file(page) else memory_title(page['content'])
        stem = self._stems.existing(page)
        if stem is None and is_file(page):
            self.new_files.add(page['id'])
            stem = file_stem(title, page['id'])
        elif stem is None:
            stem = memory_stem(page['type'], page['content'], page['id'])
        return LinkTarget(page['project'], stem, title, page['_folder'])

    def removed_paths(self, project: str) -> list[Path]:
        """Pages of changed memories that no longer have one, such as a retracted memory."""
        paths = set()
        for memory in self.removed:
            if memory['project'] == project:
                paths.update(self._stems.owned(project, MEMORIES, memory['id']))
                if is_file_chunk(memory):
                    paths.update(self._stems.owned(project, DOCUMENTS, memory['source_id']))
        return sorted(paths)

    def add_similarity(self, service, project: str) -> None:
        neighbors: dict[str, set[str]] = {}
        for edge in build_graph_data(service.get_all_with_vectors(project))['edges']:
            source, target = self.page_of.get(edge['source']), self.page_of.get(edge['target'])
            if edge['kind'] == 'semantic' and source and target and source is not target:
                neighbors.setdefault(source['id'], set()).add(target['id'])
                neighbors.setdefault(target['id'], set()).add(source['id'])
        for page in self.pages[project]:
            page['_similar'] = sorted(neighbors.get(page['id'], ()))
