from pathlib import Path
from threading import Lock
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from chronicle.storage.models import Base

# Alembic keeps the running migration in module globals, so two at once in one
# process corrupt each other.
_migration_lock = Lock()


class Database:
    def __init__(self, url: str):
        self.url = url
        self.path = self._path_from_url(url)
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            url,
            connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
        )
        if url.startswith("sqlite"):
            event.listen(self.engine, "connect", self._enable_foreign_keys)
        self._run_migrations()
        self.session_factory = sessionmaker(self.engine, expire_on_commit=False)

    def _run_migrations(self) -> None:
        # Migrations ship inside the package, so this works from a wheel too
        # (no alembic.ini needed: the `alembic` CLI uses the repo's ini).
        alembic_config = Config()
        alembic_config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
        alembic_config.set_main_option("sqlalchemy.url", self.url)
        with _migration_lock, self.engine.connect() as connection:
            alembic_config.attributes["connection"] = connection
            alembic_config.attributes["configure_logger"] = False
            command.upgrade(alembic_config, "head")

    @staticmethod
    def _enable_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    @staticmethod
    def _path_from_url(url: str) -> Path | None:
        if url in {"sqlite://", "sqlite:///:memory:"}:
            return None
        if url.startswith("sqlite:///"):
            return Path(url.removeprefix("sqlite:///")).expanduser().resolve()
        return None
