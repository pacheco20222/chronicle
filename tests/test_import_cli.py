import hashlib
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from chronicle import documents, embeddings, import_cli, server
from chronicle.storage.models import Episode, Memory, Source


def test_chunk_text_single_chunk_for_short_text():
    chunks = import_cli._chunk_text("short paragraph one.\n\nshort paragraph two.")
    assert len(chunks) == 1
    assert "short paragraph one." in chunks[0]
    assert "short paragraph two." in chunks[0]


def test_chunk_text_splits_long_text_into_multiple_chunks():
    paragraphs = [f"Paragraph number {i}." * 50 for i in range(10)]
    text = "\n\n".join(paragraphs)
    chunks = import_cli._chunk_text(text, max_chars=500)
    assert len(chunks) > 1
    rejoined = "\n\n".join(chunks)
    for p in paragraphs:
        assert p in rejoined


def test_chunk_text_empty_text_returns_no_chunks():
    assert import_cli._chunk_text("") == []


def test_import_main_creates_memories_from_file(tmp_path, service):
    file_path = tmp_path / "test_import.md"
    file_path.write_text("First paragraph about the test project.\n\nSecond paragraph with more detail.")

    import_cli.main([str(file_path), "--project", "chronicle-test", "--type", "note"])

    results = service.search(embeddings.embed_text("test project"), "chronicle-test")
    assert any("First paragraph about the test project" in r["content"] for r in results)


def test_import_main_rejects_invalid_type(tmp_path):
    file_path = tmp_path / "test_import.md"
    file_path.write_text("content")

    with pytest.raises(ValueError):
        import_cli.main([str(file_path), "--project", "chronicle-test", "--type", "nonsense"])


def test_import_main_directory_creates_one_episode_backed_memory_per_file(tmp_path, service, monkeypatch, capsys):
    monkeypatch.setattr(import_cli.embeddings, "embed_text", lambda text: [1.0])
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "nested").mkdir()
    files = {
        folder / "first.md": "first folder note",
        folder / "second.txt": "second folder note",
        folder / "nested" / "third.md": "third folder note",
    }
    for path, content in files.items():
        path.write_text(content)

    import_cli.main([str(folder), "--project", "chronicle-test", "--type", "note"])

    with service.repository.session_factory() as session:
        memories = list(session.scalars(select(Memory).order_by(Memory.created_at)).all())
        sources = list(session.scalars(select(Source)).all())
        episodes = list(session.scalars(select(Episode)).all())

    assert len(memories) == len(files)
    assert len(sources) == len(files)
    assert len(episodes) == len(files)
    for path, content in files.items():
        memory = next(row for row in memories if row.source_record.locator == str(path.resolve()))
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        assert memory.content == content
        assert memory.episode_record is not None
        assert memory.episode_record.source_id == memory.source_id
        assert memory.episode_record.title == f"{path.name} sha256:{content_hash[:16]}"
    assert capsys.readouterr().out.endswith("Scanned 3 files: 3 ingested, 0 unchanged, 0 skipped.\n")


def test_import_main_directory_skips_unchanged_files(tmp_path, service, monkeypatch, capsys):
    monkeypatch.setattr(import_cli.embeddings, "embed_text", lambda text: [1.0])
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "first.md").write_text("first folder note")
    (folder / "second.txt").write_text("second folder note")

    import_cli.main([str(folder), "--project", "chronicle-test", "--type", "note"])
    first_ids = {row.id for row in service.repository.all("chronicle-test")}
    capsys.readouterr()

    import_cli.main([str(folder), "--project", "chronicle-test", "--type", "note"])

    assert {row.id for row in service.repository.all("chronicle-test")} == first_ids
    assert capsys.readouterr().out == "Scanned 2 files: 0 ingested, 2 unchanged, 0 skipped.\n"


