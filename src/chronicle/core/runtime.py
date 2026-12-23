from threading import Lock

from chronicle import config
from chronicle.core.lazy_index import LazyVectorIndex
from chronicle.core.null_index import NullVectorIndex
from chronicle.core.repository import MemoryRepository
from chronicle.core.service import MemoryService
from chronicle.core.vector_index import VectorIndex
from chronicle.storage.database import Database


_runtime: MemoryService | None = None
_runtime_lock = Lock()


def _connect_qdrant() -> VectorIndex:
    from chronicle.core.qdrant_index import QdrantVectorIndex

    return QdrantVectorIndex()


def create_runtime(vector_index: VectorIndex | None = None, database: Database | None = None) -> MemoryService:
    database = database or Database(config.sqlite_url())
    if vector_index is None:
        if config.semantic_enabled():
            from chronicle.embeddings import require_semantic_deps

            require_semantic_deps()
            vector_index = LazyVectorIndex(_connect_qdrant)
        else:
            vector_index = NullVectorIndex()
    from chronicle.vault.mirror import VaultMirror

    service = MemoryService(MemoryRepository(database), vector_index)
    service.observers.append(VaultMirror(service).on_memories_changed)
    return service


def get_runtime() -> MemoryService:
    global _runtime
    with _runtime_lock:
        if _runtime is None:
            _runtime = create_runtime()
        return _runtime


def reset_runtime() -> None:
    global _runtime
    _runtime = None
