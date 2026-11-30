from pathlib import Path
import json
import shutil

import anyio
import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from chronicle import documents, registry, server
from chronicle.import_cli import SKIP_DIRS


def reader():
    from chronicle.vault import reader
    return reader


def put(folder, relative, content='data'):
    path = folder / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def test_read_refuses_escape(tmp_path):
    folder = tmp_path / 'project'
    folder.mkdir()
    outside = put(tmp_path, 'outside.md')
    (folder / 'link.md').symlink_to(outside)
    registry.register(folder, 'a')
    for path in ('../outside.md', str(outside), 'link.md'):
        with pytest.raises(ValueError, match="^not a file in this project's folders$"):
            reader().read_project_file('a', path)


@pytest.mark.parametrize('component', sorted(SKIP_DIRS | {'.secret', '.hidden.md'}))
def test_read_refuses_hidden_and_skipped_dirs(tmp_path, component):
    folder = tmp_path / 'project'
    hidden = put(folder, f'{component}/a.md')
    (folder / 'alias.md').symlink_to(hidden)
    registry.register(folder, 'a')
    for path in (f'{component}/a.md', 'alias.md'):
        with pytest.raises(ValueError, match="^not a file in this project's folders$"):
            reader().read_project_file('a', path)


def test_read_refuses_other_project_folder(tmp_path):
    folder = tmp_path / 'a'
    folder.mkdir()
    other = put(tmp_path / 'b', 'file.md')
    registry.register(folder, 'a')
    registry.register(other.parent, 'b')
    with pytest.raises(ValueError, match="^not a file in this project's folders$"):
        reader().read_project_file('a', str(other))


def test_read_refuses_file_owned_by_nested_project(tmp_path):
    folder = tmp_path / 'a'
    nested = put(folder, 'b/file.md', 'private')
    registry.register(folder, 'a')
    registry.register(nested.parent, 'b')
    (folder / 'alias.md').symlink_to(nested)
    for path in ('b/file.md', str(nested), 'alias.md'):
        with pytest.raises(ValueError, match="^not a file in this project's folders$"):
            reader().read_project_file('a', path)
    result = reader().read_project_file('b', str(nested))
    assert result['text'] == 'private'
    assert result['path'] == 'file.md'


@pytest.mark.parametrize('name', ['image.png', 'missing.md', 'directory.md', '.secret.md'])
def test_read_refuses_unsupported_extension_or_non_file(tmp_path, name):
    folder = tmp_path / 'project'
    put(folder, 'image.png')
    put(folder, '.secret.md')
    (folder / 'directory.md').mkdir()
    registry.register(folder, 'a')
    with pytest.raises(ValueError, match="^not a file in this project's folders$"):
        reader().read_project_file('a', name)


def test_read_relative_and_absolute_paths(tmp_path):
    folder = tmp_path / 'project'
    path = put(folder, 'notes/file.md', 'hello')
    registry.register(folder, 'a')
    for name in ('notes/file.md', str(path)):
        assert reader().resolve_project_file('a', name) == (path.resolve(), 'notes/file.md')
        assert reader().read_project_file('a', name) == {
            'project': 'a', 'path': 'notes/file.md', 'text': 'hello',
            'offset': 0, 'next_offset': None, 'total_chars': 5,
        }


def test_relative_paths_try_each_registered_folder(tmp_path):
    first, second = tmp_path / 'a', tmp_path / 'z'
    first.mkdir()
    put(second, 'file.txt', 'second')
    registry.register(first, 'a')
    registry.register(second, 'a')
    assert reader().read_project_file('a', 'file.txt')['text'] == 'second'
    put(first, 'file.txt', 'first')
    assert reader().read_project_file('a', 'file.txt')['text'] == 'first'


def test_read_through_symlinked_registered_root(tmp_path):
    folder = tmp_path / 'real'
    put(folder, 'file.md', 'hello')
    alias = tmp_path / 'alias'
    alias.symlink_to(folder, target_is_directory=True)
    # Preserve the alias spelling in the registry to exercise root resolution.
    registry.registry_path().write_text(json.dumps({str(alias): 'a'}))
    assert reader().read_project_file('a', 'file.md')['text'] == 'hello'


@pytest.mark.parametrize('offset,next_offset,length', [(0, 20, 20), (20, 40, 20),
                                                     (40, None, 10), (50, None, 0),
                                                     (60, None, 0)])
def test_paging(tmp_path, offset, next_offset, length):
    folder = tmp_path / 'project'
    put(folder, 'file.txt', 'é' * 50)
    registry.register(folder, 'a')
    result = reader().read_project_file('a', 'file.txt', offset, 20)
    assert result['text'] == 'é' * length
    assert result['offset'] == offset
    assert result['next_offset'] == next_offset
    assert result['total_chars'] == 50


@pytest.mark.parametrize('offset,max_chars', [(-1, 20), (0, 0), (0, 50001)])
def test_invalid_paging(tmp_path, offset, max_chars):
    put(tmp_path, 'file.txt')
    registry.register(tmp_path, 'a')
    with pytest.raises(ValueError, match='offset|max_chars'):
        reader().read_project_file('a', 'file.txt', offset, max_chars)


@pytest.mark.parametrize('extension', ['pdf', 'docx', 'xlsx', 'pptx'])
def test_read_converts_document(tmp_path, extension):
    pytest.importorskip('markitdown')
    fixture = Path(__file__).parent / 'fixtures/documents' / f'sample.{extension}'
    shutil.copyfile(fixture, tmp_path / fixture.name)
    registry.register(tmp_path, 'a')
    result = reader().read_project_file('a', fixture.name)
    assert 'Chronicle payment terms net 30' in result['text']


def test_conversion_error_propagates(tmp_path):
    pytest.importorskip('markitdown')
    (tmp_path / 'broken.pdf').write_bytes(b'%PDF-1.4\n\xff\x00\x81broken')
    registry.register(tmp_path, 'a')
    with pytest.raises(documents.DocumentError):
        reader().read_project_file('a', 'broken.pdf')


def test_memory_read_file_tool_round_trip(tmp_path, monkeypatch):
    put(tmp_path, 'file.md', 'hello')
    registry.register(tmp_path, 'a')
    monkeypatch.setenv('CHRONICLE_PROJECT', 'a')

    async def run():
        async with Client(server.mcp) as client:
            for scope in ({}, {'scope_path': 'a'}):
                result = await client.call_tool('memory_read_file', {'path': 'file.md', **scope})
                assert result.data == {
                    'project': 'a', 'path': 'file.md', 'text': 'hello',
                    'offset': 0, 'next_offset': None, 'total_chars': 5,
                }
            for arguments in ({'path': '../outside.md'}, {'max_chars': 0},
                              {'max_chars': 50001}, {'offset': -1}):
                with pytest.raises(ToolError):
                    await client.call_tool('memory_read_file', {'path': 'file.md', **arguments})
            result = await client.call_tool('memory_read_file', {
                'path': 'file.md', 'offset': 1, 'max_chars': 1,
            })
            assert result.data['text'] == 'e'
            assert result.data['next_offset'] == 2
            monkeypatch.setenv('CHRONICLE_PROJECT', 'other')
            explicit = await client.call_tool('memory_read_file', {
                'path': 'file.md', 'scope_path': 'a', 'max_chars': 50000,
            })
            assert explicit.data['text'] == 'hello'

    anyio.run(run)
