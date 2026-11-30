"""Local text and optional PDF/Office document conversion."""

import importlib.util
import sys
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


TEXT_EXTENSIONS = {".md", ".txt"}
DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx"}
MAX_DOCUMENT_BYTES = 50 * 1024 * 1024


class DocumentError(ValueError):
    """A local file could not be read or converted."""

    def __init__(self, message: str):
        super().__init__(" ".join(message.split()))


def documents_available() -> bool:
    return importlib.util.find_spec("markitdown") is not None


def converter_version() -> str | None:
    if not documents_available():
        return None
    try:
        return version("markitdown")
    except PackageNotFoundError:
        return None


def is_document(path: str | Path) -> bool:
    return Path(path).suffix.lower() in DOCUMENT_EXTENSIONS


def read_text_file(path: str) -> str:
    # utf-8-sig drops the BOM some Windows editors write, so it doesn't end
    # up as an invisible first character of the memory. Files saved in the
    # legacy Windows "ANSI" encoding aren't valid UTF-8; read those as
    # cp1252 rather than failing the whole import.
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return f.read()
    except UnicodeDecodeError:
        with open(path, "r", encoding="cp1252", errors="replace") as f:
            text = f.read()
        print(f"Note: {path} is not UTF-8; read it as Windows-1252 (ANSI).", file=sys.stderr)
        return text


def read_document_text(path: Path) -> str:
    """Read a local text file or convert a supported document to Markdown."""
    try:
        if path.suffix.lower() in TEXT_EXTENSIONS:
            return read_text_file(str(path))
        if not is_document(path):
            raise DocumentError(f"Unsupported document extension: {path.suffix}")
        if path.stat().st_size > MAX_DOCUMENT_BYTES:
            raise DocumentError(f"Document exceeds {MAX_DOCUMENT_BYTES} bytes: {path}")
        if not documents_available():
            raise DocumentError(
                'Install the documents extra: pip install "chronicle-memory[documents]"'
            )
        return _convert_document(path)
    except OSError as error:
        raise DocumentError(f"Could not read {path}: {error}") from error


def _convert_document(path: Path) -> str:
    from markitdown import (
        FileConversionException,
        MarkItDown,
        MissingDependencyException,
        UnsupportedFormatException,
    )

    try:
        text = MarkItDown(enable_plugins=False).convert_local(path).markdown
    except (FileConversionException, UnsupportedFormatException, MissingDependencyException) as error:
        raise DocumentError(f"Could not convert {path}: {error}") from error
    if not text.strip():
        raise DocumentError(f"Document has no extractable text (scanned PDF?): {path}")
    return text


def read_document_text_cached(path: Path) -> str:
    """Cache up to four reads, invalidating when file metadata changes."""
    try:
        resolved = path.resolve()
        stat = resolved.stat()
    except OSError as error:
        raise DocumentError(f"Could not read {path}: {error}") from error
    return _read_document_text_cached(resolved, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=4)
def _read_document_text_cached(path: Path, mtime_ns: int, size: int) -> str:
    return read_document_text(path)
