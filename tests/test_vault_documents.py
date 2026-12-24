"""Imported files appear as one vault page each, and retracted text disappears."""
import re

import pytest

from chronicle import embeddings, import_cli, registry
from chronicle.vault import catalog, settings
from chronicle.vault.mirror import VaultMirror
from chronicle.vault.paths import project_dir

FIRST, SECOND = 'Intro ' * 900, 'Ending ' * 800


@pytest.fixture
def vault(service, tmp_path, monkeypatch):
    monkeypatch.setattr(embeddings, 'embed_or_empty', lambda text: [1.0])
    root = settings.set_vault_path(tmp_path / 'vault')
    settings.add_project('p')
    service.observers.append(VaultMirror(service).on_memories_changed)
    return root


def import_file(service, path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    import_cli.import_directory(service, str(path.parent), 'p', 'note')


def documents(vault):
    return sorted((project_dir(vault, 'p') / 'documents').glob('*.md'))


def chunks(service):
    return [row for row in service.repository.all('p') if row.episode_id and row.status == 'active']


def vault_text(vault):
    return '\n'.join(f'{path.name}\n{path.read_text(encoding="utf-8")}' for path in vault.rglob('*.md'))


def test_a_file_is_one_page_with_its_chunks_in_order(service, vault, tmp_path):
    import_file(service, tmp_path / 'docs' / 'SPEC.md', f'{FIRST}\n\n{SECOND}')

    [page] = documents(vault)
    text = page.read_text()
    assert page.name.startswith('docs-SPEC-')
    assert f'{FIRST}\n\n{SECOND}' in text
    assert 'type: "document"' in text
    assert not (project_dir(vault, 'p') / 'memories').exists()
    for name in ('p.md', 'log.md'):
        assert (project_dir(vault, 'p') / name).read_text().count(f'/documents/{page.stem}|docs/SPEC.md]]') == 1


def test_importing_a_changed_file_updates_the_same_page(service, vault, tmp_path):
    spec = tmp_path / 'docs' / 'SPEC.md'
    import_file(service, spec, f'{FIRST}\n\n{SECOND}')
    before = documents(vault)
    import_file(service, spec, 'Short now')

    assert documents(vault) == before
    assert 'Short now' in before[0].read_text() and 'Intro' not in vault_text(vault)


def test_files_with_the_same_name_get_their_own_pages(service, vault, tmp_path):
    for folder in ('one/docs', 'two/docs'):
        import_file(service, tmp_path / folder / 'README.md', f'From {folder}')

    assert len(documents(vault)) == 2
    assert {'From one/docs', 'From two/docs'} <= set(vault_text(vault).splitlines())


def test_links_to_old_and_current_chunks_go_to_the_file(service, vault, tmp_path):
    spec = tmp_path / 'docs' / 'SPEC.md'
    import_file(service, spec, f'{FIRST}\n\n{SECOND}')
    first, second = chunks(service)
    memory_id = service.add_memory([1.0], 'Decision', 'p', 'decision')
    service.link_memories(memory_id, 'explains', first.id)
    service.link_memories(first.id, 'continues', second.id)
    import_file(service, spec, 'Short now')
    service.link_memories(memory_id, 'supports', chunks(service)[0].id)

    [page] = documents(vault)
    [memory_page] = (project_dir(vault, 'p') / 'memories').glob('*.md')
    for label in ('explains', 'supports'):
        assert f'{label}: [[Chronicle/p/documents/{page.stem}|docs/SPEC.md]]' in memory_page.read_text()
        assert f'{label} (from): [[Chronicle/p/memories/{memory_page.stem}|Decision]]' in page.read_text()
    assert 'continues' not in page.read_text()


def test_similarity_links_join_files_not_chunks(service, vault, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'similarity_links', lambda: True)
    import_file(service, tmp_path / 'docs' / 'SPEC.md', f'{FIRST}\n\n{SECOND}')
    memory_id = service.add_memory([1.0], 'Decision', 'p', 'decision')
    VaultMirror(service).sync_project('p').raise_for_error()

    [page] = documents(vault)
    [memory_page] = (project_dir(vault, 'p') / 'memories').glob(f'*{memory_id[:8]}.md')
    assert memory_page.read_text().count('similar: ') == 1
    assert re.findall(r'similar: .*', page.read_text()) == [f'similar: [[Chronicle/p/memories/{memory_page.stem}|Decision]]']


@pytest.mark.parametrize('similarity', [False, True])
def test_a_retracted_memory_leaves_no_text_behind(service, vault, monkeypatch, similarity):
    monkeypatch.setattr(settings, 'similarity_links', lambda: similarity)
    secret = service.add_memory([1.0], 'SECRET title\nSECRET body', 'p', 'note')
    other = service.add_memory([1.0], 'Other', 'p', 'note')
    service.link_memories(other, 'supports', secret)
    VaultMirror(service).sync_project('p').raise_for_error()
    assert 'SECRET' in vault_text(vault)

    service.retract_memory(secret)

    assert 'SECRET' not in vault_text(vault)
    assert 'supports: (no longer in the vault)' in vault_text(vault)
    service.set_status(secret, 'active')
    assert 'SECRET body' in vault_text(vault)


def test_a_retracted_overview_leaves_the_project_page_and_index(service, vault):
    overview = service.set_document([1.0], 'SECRET overview', 'p', 'p', 'overview')
    VaultMirror(service).sync_project('p').raise_for_error()
    service.retract_memory(overview)
    assert 'SECRET' not in vault_text(vault)


def test_a_retracted_chunk_leaves_the_file_page(service, vault, tmp_path):
    import_file(service, tmp_path / 'docs' / 'SPEC.md', f'{FIRST}\n\n{SECOND}')
    first, second = chunks(service)
    service.retract_memory(first.id)
    assert 'Intro' not in vault_text(vault) and 'Ending' in vault_text(vault)
    service.retract_memory(second.id)
    assert documents(vault) == []


def test_sync_replaces_old_chunk_pages_and_keeps_user_files(service, vault, tmp_path):
    import_file(service, tmp_path / 'docs' / 'SPEC.md', f'{FIRST}\n\n{SECOND}')
    [page] = documents(vault)
    folder = project_dir(vault, 'p')
    old = folder / 'memories' / f'note-Intro-{chunks(service)[0].id[:8]}.md'
    old.parent.mkdir()
    old.write_text(page.read_text())
    canvas = folder / 'Untitled.canvas'
    canvas.write_text('{}')
    page.unlink()

    service.add_memory([1.0], 'Decision', 'p', 'decision')
    assert page.exists() and old.exists()  # a save adds pages, only a sync removes old ones

    mirror = VaultMirror(service)
    assert mirror.sync_project('p').deleted == 1
    assert not old.exists() and page.exists() and canvas.read_text() == '{}'
    again = mirror.sync_project('p')
    assert (again.written, again.deleted, again.error) == (0, 0, None)


def test_project_page_shows_memories_then_files_then_the_overview(service, vault, tmp_path):
    import_file(service, tmp_path / 'docs' / 'SPEC.md', 'Spec text')
    service.set_document([1.0], 'The overview text', 'p', 'p', 'overview')
    service.add_memory([1.0], 'An idea', 'p', 'architecture')
    service.add_memory([1.0], 'A choice', 'p', 'decision')
    service.add_memory([1.0], 'Where we are', 'p', 'checkpoint')

    text = (project_dir(vault, 'p') / 'p.md').read_text()
    order = ['|Where we are]]', '|A choice]]', '|An idea]]', '|docs/SPEC.md]]', '\nThe overview text\n']
    assert sorted(order, key=text.index) == order
    assert 'document: 1' not in text


def test_files_page_lists_documents_before_applying_the_limit(tmp_path):
    folder = tmp_path / 'project'
    folder.mkdir()
    for name in ('a.py', 'b.json', 'c.png', 'terms.PDF', 'z.md'):
        (folder / name).write_text('x')
    registry.register(folder, 'p')

    entries, truncated = catalog.list_files('p', limit=2, documents_only=True)
    assert [entry.relative_path for entry in entries] == ['terms.PDF', 'z.md'] and not truncated
    assert len(catalog.list_files('p')[0]) == 5
