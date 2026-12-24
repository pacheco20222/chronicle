import re
from collections.abc import Iterable
from datetime import datetime
import uuid

from sqlalchemy import Select, String, Text, column, func, select, table, text, update
from sqlalchemy.dialects.sqlite import insert

from chronicle.storage.database import Database
from chronicle.storage.models import Episode, Memory, Scope, Source, utc_now


HIDDEN_STATUSES = {"superseded", "deleted", "wrong"}
memory_fts = table("memory_fts", column("memory_id", String), column("content", Text))


_STOPWORDS = frozenset(
    "a an and are as at be but by did do does for from had has have how i in is it its "
    "of on or that the their this to was we were what when where which who why will with".split()
)


def query_words(query_text: str) -> list[str]:
    """The distinct words of a query that keyword search looks for."""
    tokens = re.findall(r"\w+", query_text.lower())
    kept = [t for t in tokens if t not in _STOPWORDS] or tokens
    return list(dict.fromkeys(kept))


def _fts_query(query_text: str) -> str | None:
    """Turn free text into a safe FTS5 query: every word is quoted (so user
    text can never be read as an FTS5 operator) and prefix-matched, and words
    are OR-ed so a natural-language question still finds a memory that holds
    only some of them; bm25 ranks the ones that match more of them first."""
    words = query_words(query_text)
    if not words:
        return None
    return " OR ".join(f'"{word}"*' for word in words)


def _require_project(project: str) -> str:
    if not project:
        raise ValueError("project must not be empty")
    return project


