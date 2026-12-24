from threading import Lock
from typing import Callable, Mapping, Sequence

from chronicle.core.vector_index import VectorHit, VectorIndex


class LazyVectorIndex:
    """Connects on first use, so commands that only read SQLite never wait on
    (or fail because of) the vector store."""

    def __init__(self, connect: Callable[[], VectorIndex]):
        self._open = connect
        self._index: VectorIndex | None = None
        self._lock = Lock()

    def _connected(self) -> VectorIndex:
        with self._lock:
            if self._index is None:
                self._index = self._open()
            return self._index

    def connect(self) -> None:
        self._connected()

    def upsert(self, id: str, vector: Sequence[float], metadata: Mapping[str, str]) -> None:
        self._connected().upsert(id, vector, metadata)

    def search(
        self,
        vector: Sequence[float],
        project: str | None,
        k: int,
        filters: Mapping[str, str] | None = None,
    ) -> list[VectorHit]:
        return self._connected().search(vector, project, k, filters)

    def delete(self, id: str) -> None:
        self._connected().delete(id)

    def all(self, project: str | None = None) -> list[dict]:
        return self._connected().all(project)

    def ids(self, project: str | None = None) -> set[str]:
        return self._connected().ids(project)
