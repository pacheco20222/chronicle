import argparse
import hashlib
import os
import sys
from pathlib import Path

from chronicle import config, documents, embeddings
from chronicle.core.runtime import get_runtime
from chronicle.documents import read_text_file


_DOCS_CHUNK_MAX_CHARS = 6000  # ~1500 tokens at ~4 chars/token


def _chunk_text(text: str, max_chars: int = 24000) -> list[str]:
    # ~6000 tokens at ~4 chars/token, same proportional safety margin
    # the original 6000-char/2048-token design used, scaled to
    # fastembed's 8192-token window.
    paragraphs = [p for p in text.split("\n\n") if p.strip()]
    chunks = []
    current = ""
    for paragraph in paragraphs:
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) > max_chars and current:
            chunks.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


# Folders full of third-party or generated text, never a project's own notes.
SKIP_DIRS = {"node_modules", "__pycache__", "site-packages", "venv", "dist", "build", "graphify-out"}


def _collect_files(path: str) -> list[str]:
    file_paths = []
    for current_root, directories, filenames in os.walk(os.path.abspath(path)):
        directories[:] = sorted(
            name for name in directories if not name.startswith(".") and name not in SKIP_DIRS
        )
        for name in sorted(filenames):
            suffix = os.path.splitext(name)[1]
            if name.startswith(".") or (
                suffix not in documents.TEXT_EXTENSIONS
                and suffix.lower() not in documents.DOCUMENT_EXTENSIONS
            ):
                continue
            file_paths.append(os.path.abspath(os.path.join(current_root, name)))
    return file_paths


def import_directory(
    service, path: str, project: str, type_: str, progress=None,
) -> tuple[int, int, int, int]:
    """Import text/documents; return (scanned, ingested, unchanged, skipped).

    Unchanged documents are checked before conversion. Progress includes skipped
    files and is called once up front and after every file.
    """
    file_paths = _collect_files(path)
    available = documents.documents_available()
    unavailable = sum(documents.is_document(file_path) for file_path in file_paths) if not available else 0
    if unavailable:
        print(
            f"Skipped {unavailable} PDF/Office files; install the documents extra: "
            'pip install "chronicle-memory[documents]"', file=sys.stderr,
        )
    ingested = skipped = 0
    with service.batch_notifications():
        if progress:
            progress(0, len(file_paths))
        for done, file_path in enumerate(file_paths, start=1):
            if not available and documents.is_document(file_path):
                skipped += 1
            else:
                try:
                    ingested += int(_import_file(service, file_path, project, type_))
                except documents.DocumentError as error:
                    print(f"Skipped {file_path}: {error}", file=sys.stderr)
                    skipped += 1
            if progress:
                progress(done, len(file_paths))
    return len(file_paths), ingested, len(file_paths) - ingested - skipped, skipped


def _document_title(path: Path) -> str:
    try:
        with path.open("rb") as file:
            bytes_hash = hashlib.file_digest(file, "sha256").hexdigest()
    except OSError as error:
        raise documents.DocumentError(f"Could not read {path}: {error}") from error
    version = documents.converter_version()
    return f"{path.name} sha256:{bytes_hash[:16]} markitdown:{version}"


def _import_file(service, file_path: str, project: str, type_: str) -> bool:
    path = Path(file_path)
    if documents.is_document(path):
        episode_title = _document_title(path)
        content = None
    else:
        content = read_text_file(file_path)
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        episode_title = f"{path.name} sha256:{content_hash[:16]}"
    active_chunks = service.repository.get_active_by_source_locator_all(project, file_path)
    if active_chunks and active_chunks[0].episode_record and active_chunks[0].episode_record.title == episode_title:
        return False
    if content is None:
        content = documents.read_document_text(path)
    service.vector_index.connect()  # fail before hiding the old chunks
    for old in active_chunks:
        service.set_status(old.id, "superseded")
    episode = service.repository.create_episode(project=project, locator=file_path, title=episode_title)
    pieces = _chunk_text(content, max_chars=_DOCS_CHUNK_MAX_CHARS)
    for index, piece in enumerate(pieces):
        vector = embeddings.embed_or_empty(piece)
        service.add_memory(
            vector, piece, project, type_, source=file_path, episode_id=episode.id,
            chunk_index=index if len(pieces) > 1 else None,
        )
    return True


def _import_directory(path: str, project: str, type_: str) -> None:
    scanned, ingested, unchanged, skipped = import_directory(get_runtime(), path, project, type_)
    print(f"Scanned {scanned} files: {ingested} ingested, {unchanged} unchanged, {skipped} skipped.")


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="chronicle import")
    parser.add_argument("file")
    parser.add_argument("--project", required=True)
    parser.add_argument("--type", required=True, dest="type_")
    args = parser.parse_args(argv)

    config.validate_type(args.type_)

    if os.path.isdir(args.file):
        _import_directory(args.file, args.project, args.type_)
        return

    if documents.is_document(args.file):
        try:
            ingested = _import_file(get_runtime(), os.path.abspath(args.file), args.project, args.type_)
        except documents.DocumentError as error:
            raise SystemExit(str(error)) from error
        print(f"Scanned 1 files: {int(ingested)} ingested, {int(not ingested)} unchanged, 0 skipped.")
        return

    text = read_text_file(args.file)

    chunks = _chunk_text(text)
    service = get_runtime()

    for i, chunk in enumerate(chunks, start=1):
        vector = embeddings.embed_or_empty(chunk)
        source = f"{args.file} (chunk {i}/{len(chunks)})" if len(chunks) > 1 else args.file
        service.add_memory(vector, chunk, args.project, args.type_, source=source)

    print(f"Imported {len(chunks)} memories from {args.file} into project '{args.project}'")