def test_import_main_directory_changed_file_supersedes_only_previous_version(
    tmp_path, service, monkeypatch
):
    monkeypatch.setattr(import_cli.embeddings, "embed_text", lambda text: [1.0])
    folder = tmp_path / "notes"
    folder.mkdir()
    changed_path = folder / "changed.md"
    unchanged_path = folder / "unchanged.txt"
    changed_path.write_text("version one")
    unchanged_path.write_text("unchanged content")

    import_cli.main([str(folder), "--project", "chronicle-test", "--type", "note"])
    old_rows = {row.source_record.locator: row for row in service.repository.all("chronicle-test")}
    old_changed = old_rows[str(changed_path.resolve())]
    old_unchanged = old_rows[str(unchanged_path.resolve())]

    changed_path.write_text("version two")
    import_cli.main([str(folder), "--project", "chronicle-test", "--type", "note"])

    rows = {row.source_record.locator: row for row in service.repository.all("chronicle-test")}
    current_changed = service.repository.get_active_by_source_locator("chronicle-test", str(changed_path.resolve()))
    assert len(service.repository.all("chronicle-test")) == 3
    assert current_changed is not None
    assert current_changed.id != old_changed.id
    assert service.repository.get(old_changed.id).status == "superseded"
    assert rows[str(unchanged_path.resolve())].id == old_unchanged.id
    with service.repository.session_factory() as session:
        assert len(session.scalars(select(Source)).all()) == 2
        assert len(session.scalars(select(Episode)).all()) == 3
    assert rows[str(changed_path.resolve())].episode_record.title == (
        f"changed.md sha256:{hashlib.sha256(b'version two').hexdigest()[:16]}"
    )


def test_import_main_directory_skips_hidden_and_unsupported_files(tmp_path, service, monkeypatch):
    monkeypatch.setattr(import_cli.embeddings, "embed_text", lambda text: [1.0])
    folder = tmp_path / "notes"
    hidden_folder = folder / ".hidden"
    folder.mkdir()
    hidden_folder.mkdir()
    (folder / "visible.md").write_text("visible")
    (folder / ".hidden.md").write_text("hidden file")
    (hidden_folder / "nested.md").write_text("hidden directory")
    (folder / "image.png").write_text("not imported")

    import_cli.main([str(folder), "--project", "chronicle-test", "--type", "note"])

    rows = service.repository.all("chronicle-test")
    assert len(rows) == 1
    assert rows[0].source_record.locator == str((folder / "visible.md").resolve())


def test_import_main_directory_hashes_full_content_without_truncating(tmp_path, service, monkeypatch, capsys):
    monkeypatch.setattr(import_cli.embeddings, "embed_text", lambda text: [1.0])
    folder = tmp_path / "notes"
    folder.mkdir()
    path = folder / "large.md"
    content = "x" * 24001
    path.write_text(content)

    import_cli.main([str(folder), "--project", "chronicle-test", "--type", "note"])

    row = service.repository.all("chronicle-test")[0]
    assert row.content == content
    assert row.episode_record.title == f"large.md sha256:{hashlib.sha256(content.encode()).hexdigest()[:16]}"
    assert capsys.readouterr().out == "Scanned 1 files: 1 ingested, 0 unchanged, 0 skipped.\n"


def test_import_directory_file_at_exact_threshold_stays_single_chunk(tmp_path, service, monkeypatch):
    from chronicle import import_cli
    from chronicle.core import runtime

    monkeypatch.setattr(runtime, "_runtime", service)
    exact = tmp_path / "exact.md"
    # Exactly _DOCS_CHUNK_MAX_CHARS characters, no paragraph break, so
    # _chunk_text has nothing to split on and must not produce a
    # trailing near-empty chunk.
    exact.write_text("a" * import_cli._DOCS_CHUNK_MAX_CHARS)

    import_cli._import_directory(str(tmp_path), "p", "note")

    rows = service.repository.all("p")
    assert len(rows) == 1
    assert rows[0].chunk_index is None


def test_import_directory_file_one_over_threshold_splits_cleanly(tmp_path, service, monkeypatch):
    from chronicle import import_cli
    from chronicle.core import runtime

    monkeypatch.setattr(runtime, "_runtime", service)
    over = tmp_path / "over.md"
    half = import_cli._DOCS_CHUNK_MAX_CHARS // 2
    over.write_text(("a" * half) + "\n\n" + ("b" * (half + 10)))

    import_cli._import_directory(str(tmp_path), "p", "note")

    rows = [r for r in service.repository.all("p") if r.status == "active"]
    assert len(rows) == 2
    assert all(r.content.strip() for r in rows)
    assert [r.chunk_index for r in sorted(rows, key=lambda r: r.chunk_index)] == [0, 1]


