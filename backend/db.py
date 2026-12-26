import os
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from fastapi import Request
from psycopg import Connection
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[1]
DATABASE_DIR = ROOT / "database"
load_dotenv(ROOT / ".env")


def create_pool() -> ConnectionPool:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be set before starting the backend.")
    return ConnectionPool(database_url, min_size=1, max_size=10, timeout=10, open=True)


def execute_script(conn: Connection, script: str) -> None:
    if script.strip():
        conn.execute(script, prepare=False)


def initialize_database(pool: ConnectionPool) -> None:
    migrations = DATABASE_DIR / "migrations"
    with pool.connection() as conn:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (728451230,))
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            for path in sorted(migrations.glob("*.sql")):
                exists = conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE filename = %s",
                    (path.name,),
                ).fetchone()
                if exists:
                    continue
                execute_script(conn, path.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )


def run_seed_once(conn: Connection, filename: str, seed: Callable[[Connection], None]) -> None:
    with conn.transaction():
        applied = conn.execute(
            """
            INSERT INTO schema_seeds (filename) VALUES (%s)
            ON CONFLICT (filename) DO NOTHING
            RETURNING filename
            """,
            (filename,),
        ).fetchone()
        if applied:
            seed(conn)


@contextmanager
def connection_from_request(request: Request) -> Iterator[Connection]:
    pool: ConnectionPool = request.app.state.pool
    with pool.connection() as conn:
        yield conn


def get_connection(request: Request) -> Iterator[Connection]:
    with connection_from_request(request) as conn:
        yield conn
