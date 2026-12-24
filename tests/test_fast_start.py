"""Starting Chronicle must not wait on Qdrant, and must not half-save when it is down."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import select

from chronicle import config, embeddings, import_cli, project_resolution, registry, server
from chronicle.core import qdrant_index, runtime
from chronicle.core.lazy_index import LazyVectorIndex
from chronicle.core.repository import MemoryRepository
from chronicle.core.service import MemoryService
from chronicle.storage.database import Database
from chronicle.storage.models import Episode

from conftest import git_repo
from fake_vector import FakeVectorIndex


def _unreachable():
    raise ConnectionError("Qdrant is down")


def test_reading_memories_never_connects_to_qdrant(tmp_path, monkeypatch):
    monkeypatch.setattr(qdrant_index, "QdrantVectorIndex", _unreachable)

    service = runtime.create_runtime(database=Database(f"sqlite:///{tmp_path / 'lazy.db'}"))

    assert service.get_latest("chronicle-test", "checkpoint") is None
    assert service.list_scopes() == []


def test_lazy_index_connects_once_on_first_use():
    connections = []

    def connect():
        connections.append(1)
        return FakeVectorIndex()

    index = LazyVectorIndex(connect)
    assert connections == []
    index.upsert("a", [1.0], {"project": "p", "type": "note"})
    assert index.ids("p") == {"a"}
    assert connections == [1]


def test_simultaneous_first_calls_share_one_connection():
    connections = []

    def connect():
        connections.append(1)
        time.sleep(0.05)  # hold the connection open so every caller overlaps
        return FakeVectorIndex()

    index = LazyVectorIndex(connect)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: index.ids(), range(8)))

    assert results == [set()] * 8
    assert connections == [1]


def _at_once(call, count=8):
    """Run `call` from `count` threads that all start together."""
    gate = Barrier(count)

    def run(_):
        gate.wait()
        return call()

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(run, range(count)))


def test_simultaneous_first_calls_share_one_runtime(monkeypatch):
    # FastMCP runs tool calls in threads, so a client's first calls can overlap.
    monkeypatch.setattr(runtime, "_runtime", None)
    assert len({id(service) for service in _at_once(runtime.get_runtime)}) == 1


def test_a_database_can_be_opened_from_several_threads_at_once(tmp_path):
    url = f"sqlite:///{tmp_path / 'threads.db'}"
    assert len(_at_once(lambda: Database(url))) == 8


def test_simultaneous_first_saves_create_a_project_once(tmp_path):
    repository = MemoryRepository(Database(f"sqlite:///{tmp_path / 'scopes.db'}"))
    for name in ("one", "two", "three", "four", "five"):
        scopes = _at_once(lambda: repository.get_or_create_scope(f"{name}/child"))
        assert len({scope.id for scope in scopes}) == 1
    assert len(repository.list_scopes()) == 10


def test_simultaneous_first_saves_in_a_new_repo_all_register_it(tmp_path, monkeypatch, service):
    monkeypatch.delenv("CHRONICLE_PROJECT")

    for name in ("one", "two", "three"):
        repo = git_repo(tmp_path / name)

        def save():
            project = project_resolution.resolve(repo).project
            return service.repository.get_or_create_scope(project).path

        assert _at_once(save) == [name] * 8


def test_a_repo_registered_by_another_process_meanwhile_is_accepted(tmp_path, monkeypatch):
    monkeypatch.delenv("CHRONICLE_PROJECT")
    repo = git_repo(tmp_path / "shared")

    def other_process_registers_and_saves(self, name):
        registry.register(repo, name)
        return True

    monkeypatch.setattr(MemoryRepository, "project_exists", other_process_registers_and_saves)
    assert project_resolution.resolve(repo).project == "shared"


def test_lazy_index_retries_after_a_failed_connection():
    attempts = iter([_unreachable, FakeVectorIndex])
    index = LazyVectorIndex(lambda: next(attempts)())

    with pytest.raises(ConnectionError):
        index.ids()
    assert index.ids() == set()


def test_nothing_is_written_when_qdrant_is_down(tmp_path):
    repository = MemoryRepository(Database(f"sqlite:///{tmp_path / 'down.db'}"))
    working = MemoryService(repository, FakeVectorIndex())
    memory_id = working.add_memory([1.0], "original", "p", "note")
    service = MemoryService(repository, LazyVectorIndex(_unreachable))

    with pytest.raises(ConnectionError):
        service.add_memory([1.0], "lost", "p", "note")
    with pytest.raises(ConnectionError):
        service.set_document([1.0], "lost", "p", "overview", "overview")
    with pytest.raises(ConnectionError):
        service.edit_memory(memory_id, "changed", [1.0])

    assert [row.content for row in repository.all()] == ["original"]


def test_reimporting_a_changed_file_keeps_the_old_memory_when_qdrant_is_down(tmp_path, service, monkeypatch):
    monkeypatch.setattr(embeddings, "embed_text", lambda text: [1.0])
    note = tmp_path / "notes" / "plan.md"
    note.parent.mkdir()
    note.write_text("version one")
    import_cli.import_directory(service, str(note.parent), "p", "note")
    note.write_text("version two")
    service.vector_index = LazyVectorIndex(_unreachable)

    with pytest.raises(ConnectionError):
        import_cli.import_directory(service, str(note.parent), "p", "note")

    assert [(row.content, row.status) for row in service.repository.all()] == [("version one", "active")]
    with service.repository.session_factory() as session:
        assert len(session.scalars(select(Episode)).all()) == 1


class _StopsAfterOneSave(FakeVectorIndex):
    def upsert(self, id, vector, metadata):
        if self.points:
            raise ConnectionError("Qdrant stopped")
        super().upsert(id, vector, metadata)


@pytest.mark.parametrize("already_imported", [False, True])
def test_import_cut_off_halfway_changes_nothing_and_the_next_one_finishes(
    tmp_path, service, monkeypatch, already_imported
):
    monkeypatch.setattr(embeddings, "embed_text", lambda text: [1.0])
    note = tmp_path / "notes" / "plan.md"
    note.parent.mkdir()
    if already_imported:
        note.write_text("version one")
        import_cli.import_directory(service, str(note.parent), "p", "note")
    before = [(row.content, row.status) for row in service.repository.all()]
    pieces = ["first " * 900, "second " * 800]
    note.write_text("\n\n".join(pieces))
    service.vector_index = _StopsAfterOneSave()

    with pytest.raises(ConnectionError):
        import_cli.import_directory(service, str(note.parent), "p", "note")
    assert [(row.content, row.status) for row in service.repository.all()] == before

    service.vector_index = FakeVectorIndex()
    assert import_cli.import_directory(service, str(note.parent), "p", "note") == (1, 1, 0, 0)
    active = service.repository.get_active_by_source_locator_all("p", str(note))
    assert [(row.chunk_index, row.content) for row in active] == list(enumerate(pieces))
    assert service.vector_index.ids() == {row.id for row in active}


def test_saving_a_document_to_a_new_scope_leaves_no_scope_when_qdrant_is_down(service, monkeypatch):
    monkeypatch.setattr(embeddings, "embed_text", lambda text: [1.0])
    service.vector_index = LazyVectorIndex(_unreachable)

    with pytest.raises(ConnectionError):
        server.memory_set_document(slug="work", content="lost", type="overview", scope_path="ghost/scope")

    assert service.list_scopes() == []


class _Client:
    def __init__(self, exists):
        self.exists = exists
        self.indexed = []

    def collection_exists(self, name):
        return self.exists

    def create_collection(self, **kwargs):
        self.exists = True

    def create_payload_index(self, collection_name, field_name, field_schema):
        self.indexed.append(field_name)


@pytest.mark.parametrize(("exists", "indexed"), [(True, []), (False, ["project", "type"])])
def test_payload_indexes_are_only_built_with_a_new_collection(exists, indexed):
    client = _Client(exists)
    qdrant_index.QdrantVectorIndex(client=client, collection="c")
    assert client.indexed == indexed


def test_default_qdrant_url_skips_the_slow_windows_localhost_lookup():
    assert config.DEFAULT_QDRANT_URL == "http://127.0.0.1:6333"