def test_import_directory_chunks_large_file(tmp_path, service, monkeypatch):
    from chronicle import import_cli
    from chronicle.core import runtime

    monkeypatch.setattr(runtime, "_runtime", service)
    big = tmp_path / "big.md"
    big.write_text(("word " * 3000) + "\n\n" + ("more " * 3000))

    import_cli._import_directory(str(tmp_path), "p", "note")

    source = service.repository.database.session_factory().execute(
        __import__("sqlalchemy").select(__import__("chronicle.storage.models", fromlist=["Source"]).Source)
    ).scalars().all()
    assert len(source) == 1
    chunks = service.repository.get_by_source(source[0].id)
    assert len(chunks) > 1
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_import_directory_small_file_stays_single_row(tmp_path, service, monkeypatch):
    from chronicle import import_cli
    from chronicle.core import runtime

    monkeypatch.setattr(runtime, "_runtime", service)
    small = tmp_path / "small.md"
    small.write_text("just a short note")

    import_cli._import_directory(str(tmp_path), "p", "note")

    rows = service.repository.all("p")
    assert len(rows) == 1
    assert rows[0].chunk_index is None


def test_import_directory_rescanning_unchanged_large_file_is_noop(tmp_path, service, monkeypatch):
    from chronicle import import_cli
    from chronicle.core import runtime

    monkeypatch.setattr(runtime, "_runtime", service)
    big = tmp_path / "big.md"
    big.write_text(("word " * 3000) + "\n\n" + ("more " * 3000))

    import_cli._import_directory(str(tmp_path), "p", "note")
    first_pass_count = len(service.repository.all("p"))

    import_cli._import_directory(str(tmp_path), "p", "note")
    assert len(service.repository.all("p")) == first_pass_count


def test_import_directory_changed_large_file_supersedes_all_chunks(tmp_path, service, monkeypatch):
    from chronicle import import_cli
    from chronicle.core import runtime

    monkeypatch.setattr(runtime, "_runtime", service)
    big = tmp_path / "big.md"
    big.write_text(("word " * 3000) + "\n\n" + ("more " * 3000))
    import_cli._import_directory(str(tmp_path), "p", "note")
    old_active = [r for r in service.repository.all("p") if r.status == "active"]

    big.write_text(("changed " * 3000) + "\n\n" + ("content " * 3000))
    import_cli._import_directory(str(tmp_path), "p", "note")

    all_rows = {r.id: r for r in service.repository.all("p")}
    for old in old_active:
        assert all_rows[old.id].status == "superseded"
    new_active = [r for r in all_rows.values() if r.status == "active"]
    assert len(new_active) >= 1


def test_chunk_text_default_matches_new_token_budget():
    paragraph = "x" * 100
    text = "\n\n".join([paragraph] * 250)  # 25,000+ chars of content
    chunks = import_cli._chunk_text(text)
    assert len(chunks) <= 2


def test_directory_import_batches_all_new_and_superseded_ids(tmp_path, service, monkeypatch):
    from chronicle.vault import settings
    from chronicle.vault.mirror import VaultMirror

    monkeypatch.setattr(import_cli.embeddings, 'embed_or_empty', lambda text: [1.0])
    vault = settings.set_vault_path(tmp_path / 'vault')
    settings.add_project('p')
    service.observers.append(VaultMirror(service).on_memories_changed)
    calls = []
    service.observers.append(calls.append)
    folder = tmp_path / 'notes'
    folder.mkdir()
    for index in range(50):
        (folder / f'{index:02}.md').write_text(f'Note {index}')
    assert import_cli.import_directory(service, str(folder), 'p', 'note') == (50, 50, 0, 0)
    original_ids = {row.id for row in service.repository.all('p')}
    assert len(calls) == 1 and set(calls[0]) == original_ids
    assert len(list((vault / 'Chronicle/p/documents').glob('*.md'))) == 50
    calls.clear()
    (folder / '00.md').write_text('Updated note')
    assert import_cli.import_directory(service, str(folder), 'p', 'note') == (50, 1, 49, 0)
    rows = service.repository.all('p')
    assert len(calls) == 1
    assert set(calls[0]) == {row.id for row in rows if row.content in {'Note 0', 'Updated note'}}
    calls.clear()
    assert import_cli.import_directory(service, str(folder), 'p', 'note') == (50, 0, 50, 0)
    assert calls == []


