"""Engine and session helpers.

The database path comes from (in order): an explicit argument, the
``OPSDESK_DB_PATH`` environment variable, or ``var/opsdesk.db`` inside the
project root. Every working copy (fork, branch, worktree) therefore gets its
own database and students never share state.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.models import Base

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "var" / "opsdesk.db"
DB_PATH_ENV = "OPSDESK_DB_PATH"


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is None:
        db_path = os.environ.get(DB_PATH_ENV) or DEFAULT_DB_PATH
    return Path(db_path).expanduser().resolve()


def _enable_foreign_keys(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(db_path: str | Path | None = None, *, read_only: bool = False) -> Engine:
    """Create an engine for the OpsDesk SQLite database.

    ``read_only=True`` opens the file with SQLite's ``mode=ro`` URI flag, so
    writes are rejected by the database engine itself, not by convention.
    """
    path = resolve_db_path(db_path)

    if read_only:
        if not path.exists():
            raise FileNotFoundError(f"Database not found: {path}. Run `python -m app.seed` first.")
        uri = f"{path.as_uri()}?mode=ro"

        def connect() -> sqlite3.Connection:
            return sqlite3.connect(uri, uri=True, check_same_thread=False)

        engine = create_engine("sqlite+pysqlite://", creator=connect, poolclass=NullPool)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        url = URL.create("sqlite+pysqlite", database=str(path))
        engine = create_engine(url, connect_args={"check_same_thread": False})

    event.listen(engine, "connect", _enable_foreign_keys)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)
