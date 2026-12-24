import pytest

from chronicle import application, embeddings, server

PROJECT = "chronicle-test"


@pytest.fixture(autouse=True)
def fake_embedding(monkeypatch):
    monkeypatch.setattr(embeddings, "embed_text", lambda text: [1.0])


class _NoVectors:
    def __getattr__(self, name):
        raise AssertionError(f"vector index used: {name}")


def test_keyword_search_never_embeds_or_opens_the_vector_index(service, monkeypatch):
    memory_id = application.add_memory(service, "Deploy runs on merge", "note")["id"]
    monkeypatch.setattr(embeddings, "embed_text", lambda text: pytest.fail("model loaded"))
    service.vector_index = _NoVectors()

    hits = application.search(service, "deploy", semantic=False)
    everywhere = application.search_all_projects(service, "deploy", semantic=False)

    assert [hit["id"] for hit in hits] == [hit["id"] for hit in everywhere] == [memory_id]


def test_mcp_and_shared_operations_agree(service):
    saved = server.memory_add("Deploy runs on merge", "decision")
    server.memory_set_document(PROJECT, "The overview", "overview")

    assert application.search(service, "deploy") == server.memory_search("deploy")
    assert application.get_latest(service, "decision") == server.memory_get_latest("decision")
    assert application.get_document(service, PROJECT) == server.memory_get_document(PROJECT)
    assert application.find_memory(service, saved["id"][:8], PROJECT)["id"] == saved["id"]


def _save(service, memory_id, project=PROJECT):
    service.repository.create_memory(id=memory_id, project=project, type_="note", content=memory_id)


def test_find_memory_refuses_other_projects_and_ambiguous_prefixes(service):
    _save(service, "aaaa1111-1")
    _save(service, "aaaa2222-2")
    _save(service, "bbbb3333-3", project="other")

    with pytest.raises(ValueError, match="aaaa1111.*aaaa2222"):
        application.find_memory(service, "aaaa", PROJECT)
    with pytest.raises(ValueError, match="belongs to project 'other'"):
        application.find_memory(service, "bbbb", PROJECT)
    with pytest.raises(ValueError, match="no memory"):
        application.find_memory(service, "aaaa_", PROJECT)
    assert application.find_memory(service, "bbbb", None)["project"] == "other"
