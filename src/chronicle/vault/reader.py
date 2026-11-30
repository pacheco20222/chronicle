"""Project-isolated document reads with character-based paging."""

from pathlib import Path

from chronicle import documents, registry
from chronicle.import_cli import SKIP_DIRS


_NOT_PROJECT_FILE = "not a file in this project's folders"


def _resolve_candidate(candidate: Path, project: str, roots: list[tuple[Path, str]]):
    resolved = candidate.resolve()
    containing = [(root, owner) for root, owner in roots if resolved.is_relative_to(root)]
    if not containing:
        return None
    root, owner = max(containing, key=lambda item: len(item[0].parts))
    if owner != project:
        return None
    relative = resolved.relative_to(root)
    if any(part.startswith('.') or part in SKIP_DIRS for part in relative.parts):
        return None
    # Apply the walk rules to the supplied spelling as well as the symlink target.
    # This conservative second check also refuses spellings through hidden or
    # skipped directories even when they resolve elsewhere.
    if candidate.is_relative_to(root) and any(
        part.startswith('.') or part in SKIP_DIRS
        for part in candidate.relative_to(root).parts if part not in {'.', '..'}
    ):
        return None
    if not resolved.is_file():
        return None
    if resolved.suffix.lower() not in documents.TEXT_EXTENSIONS | documents.DOCUMENT_EXTENSIONS:
        return None
    return resolved, relative.as_posix()


def resolve_project_file(project: str, path: str) -> tuple[Path, str]:
    """Resolve a supported file owned by the most specific registered project root."""
    try:
        roots = [(Path(folder).resolve(), owner)
                 for owner, folders in registry.list_projects().items() for folder in folders]
        supplied = Path(path)
        candidates = ([supplied] if supplied.is_absolute() else
                      [root / supplied for root, owner in roots if owner == project])
        for candidate in candidates:
            try:
                match = _resolve_candidate(candidate, project, roots)
            except (OSError, RuntimeError, ValueError):
                continue
            if match is not None:
                return match
    except (OSError, RuntimeError, ValueError):
        raise ValueError(_NOT_PROJECT_FILE) from None
    raise ValueError(_NOT_PROJECT_FILE)


def read_project_file(
    project: str, path: str, offset: int = 0, max_chars: int = 20000,
) -> dict:
    """Read a document as data, returning at most max_chars characters."""
    if offset < 0:
        raise ValueError('offset must be non-negative')
    if not 1 <= max_chars <= 50000:
        raise ValueError('max_chars must be between 1 and 50000')
    resolved, relative = resolve_project_file(project, path)
    text = documents.read_document_text_cached(resolved)
    end = offset + max_chars
    return {'project': project, 'path': relative, 'text': text[offset:end],
            'offset': offset, 'next_offset': end if end < len(text) else None,
            'total_chars': len(text)}
