import importlib
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from chronicle import documents


FIXTURES = Path(__file__).parent / "fixtures" / "documents"
PHRASE = "Chronicle payment terms net 30"


@pytest.mark.parametrize("suffix", ["pdf", "docx", "xlsx", "pptx"])
def test_converts_each_format(suffix):
    pytest.importorskip("markitdown")
    path = FIXTURES / f"sample.{suffix}"
    assert path.stat().st_size < 20 * 1024
    assert PHRASE in documents.read_document_text(path)


@pytest.mark.parametrize("suffix", [".md", ".txt", ".MD", ".TXT"])
def test_text_files_read_directly(tmp_path, monkeypatch, suffix):
    path = tmp_path / f"notes{suffix}"
    path.write_text(PHRASE, encoding="utf-8")
    with monkeypatch.context() as patch:
        patch.delitem(sys.modules, "markitdown", raising=False)
        assert documents.read_document_text(path) == PHRASE
        assert "markitdown" not in sys.modules


def test_module_import_does_not_import_markitdown():
    result = subprocess.run(
        [sys.executable, "-c", "import sys; import chronicle.documents; "
         "assert 'markitdown' not in sys.modules"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr


def test_extension_match_is_case_insensitive(tmp_path):
    pytest.importorskip("markitdown")
    assert documents.is_document("REPORT.PDF")
    assert documents.is_document(Path("REPORT.DOCX"))
    assert not documents.is_document("report.txt")
    path = tmp_path / "REPORT.PDF"
    path.write_bytes((FIXTURES / "sample.pdf").read_bytes())
    assert PHRASE in documents.read_document_text(path)


def test_unsupported_extension_raises(tmp_path):
    with pytest.raises(documents.DocumentError):
        documents.read_document_text(tmp_path / "image.png")


def test_too_large_document_raises(monkeypatch):
    markitdown = pytest.importorskip("markitdown")
    converter = Mock(side_effect=AssertionError("converter must not run"))
    monkeypatch.setattr(markitdown, "MarkItDown", converter)
    monkeypatch.setattr(documents, "MAX_DOCUMENT_BYTES", 10)
    with pytest.raises(documents.DocumentError):
        documents.read_document_text(FIXTURES / "sample.pdf")
    converter.assert_not_called()


def test_corrupt_document_raises(tmp_path):
    pytest.importorskip("markitdown")
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.4\n\xff\x00\x81broken")
    with pytest.raises(documents.DocumentError) as error:
        documents.read_document_text(path)
    assert "\n" not in str(error.value)


def test_empty_text_raises(monkeypatch):
    markitdown = pytest.importorskip("markitdown")
    converter = Mock(return_value=SimpleNamespace(markdown=" \n\t"))
    monkeypatch.setattr(markitdown, "MarkItDown", Mock(return_value=SimpleNamespace(convert_local=converter)))
    with pytest.raises(documents.DocumentError, match="no extractable text"):
        documents.read_document_text(FIXTURES / "sample.pdf")


def test_missing_extra_raises(monkeypatch):
    monkeypatch.setattr(documents, "documents_available", lambda: False)
    with pytest.raises(documents.DocumentError, match="documents extra") as error:
        documents.read_document_text(FIXTURES / "sample.pdf")
    assert 'pip install "chronicle-memory[documents]"' in str(error.value)


@pytest.mark.parametrize("exception_name", [
    "FileConversionException", "UnsupportedFormatException", "MissingDependencyException",
])
def test_converter_errors_are_wrapped(monkeypatch, exception_name):
    markitdown = pytest.importorskip("markitdown")
    error = getattr(markitdown, exception_name)("bad\ndocument")
    converter = Mock(side_effect=error)
    monkeypatch.setattr(markitdown, "MarkItDown", Mock(return_value=SimpleNamespace(convert_local=converter)))
    with pytest.raises(documents.DocumentError) as caught:
        documents.read_document_text(FIXTURES / "sample.pdf")
    assert "\n" not in str(caught.value)
    assert caught.value.__cause__ is error


@pytest.mark.parametrize("suffix", [".pdf", ".txt"])
def test_os_errors_are_wrapped(tmp_path, suffix):
    with pytest.raises(documents.DocumentError):
        documents.read_document_text(tmp_path / f"missing{suffix}")
    with pytest.raises(documents.DocumentError):
        documents.read_document_text_cached(tmp_path / f"missing{suffix}")


def test_availability_and_version(monkeypatch):
    pytest.importorskip("markitdown")
    assert documents.documents_available()
    assert documents.converter_version() == version("markitdown")
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert not documents.documents_available()
    assert documents.converter_version() is None


def test_cached_read_converts_once(tmp_path, monkeypatch):
    path = tmp_path / "sample.pdf"
    path.write_bytes(b"first")
    converter = Mock(side_effect=lambda path: path.read_text())
    monkeypatch.setattr(documents, "read_document_text", converter)
    assert documents.read_document_text_cached(path) == "first"
    monkeypatch.chdir(tmp_path)
    assert documents.read_document_text_cached(Path(path.name)) == "first"
    assert converter.call_count == 1
    previous = path.stat().st_mtime_ns
    path.write_bytes(b"second version")
    os.utime(path, ns=(previous, previous))
    assert documents.read_document_text_cached(path) == "second version"
    path.write_bytes(b"third version!")
    os.utime(path, ns=(previous + 1000000000, previous + 1000000000))
    assert documents.read_document_text_cached(path) == "third version!"
    assert converter.call_count == 3


def test_cache_evicts_oldest_of_four_entries(tmp_path, monkeypatch):
    converter = Mock(side_effect=lambda path: path.read_text())
    monkeypatch.setattr(documents, "read_document_text", converter)
    paths = [tmp_path / f"{index}.pdf" for index in range(5)]
    for index, path in enumerate(paths):
        path.write_text(str(index))
        assert documents.read_document_text_cached(path) == str(index)
    assert documents.read_document_text_cached(paths[-1]) == "4"
    assert converter.call_count == 5
    assert documents.read_document_text_cached(paths[0]) == "0"
    assert converter.call_count == 6
