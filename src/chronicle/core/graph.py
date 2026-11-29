import math


K_NEIGHBORS = 3
MIN_SIMILARITY = 0.3


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


def explicit_relations(record: dict) -> list[dict]:
    relations = list(record.get("relations") or [])
    supersedes = record.get("supersedes")
    if supersedes and not any(
        relation.get("type") == "supersedes" and relation.get("target") == supersedes
        for relation in relations
    ):
        relations.append({"type": "supersedes", "target": supersedes})
    return relations


def _nearest_neighbors(
    records: list[dict], k: int, cross_project: bool, min_similarity: float
) -> dict[tuple[int, int], float]:
    """Each record's `k` most similar others (index pair -> cosine similarity).

    Pairwise cosine over every record is n^2 x dimensions: minutes in plain
    Python at a thousand memories, milliseconds with numpy (installed with the
    semantic extra, which is also what produces the vectors).
    """
    try:
        import numpy as np
    except ImportError:
        return _nearest_neighbors_plain(records, k, cross_project, min_similarity)

    n = len(records)
    dimensions = max((len(r["vector"] or ()) for r in records), default=0)
    if n == 0 or dimensions == 0:
        return {}
    vectors = np.zeros((n, dimensions), dtype=np.float32)
    for i, record in enumerate(records):
        vector = record["vector"]
        if vector is not None and len(vector) == dimensions:
            vectors[i] = vector
    norms = np.linalg.norm(vectors, axis=1)
    vectors /= np.where(norms > 0, norms, 1.0)[:, None]
    similarity = vectors @ vectors.T
    np.fill_diagonal(similarity, -1.0)
    if not cross_project:
        projects = np.array([r["project"] for r in records])
        similarity[projects[:, None] != projects[None, :]] = -1.0
    edges: dict[tuple[int, int], float] = {}
    for i in range(n):
        row = similarity[i]
        candidates = np.nonzero(row >= min_similarity)[0]
        for j in candidates[np.argsort(-row[candidates], kind="stable")[:k]]:
            edges[(min(i, int(j)), max(i, int(j)))] = float(row[j])
    return edges


def _nearest_neighbors_plain(
    records: list[dict], k: int, cross_project: bool, min_similarity: float
) -> dict[tuple[int, int], float]:
    n = len(records)
    edges: dict[tuple[int, int], float] = {}
    for i in range(n):
        scored = []
        for j in range(n):
            if j == i or not (cross_project or records[j]["project"] == records[i]["project"]):
                continue
            similarity = cosine(records[i]["vector"], records[j]["vector"])
            if similarity >= min_similarity:
                scored.append((j, similarity))
        for j, similarity in sorted(scored, key=lambda pair: -pair[1])[:k]:
            edges[(min(i, j), max(i, j))] = similarity
    return edges


def build_graph_data(
    records: list[dict],
    k: int = K_NEIGHBORS,
    cross_project: bool = False,
    min_similarity: float = MIN_SIMILARITY,
    current_project: str | None = None,
) -> dict:
    semantic_edges = _nearest_neighbors(records, k, cross_project, min_similarity)

    latest_checkpoint = {}
    for record in records:
        if record["type"] == "checkpoint" and record.get("created_at", "") > latest_checkpoint.get(record["project"], ("", ""))[0]:
            latest_checkpoint[record["project"]] = (record.get("created_at", ""), record["id"])

    def role(record: dict) -> str:
        if record["type"] == "overview" or (record.get("slug") and record.get("slug") == record["project"]):
            return "core"
        if latest_checkpoint.get(record["project"], ("", None))[1] == record["id"]:
            return "latest"
        return ""

    nodes = [
        {
            "id": record["id"],
            "project": record["project"],
            "type": record["type"],
            "content": record["content"],
            "slug": record.get("slug"),
            "created_at": record.get("created_at"),
            "status": record.get("status") or "active",
            "role": role(record),
            "source_id": record.get("source_id"),
            "source": record.get("source"),
            "episode_id": record.get("episode_id"),
            "episode_title": record.get("episode_title"),
            "confidence": record.get("confidence"),
            "extraction_method": record.get("extraction_method"),
            "valid_at": record.get("valid_at"),
            "invalid_at": record.get("invalid_at"),
            "supersedes": record.get("supersedes"),
            "relations": record.get("relations"),
        }
        for record in records
    ]
    edges = [
        {
            "source": records[i]["id"],
            "target": records[j]["id"],
            "sim": round(similarity, 3),
            "kind": "semantic",
        }
        for (i, j), similarity in semantic_edges.items()
    ]
    id_to_index = {record["id"]: idx for idx, record in enumerate(records)}
    for record in records:
        for relation in explicit_relations(record):
            target = relation.get("target")
            if target not in id_to_index or target == record["id"]:
                continue
            edges.append(
                {
                    "source": record["id"],
                    "target": target,
                    "sim": 0.8,
                    "kind": "explicit",
                    "relation": relation.get("type"),
                }
            )
    return {"nodes": nodes, "edges": edges, "k": k, "current_project": current_project}
