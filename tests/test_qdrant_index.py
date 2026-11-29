import uuid

import pytest

from chronicle.core.qdrant_index import QdrantVectorIndex


def test_qdrant_adapter_round_trip_against_local_service():
    collection = f"chronicle_test_{uuid.uuid4().hex}"
    try:
        index = QdrantVectorIndex(collection=collection)
    except Exception as exc:
        pytest.skip(f"local Qdrant unavailable: {type(exc).__name__}")

    memory_id = str(uuid.uuid4())
    try:
        index.upsert(memory_id, [1.0] * 768, {"project": "p", "type": "note"})
        hits = index.search([1.0] * 768, "p", 1, {"type": "note"})
        assert hits[0].id == memory_id
    finally:
        index.delete(memory_id)
        index.client.delete_collection(collection)


class _PagedClient:
    """Scroll stub: hands out points two at a time like a real paged scroll."""

    def __init__(self, ids):
        self.ids = ids
        self.calls = []

    def scroll(self, collection_name, scroll_filter, limit, offset, with_payload, with_vectors):
        self.calls.append({"with_payload": with_payload, "with_vectors": with_vectors})
        start = offset or 0
        page = [type("Record", (), {"id": point_id, "vector": None, "payload": None}) for point_id in self.ids[start : start + 2]]
        next_offset = start + 2 if start + 2 < len(self.ids) else None
        return page, next_offset


def test_ids_reads_every_page_without_vectors_or_payload():
    index = QdrantVectorIndex.__new__(QdrantVectorIndex)
    index.client = _PagedClient(["a", "b", "c", "d", "e"])
    index.collection = "c"

    assert index.ids() == {"a", "b", "c", "d", "e"}
    assert len(index.client.calls) == 3
    assert all(call == {"with_payload": False, "with_vectors": False} for call in index.client.calls)
