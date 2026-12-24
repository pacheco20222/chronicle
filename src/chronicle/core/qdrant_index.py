from collections.abc import Mapping, Sequence

from qdrant_client import QdrantClient, models

from chronicle import config
from chronicle.core.vector_index import VectorHit


class QdrantVectorIndex:
    def __init__(
        self,
        client: QdrantClient | None = None,
        collection: str = config.COLLECTION_NAME,
    ):
        self.client = client or QdrantClient(url=config.QDRANT_URL)
        self.collection = collection
        self.ensure_collection()

    def ensure_collection(self) -> None:
        if not self.client.collection_exists(self.collection):
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=models.VectorParams(
                    size=config.VECTOR_SIZE,
                    distance=models.Distance.COSINE,
                ),
            )
            for field in ("project", "type"):
                self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name=field,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )

    def connect(self) -> None:
        """Already connected: the constructor talks to Qdrant."""

    def upsert(self, id: str, vector: Sequence[float], metadata: Mapping[str, str]) -> None:
        self.client.upsert(
            collection_name=self.collection,
            points=[models.PointStruct(id=id, vector=list(vector), payload=dict(metadata))],
        )

    def search(
        self,
        vector: Sequence[float],
        project: str | None,
        k: int,
        filters: Mapping[str, str] | None = None,
    ) -> list[VectorHit]:
        conditions = []
        if project is not None:
            conditions.append(models.FieldCondition(key="project", match=models.MatchValue(value=project)))
        for key, value in (filters or {}).items():
            conditions.append(models.FieldCondition(key=key, match=models.MatchValue(value=value)))
        response = self.client.query_points(
            collection_name=self.collection,
            query=list(vector),
            limit=k,
            query_filter=models.Filter(must=conditions) if conditions else None,
        )
        return [VectorHit(point.id, point.score) for point in response.points]

    def delete(self, id: str) -> None:
        self.client.delete(
            collection_name=self.collection,
            points_selector=models.PointIdsList(points=[id]),
        )

    def all(self, project: str | None = None) -> list[dict]:
        return [
            {"id": record.id, "vector": record.vector, **(record.payload or {})}
            for record in self._scroll(project, with_payload=True, with_vectors=True)
        ]

    def ids(self, project: str | None = None) -> set[str]:
        return {str(record.id) for record in self._scroll(project, with_payload=False, with_vectors=False)}

    def _scroll(self, project: str | None, with_payload: bool, with_vectors: bool) -> list:
        """Every point, page by page: one scroll call stops at its limit."""
        conditions = []
        if project is not None:
            conditions.append(models.FieldCondition(key="project", match=models.MatchValue(value=project)))
        records, offset = [], None
        while True:
            page, offset = self.client.scroll(
                collection_name=self.collection,
                scroll_filter=models.Filter(must=conditions) if conditions else None,
                limit=1000,
                offset=offset,
                with_payload=with_payload,
                with_vectors=with_vectors,
            )
            records.extend(page)
            if offset is None:
                return records