class MemoryRepository:
    def __init__(self, database: Database):
        self.database = database
        self.session_factory = database.session_factory

    def project_exists(self, name: str) -> bool:
        with self.session_factory() as session:
            if session.scalar(select(Memory.id).where(Memory.project == name).limit(1)) is not None:
                return True
            return session.scalar(select(Scope.id).where(Scope.name == name).limit(1)) is not None

    def create_memory(
        self,
        *,
        id: str,
        project: str,
        type_: str,
        content: str,
        source: str | None = None,
        status: str = "active",
        supersedes: str | None = None,
        slug: str | None = None,
        confidence: float | None = None,
        extraction_method: str | None = None,
        episode_id: str | None = None,
        chunk_index: int | None = None,
        source_kind: str = "external",
    ) -> Memory:
        project = _require_project(project)
        with self.session_factory() as session:
            source_id = None
            if source is not None:
                source_row = session.scalar(
                    select(Source).where(
                        Source.project == project, Source.locator == source, Source.kind == source_kind
                    )
                )
                if source_row is None:
                    source_row = Source(id=str(uuid.uuid4()), project=project, locator=source, kind=source_kind)
                    session.add(source_row)
                source_id = source_row.id
            created_at = utc_now()
            row = Memory(
                id=id,
                project=project,
                type=type_,
                content=content,
                status=status,
                created_at=created_at,
                valid_at=created_at,
                source_id=source_id,
                episode_id=episode_id,
                supersedes=supersedes,
                slug=slug,
                confidence=confidence,
                extraction_method=extraction_method,
                chunk_index=chunk_index,
                relations=[{"type": "supersedes", "target": supersedes}] if supersedes else [],
            )
            session.add(row)
            if supersedes is not None:
                invalid_at = utc_now()
                session.execute(
                    update(Memory)
                    .where(Memory.id == supersedes)
                    .values(status="superseded", invalid_at=invalid_at, updated_at=invalid_at)
                )
            session.commit()
            return row

    def replace_source_chunks(
        self, *, project: str, locator: str, title: str, type_: str,
        chunks: list[tuple[str, str]], replaced_ids: list[str],
    ) -> None:
        """Save every (id, content) chunk of a file as one new episode and hide the old ones, all or nothing."""
        project = _require_project(project)
        with self.session_factory() as session:
            source_row = session.scalar(
                select(Source).where(
                    Source.project == project, Source.locator == locator, Source.kind == "external"
                )
            )
            if source_row is None:
                source_row = Source(id=str(uuid.uuid4()), project=project, locator=locator)
                session.add(source_row)
                session.flush()
            episode = Episode(
                id=str(uuid.uuid4()),
                project=project,
                source_id=source_row.id,
                title=title,
            )
            session.add(episode)
            session.flush()
            for index, (memory_id, content) in enumerate(chunks):
                created_at = utc_now()
                session.add(Memory(
                    id=memory_id,
                    project=project,
                    type=type_,
                    content=content,
                    status="active",
                    created_at=created_at,
                    valid_at=created_at,
                    source_id=source_row.id,
                    episode_id=episode.id,
                    chunk_index=index if len(chunks) > 1 else None,
                    relations=[],
                ))
            replaced_at = utc_now()
            session.execute(
                update(Memory)
                .where(Memory.id.in_(replaced_ids))
                .values(status="superseded", invalid_at=replaced_at, updated_at=replaced_at)
            )
            session.commit()

    def upsert_document(
        self,
        *,
        id: str,
        project: str,
        slug: str,
        type_: str,
        content: str,
        confidence: float | None = None,
        extraction_method: str | None = None,
    ) -> Memory:
        project = _require_project(project)
        with self.session_factory() as session:
            row = session.scalar(select(Memory).where(Memory.project == project, Memory.slug == slug))
            if row is None:
                row = Memory(
                    id=id,
                    project=project,
                    slug=slug,
                    type=type_,
                    content=content,
                    confidence=confidence,
                    extraction_method=extraction_method,
                )
                session.add(row)
            else:
                row.type = type_
                row.content = content
                row.confidence = confidence
                row.extraction_method = extraction_method
                row.updated_at = utc_now()
            session.commit()
            return row

    def get(self, memory_id: str) -> Memory | None:
        with self.session_factory() as session:
            return session.scalar(select(Memory).where(Memory.id == memory_id))

    def find_by_id_prefix(self, id_prefix: str, project: str | None, limit: int) -> list[Memory]:
        statement = select(Memory).where(Memory.id.startswith(id_prefix, autoescape=True))
        if project is not None:
            statement = statement.where(Memory.project == project)
        with self.session_factory() as session:
            return list(session.scalars(statement.order_by(Memory.id).limit(limit)).all())

    def set_confidence(self, memory_id: str, confidence: float) -> None:
        with self.session_factory() as session:
            session.execute(
                update(Memory)
                .where(Memory.id == memory_id)
                .values(confidence=confidence, updated_at=utc_now())
            )
            session.commit()

    def edit_content(self, memory_id: str, content: str) -> None:
        with self.session_factory() as session:
            session.execute(
                update(Memory)
                .where(Memory.id == memory_id)
                .values(content=content, updated_at=utc_now())
            )
            session.commit()

    def get_by_ids(self, memory_ids: Iterable[str]) -> dict[str, Memory]:
        ids = list(memory_ids)
        if not ids:
            return {}
        with self.session_factory() as session:
            rows = session.scalars(select(Memory).where(Memory.id.in_(ids))).all()
            return {row.id: row for row in rows}

    def get_document(self, project: str, slug: str) -> Memory | None:
        project = _require_project(project)
        with self.session_factory() as session:
            return session.scalar(select(Memory).where(Memory.project == project, Memory.slug == slug))

    def latest_overview_document(self, project: str) -> Memory | None:
        """Newest visible overview document of a project, whatever its slug."""
        project = _require_project(project)
        statement = (
            select(Memory)
            .where(
                Memory.project == project,
                Memory.slug.isnot(None),
                Memory.type == "overview",
                Memory.status.not_in(HIDDEN_STATUSES),
            )
            .order_by(func.coalesce(Memory.updated_at, Memory.created_at).desc())
            .limit(1)
        )
        with self.session_factory() as session:
            return session.scalar(statement)

    def memory_projects(self, ids: Iterable[str]) -> dict[str, str]:
        """Resolve ownership without loading any memory content."""
        ids = list(ids)
        if not ids:
            return {}
        with self.session_factory() as session:
            return dict(session.execute(select(Memory.id, Memory.project).where(Memory.id.in_(ids))).all())

    def inbound_relations(self, project: str, target_ids: set[str]) -> list[tuple[str, str, str]]:
        project = _require_project(project)
        if not target_ids:
            return []
        with self.session_factory() as session:
            rows = session.execute(
                select(Memory.id, Memory.relations, Memory.supersedes).where(Memory.project == project)
            )
            result = set()
            for source, relations, predecessor in rows:
                for relation in relations or []:
                    if relation.get("target") in target_ids:
                        result.add((source, relation["type"], relation["target"]))
                if predecessor in target_ids:
                    result.add((source, "supersedes", predecessor))
            return sorted(result)

    def project_memory_ids(self, projects: list[str]) -> set[str]:
        """Metadata-only target set for one bounded opt-in list."""
        with self.session_factory() as session:
            return set(session.scalars(select(Memory.id).where(Memory.project.in_(projects))))

    def get_active_by_source_locator(self, project: str, locator: str) -> Memory | None:
        project = _require_project(project)
        statement = (
            select(Memory)
            .join(Source, Memory.source_id == Source.id)
            .where(
                Memory.project == project,
                Source.project == project,
                Source.locator == locator,
                Source.kind != "reference",
                Memory.status.not_in(HIDDEN_STATUSES),
            )
            .order_by(Memory.created_at.desc())
            .limit(1)
        )
        with self.session_factory() as session:
            return session.scalar(statement)

    def get_by_source(self, source_id: str) -> list[Memory]:
        with self.session_factory() as session:
            rows = session.scalars(
                select(Memory).where(Memory.source_id == source_id)
            ).all()
            return sorted(rows, key=lambda row: (row.chunk_index is None, row.chunk_index or 0))

    def get_active_by_source_locator_all(self, project: str, locator: str) -> list[Memory]:
        project = _require_project(project)
        statement = (
            select(Memory)
            .join(Source, Memory.source_id == Source.id)
            .where(
                Memory.project == project,
                Source.project == project,
                Source.locator == locator,
                Source.kind != "reference",
                Memory.status.not_in(HIDDEN_STATUSES),
            )
        )
        with self.session_factory() as session:
            rows = session.scalars(statement).all()
            return sorted(rows, key=lambda row: (row.chunk_index is None, row.chunk_index or 0))

    def set_status(self, memory_id: str, status: str) -> None:
        with self.session_factory() as session:
            updated_at = utc_now()
            values = {"status": status, "updated_at": updated_at}
            if status in {"superseded", "expired", "wrong"}:
                values["invalid_at"] = updated_at
            session.execute(
                update(Memory)
                .where(Memory.id == memory_id)
                .values(**values)
            )
            session.commit()

    def link(self, source_id: str, relation_type: str, target_id: str) -> None:
        with self.session_factory() as session:
            source = session.scalar(select(Memory).where(Memory.id == source_id))
            if source is None:
                raise ValueError(f"no memory found with id {source_id!r}")
            source.relations = [*(source.relations or []), {"type": relation_type, "target": target_id}]
            source.updated_at = utc_now()
            if relation_type == "supersedes":
                target = session.scalar(select(Memory).where(Memory.id == target_id))
                if target is not None:
                    invalid_at = utc_now()
                    target.status = "superseded"
                    target.invalid_at = invalid_at
                    target.updated_at = invalid_at
            session.commit()

    def find_relation_sources(self, relation_type: str, target_id: str) -> list[Memory]:
        with self.session_factory() as session:
            candidates = session.scalars(
                select(Memory).where(Memory.relations.isnot(None))
            ).all()
            return [
                row
                for row in candidates
                if any(
                    relation.get("type") == relation_type and relation.get("target") == target_id
                    for relation in (row.relations or [])
                )
            ]

    def lexical(
        self,
        project: str | None,
        query_text: str,
        type_: str | None,
        limit: int,
        include_superseded: bool,
    ) -> list[Memory]:
        if project is not None:
            project = _require_project(project)
        fts_query = _fts_query(query_text)
        if fts_query is None:
            return []
        statement: Select[tuple[Memory]] = (
            select(Memory)
            .join(memory_fts, memory_fts.c.memory_id == Memory.id)
            .where(memory_fts.c.content.match(fts_query))
        )
        if project is not None:
            statement = statement.where(Memory.project == project)
        if type_ is not None:
            statement = statement.where(Memory.type == type_)
        if not include_superseded:
            statement = statement.where(Memory.status.not_in(HIDDEN_STATUSES))
        else:
            statement = statement.where(Memory.status != "deleted")
        statement = statement.order_by(text("bm25(memory_fts)"), Memory.created_at.desc()).limit(limit)
        with self.session_factory() as session:
            return list(session.scalars(statement).all())

    def recent(
        self,
        project: str,
        type_: str,
        limit: int,
        include_superseded: bool,
    ) -> list[Memory]:
        project = _require_project(project)
        statement = select(Memory).where(Memory.project == project, Memory.type == type_)
        if not include_superseded:
            statement = statement.where(Memory.status.not_in(HIDDEN_STATUSES))
        else:
            statement = statement.where(Memory.status != "deleted")
        statement = statement.order_by(Memory.created_at.desc()).limit(limit)
        with self.session_factory() as session:
            return list(session.scalars(statement).all())

    def all(self, project: str | None = None) -> list[Memory]:
        statement = select(Memory)
        if project is not None:
            statement = statement.where(Memory.project == project)
        with self.session_factory() as session:
            return list(session.scalars(statement.order_by(Memory.created_at)).all())

    def get_scope_by_path(self, path: str) -> Scope | None:
        with self.session_factory() as session:
            return session.scalar(select(Scope).where(Scope.path == path))

    def get_or_create_scope(self, path: str) -> Scope:
        segments = [segment for segment in path.split("/") if segment]
        if not segments:
            raise ValueError("scope path must not be empty")
        with self.session_factory() as session:
            parent_id = None
            current_path = ""
            scope_row = None
            for segment in segments:
                current_path = f"{current_path}/{segment}" if current_path else segment
                find_scope = select(Scope).where(Scope.path == current_path)
                scope_row = session.scalar(find_scope)
                if scope_row is None:
                    # Another thread or process may create it first; use theirs then.
                    session.execute(
                        insert(Scope)
                        .values(id=str(uuid.uuid4()), name=segment, parent_id=parent_id, path=current_path)
                        .on_conflict_do_nothing(index_elements=["path"])
                    )
                    scope_row = session.scalars(find_scope).one()
                parent_id = scope_row.id
            session.commit()
            return scope_row

    def list_scopes(self, prefix: str = "") -> list[Scope]:
        with self.session_factory() as session:
            statement = select(Scope)
            if prefix:
                statement = statement.where(
                    (Scope.path == prefix) | (Scope.path.like(f"{prefix}/%"))
                )
            return list(session.scalars(statement.order_by(Scope.path)).all())

    def child_scope_count(self, scope_id: str) -> int:
        with self.session_factory() as session:
            return session.scalar(
                select(text("count(*)")).select_from(Scope).where(Scope.parent_id == scope_id)
            ) or 0

    def reparent_scope(self, path: str, new_parent_path: str | None) -> Scope:
        with self.session_factory() as session:
            scope_row = session.scalar(select(Scope).where(Scope.path == path))
            if scope_row is None:
                raise ValueError(f"no scope found at path {path!r}")

            new_parent_id = None
            new_prefix = ""
            if new_parent_path is not None:
                if new_parent_path == path or new_parent_path.startswith(f"{path}/"):
                    raise ValueError("cannot move a scope under its own descendant")
                parent_row = session.scalar(select(Scope).where(Scope.path == new_parent_path))
                if parent_row is None:
                    raise ValueError(f"no scope found at path {new_parent_path!r}")
                new_parent_id = parent_row.id
                new_prefix = new_parent_path

            old_path = scope_row.path
            new_path = f"{new_prefix}/{scope_row.name}" if new_prefix else scope_row.name
            scope_row.parent_id = new_parent_id
            scope_row.path = new_path
            session.flush()

            descendants = session.scalars(
                select(Scope).where(Scope.path.like(f"{old_path}/%"))
            ).all()
            for descendant in descendants:
                descendant.path = new_path + descendant.path[len(old_path):]

            session.commit()
            return scope_row