@pytest.fixture
def document_converter(monkeypatch):
    converter = Mock(return_value="first paragraph\n\n" + "x" * 6000)
    monkeypatch.setattr(documents, "documents_available", lambda: True)
    monkeypatch.setattr(documents, "converter_version", lambda: "0.1.9")
    monkeypatch.setattr(documents, "read_document_text", converter)
    monkeypatch.setattr(embeddings, "embed_or_empty", lambda text: [1.0])
    return converter


def test_import_ingests_pdf_as_chunked_memories(tmp_path, service, monkeypatch):
    pytest.importorskip("markitdown")
    monkeypatch.setattr(embeddings, "embed_or_empty", lambda text: [1.0])
    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes((Path(__file__).parent / "fixtures/documents/sample.pdf").read_bytes())

    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 1, 0, 0)
    rows = service.repository.all("p")
    assert rows[0].source_record.locator == str(pdf)
    assert rows[0].episode_record is not None
    results = server.memory_search("payment terms", scope_path="p")
    assert any("Chronicle payment terms net 30" in row["content"] for row in results)


def test_unchanged_document_is_not_reconverted(tmp_path, service, document_converter):
    pdf = tmp_path / "terms.pdf"
    pdf.write_bytes(b"first document bytes")
    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 1, 0, 0)
    rows = service.repository.all("p")
    title = f"terms.pdf sha256:{hashlib.sha256(pdf.read_bytes()).hexdigest()[:16]} markitdown:0.1.9"
    assert all(row.episode_record.title == title for row in rows)
    assert len(rows) == 2
    assert sorted(row.chunk_index for row in rows) == [0, 1]

    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 0, 1, 0)
    document_converter.assert_called_once_with(pdf)


def test_changed_document_supersedes_old_chunks(tmp_path, service, document_converter):
    pdf = tmp_path / "terms.pdf"
    pdf.write_bytes(b"first")
    import_cli.import_directory(service, str(tmp_path), "p", "note")
    old_rows = service.repository.all("p")
    pdf.write_bytes(b"second")
    document_converter.return_value = "updated payment terms"

    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 1, 0, 0)
    assert all(service.repository.get(row.id).status == "superseded" for row in old_rows)
    active = service.repository.get_active_by_source_locator_all("p", str(pdf))
    assert [row.content for row in active] == ["updated payment terms"]
    assert document_converter.call_count == 2


def test_converter_upgrade_reconverts_once(tmp_path, service, document_converter, monkeypatch):
    pdf = tmp_path / "terms.pdf"
    pdf.write_bytes(b"same bytes")
    import_cli.import_directory(service, str(tmp_path), "p", "note")
    old_rows = service.repository.all("p")
    monkeypatch.setattr(documents, "converter_version", lambda: "0.2.0")

    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 1, 0, 0)
    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 0, 1, 0)
    assert document_converter.call_count == 2
    assert all(service.repository.get(row.id).status == "superseded" for row in old_rows)
    active = service.repository.get_active_by_source_locator_all("p", str(pdf))
    assert all(row.episode_record.title.endswith(" markitdown:0.2.0") for row in active)


def test_import_skips_failing_document_and_continues(tmp_path, service, document_converter, capsys):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"corrupt")
    (tmp_path / "b.md").write_text("good note")
    document_converter.side_effect = documents.DocumentError("corrupt document")
    progress = Mock()

    result = import_cli.import_directory(service, str(tmp_path), "p", "note", progress=progress)

    assert result == (2, 1, 0, 1)
    assert capsys.readouterr().err == f"Skipped {pdf}: corrupt document\n"
    assert [row.content for row in service.repository.all("p")] == ["good note"]
    assert [call.args for call in progress.call_args_list] == [(0, 2), (1, 2), (2, 2)]


