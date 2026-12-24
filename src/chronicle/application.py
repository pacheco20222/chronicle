"""Memory operations shared by the MCP tools and chronicle-cli.

Clients only parse input and format output; project resolution, validation,
embedding and lookup rules live here.
"""

from pathlib import Path

from chronicle import config, embeddings
from chronicle.core.service import MemoryService

_MAX_LISTED_MATCHES = 10


def current_project(scope_path: str | None) -> str:
    return scope_path if scope_path is not None else config.get_project()


def _query_vector(query: str, semantic: bool) -> list[float]:
    return embeddings.embed_or_empty(query) if semantic else []


def add_memory(
    service: MemoryService,
    content: str,
    type_: str,
    *,
    supersedes: str | None = None,
    confidence: float | None = None,
    extraction_method: str | None = None,
    scope_path: str | None = None,
    source: str | None = None,
) -> dict:
    project = current_project(scope_path)
    config.validate_type(type_)
    source = source if source and source.strip() else None
    if source is not None and not source.startswith(("http://", "https://")):
        source = str(Path(source).expanduser().resolve())
    vector = embeddings.embed_or_empty(content)
    memory_id = service.add_memory(
        vector,
        content,
        project,
        type_,
        supersedes=supersedes,
        confidence=confidence,
        extraction_method=extraction_method,
        source=source,
        source_kind="reference",
    )
    return {
        "id": memory_id,
        "project": project,
        "type": type_,
        "content": content,
        "supersedes": supersedes,
        "confidence": confidence,
        "extraction_method": extraction_method,
        "source": source,
        "source_kind": "reference" if source is not None else None,
    }


def edit_memory(service: MemoryService, memory_id: str, content: str) -> dict:
    service.edit_memory(memory_id, content, embeddings.embed_or_empty(content))
    return {"id": memory_id, "content": content}


def set_status(service: MemoryService, memory_id: str, status: str) -> dict:
    config.validate_status(status)
    service.set_status(memory_id, status)
    return {"id": memory_id, "status": status}


def search(
    service: MemoryService,
    query: str,
    *,
    type_: str | None = None,
    k: int = 5,
    max_tokens: int | None = None,
    include_linked: bool = False,
    scope_path: str | None = None,
    semantic: bool = True,
) -> list[dict]:
    project = current_project(scope_path)
    if type_ == "checkpoint":
        # Checkpoints are a timeline, not a topic: newest first, query ignored.
        return service.get_recent(project, "checkpoint", k=k)
    return service.search(
        _query_vector(query, semantic),
        project,
        query_text=query,
        type_=type_,
        k=k,
        max_tokens=max_tokens,
        include_linked=include_linked,
    )


def search_all_projects(
    service: MemoryService,
    query: str,
    *,
    type_: str | None = None,
    k: int = 5,
    max_tokens: int | None = None,
    include_linked: bool = False,
    semantic: bool = True,
) -> list[dict]:
    return service.search_global(
        _query_vector(query, semantic),
        query_text=query,
        type_=type_,
        k=k,
        max_tokens=max_tokens,
        include_linked=include_linked,
    )


def set_document(
    service: MemoryService,
    slug: str,
    content: str,
    type_: str,
    *,
    confidence: float | None = None,
    extraction_method: str | None = None,
    scope_path: str | None = None,
) -> dict:
    if scope_path:
        service.vector_index.connect()  # fail before creating the scope
        project = service.repository.get_or_create_scope(scope_path).path
    else:
        project = config.get_project()
    config.validate_type(type_)
    vector = embeddings.embed_or_empty(content)
    document_id = service.set_document(
        vector,
        content,
        project,
        slug,
        type_,
        confidence=confidence,
        extraction_method=extraction_method,
    )
    return {
        "id": document_id,
        "project": project,
        "slug": slug,
        "type": type_,
        "content": content,
        "confidence": confidence,
        "extraction_method": extraction_method,
    }


def get_document(service: MemoryService, slug: str, scope_path: str | None = None) -> dict | None:
    if not scope_path:
        return service.get_document(config.get_project(), slug)
    scope = service.repository.get_scope_by_path(scope_path)
    if scope is None:
        return None
    document = service.get_document(scope.path, slug)
    if document is None and slug == scope_path:
        # A registered project keeps its core keyed by its bare name
        # regardless of where it's been reparented in the scope tree
        # (config.get_project() always resolves to the bare name) —
        # fall back to that convention when the full-path lookup misses.
        document = service.get_document(scope.name, scope.name)
    return document


def get_latest(service: MemoryService, type_: str, scope_path: str | None = None) -> dict | None:
    project = current_project(scope_path)
    config.validate_type(type_)
    return service.get_latest(project, type_)


def find_memory(service: MemoryService, id_prefix: str, project: str | None) -> dict:
    """The one memory whose ID starts with `id_prefix`.

    `project=None` looks in every project; otherwise a memory of another
    project is refused, never returned.
    """
    matches = service.find_by_id_prefix(id_prefix, project, _MAX_LISTED_MATCHES)
    if len(matches) == 1:
        return matches[0]
    if matches:
        listed = ", ".join(match["id"][:13] for match in matches)
        raise ValueError(f"ID '{id_prefix}' matches several memories: {listed}. Use more characters.")
    if project is not None:
        elsewhere = service.find_by_id_prefix(id_prefix, None, 1)
        if elsewhere:
            raise ValueError(
                f"memory '{id_prefix}' belongs to project '{elsewhere[0]['project']}', not '{project}'"
            )
    raise ValueError(f"no memory found with ID '{id_prefix}'")


def list_files(query: str | None, scope_path: str | None, limit: int) -> dict:
    from chronicle.vault import catalog

    if not 0 <= limit <= 2000:
        raise ValueError("limit must be between 0 and 2000")
    project = current_project(scope_path)
    entries, truncated = catalog.list_files(project, query, limit=limit)
    files = [
        {
            "folder": entry.folder,
            "path": entry.relative_path,
            "absolute_path": entry.absolute_path,
            "size": entry.size,
            "modified": entry.modified,
        }
        for entry in entries
    ]
    return {"project": project, "files": files, "truncated": truncated}


def read_file(path: str, scope_path: str | None, offset: int, max_chars: int) -> dict:
    from chronicle.vault import reader

    return reader.read_project_file(current_project(scope_path), path, offset, max_chars)