def test_failed_reconversion_keeps_existing_chunks(tmp_path, service, document_converter, capsys):
    pdf = tmp_path / "terms.pdf"
    pdf.write_bytes(b"first")
    import_cli.import_directory(service, str(tmp_path), "p", "note")
    original_ids = {row.id for row in service.repository.all("p")}
    pdf.write_bytes(b"corrupt replacement")
    document_converter.side_effect = documents.DocumentError("corrupt document")

    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 0, 0, 1)
    rows = service.repository.all("p")
    assert {row.id for row in rows} == original_ids
    assert all(row.status == "active" for row in rows)
    assert capsys.readouterr().err == f"Skipped {pdf}: corrupt document\n"


def test_import_without_extra_skips_documents_with_one_hint(
    tmp_path, service, document_converter, monkeypatch, capsys
):
    monkeypatch.setattr(documents, "documents_available", lambda: False)
    (tmp_path / "one.pdf").write_bytes(b"one")
    (tmp_path / "two.pdf").write_bytes(b"two")
    (tmp_path / "note.md").write_text("good note")
    progress = Mock()

    result = import_cli.import_directory(service, str(tmp_path), "p", "note", progress=progress)

    assert result == (3, 1, 0, 2)
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1 and "documents extra" in lines[0]
    document_converter.assert_not_called()
    assert [row.content for row in service.repository.all("p")] == ["good note"]
    assert progress.call_args_list[-1].args == (3, 3)
    (tmp_path / "one.pdf").unlink()
    (tmp_path / "two.pdf").unlink()
    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 0, 1, 0)
    assert capsys.readouterr().err == ""


def test_single_file_import_of_document_uses_episode(tmp_path, service, document_converter):
    pdf = tmp_path / "terms.pdf"
    pdf.write_bytes(b"document")
    args = [str(pdf), "--project", "p", "--type", "note"]
    import_cli.main(args)
    rows = service.repository.all("p")
    assert len(rows) == 2
    assert all(row.source_record.locator == str(pdf) and row.episode_record for row in rows)
    assert sorted(row.chunk_index for row in rows) == [0, 1]

    import_cli.main(args)

    assert {row.id for row in service.repository.all("p")} == {row.id for row in rows}
    document_converter.assert_called_once_with(pdf)


def test_relative_document_import_is_unchanged_on_directory_rescan(
    tmp_path, service, document_converter, monkeypatch
):
    folder = tmp_path / "documents"
    folder.mkdir()
    pdf = folder / "terms.pdf"
    pdf.write_bytes(b"document")
    monkeypatch.chdir(tmp_path)

    import_cli.main(["documents/terms.pdf", "--project", "p", "--type", "note"])

    rows = service.repository.all("p")
    assert rows
    assert all(row.source_record.locator == str(pdf) for row in rows)
    original_ids = {row.id for row in rows}

    assert import_cli.import_directory(service, str(folder), "p", "note") == (1, 0, 1, 0)
    assert {row.id for row in service.repository.all("p")} == original_ids


def test_single_document_failure_exits_with_message(tmp_path, service, document_converter):
    pdf = tmp_path / "terms.pdf"
    pdf.write_bytes(b"corrupt")
    document_converter.side_effect = documents.DocumentError("corrupt document")

    with pytest.raises(SystemExit, match="^corrupt document$"):
        import_cli.main([str(pdf), "--project", "p", "--type", "note"])
    assert service.repository.all("p") == []


@pytest.mark.parametrize("extension", [".docx", ".xlsx", ".pptx", ".PDF"])
def test_import_collects_office_and_uppercase_documents(
    tmp_path, service, document_converter, extension
):
    path = tmp_path / f"terms{extension}"
    path.write_bytes(b"document")
    assert import_cli.import_directory(service, str(tmp_path), "p", "note") == (1, 1, 0, 0)
    document_converter.assert_called_once_with(path)
