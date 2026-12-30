"""PostgreSQL database connection pooling and idempotent schema initialization."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import Connection

from narsa_chatbot.config import get_settings

logger = logging.getLogger(__name__)
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


class DatabaseError(RuntimeError):
    """Raised when the database cannot be reached or configured."""


class _SimpleConnectionPool:
    """Thread-safe LIFO connection pool for psycopg3 with zero extra dependencies."""

    def __init__(self, dsn: str, *, max_size: int = 20, connect_timeout: int = 5) -> None:
        self.dsn = dsn
        self.max_size = max_size
        self.connect_timeout = connect_timeout
        self._idle: queue.LifoQueue[Connection] = queue.LifoQueue(maxsize=max_size)
        self._lock = threading.Lock()
        self._open_count = 0

    def _new_connection(self) -> Connection:
        return psycopg.connect(self.dsn, connect_timeout=self.connect_timeout)

    def acquire(self) -> Connection:
        # Reuse a healthy idle connection when available.
        while True:
            try:
                conn = self._idle.get_nowait()
            except queue.Empty:
                break
            if not conn.closed and not conn.broken:
                return conn
            self._discard(conn)

        with self._lock:
            can_open = self._open_count < self.max_size
            if can_open:
                self._open_count += 1
        if can_open:
            try:
                return self._new_connection()
            except Exception:
                with self._lock:
                    self._open_count -= 1
                raise

        # Pool saturated: wait briefly for a returned connection.
        try:
            conn = self._idle.get(timeout=self.connect_timeout)
        except queue.Empty as exc:
            raise DatabaseError("Pool de connexions PostgreSQL saturé.") from exc
        if conn.closed or conn.broken:
            self._discard(conn)
            with self._lock:
                self._open_count += 1
            try:
                return self._new_connection()
            except Exception:
                with self._lock:
                    self._open_count -= 1
                raise
        return conn

    def release(self, conn: Connection) -> None:
        if conn.closed or conn.broken:
            self._discard(conn)
            return
        try:
            self._idle.put_nowait(conn)
        except queue.Full:
            self._discard(conn)

    def _discard(self, conn: Connection) -> None:
        try:
            conn.close()
        except psycopg.Error:
            pass
        finally:
            with self._lock:
                if self._open_count > 0:
                    self._open_count -= 1

    def close_all(self) -> None:
        while True:
            try:
                conn = self._idle.get_nowait()
            except queue.Empty:
                break
            self._discard(conn)


_pools: dict[str, _SimpleConnectionPool] = {}
_pools_lock = threading.Lock()


def _get_pool(dsn: str) -> _SimpleConnectionPool:
    with _pools_lock:
        pool = _pools.get(dsn)
        if pool is None:
            pool = _SimpleConnectionPool(dsn, max_size=20, connect_timeout=5)
            _pools[dsn] = pool
        return pool


def close_db_pools() -> None:
    """Close all idle pooled PostgreSQL connections (e.g. on app shutdown)."""
    with _pools_lock:
        pools = list(_pools.values())
        _pools.clear()
    for pool in pools:
        pool.close_all()


def get_database_url() -> str:
    """Return the configured PostgreSQL connection URI."""
    database_url = get_settings().database_url
    if not database_url:
        raise DatabaseError(
            "DATABASE_URL n'est pas configurée dans le fichier .env"
        )
    return database_url


def get_db_connection(database_url: str | None = None) -> Connection:
    """Create and return a new standalone PostgreSQL connection."""
    url = database_url or get_database_url()
    try:
        return psycopg.connect(url, connect_timeout=5)
    except psycopg.Error as exc:
        logger.error("PostgreSQL connection failed: %s", type(exc).__name__)
        raise DatabaseError("Base de données PostgreSQL indisponible.") from exc


@contextmanager
def db_session(database_url: str | None = None) -> Iterator[Connection]:
    """Borrow a pooled PostgreSQL connection for a transaction."""
    url = database_url or get_database_url()
    pool = _get_pool(url)
    try:
        conn = pool.acquire()
    except psycopg.Error as exc:
        logger.error("PostgreSQL connection failed: %s", type(exc).__name__)
        raise DatabaseError("Base de données PostgreSQL indisponible.") from exc
    try:
        yield conn
        conn.commit()
    except Exception:
        if not conn.closed and not conn.broken:
            conn.rollback()
        raise
    finally:
        pool.release(conn)


def init_db(database_url: str | None = None) -> None:
    """Apply the idempotent SQL schema while preserving existing data."""
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with db_session(database_url) as conn, conn.cursor() as cur:
        cur.execute(sql)
    logger.info("PostgreSQL schema initialized successfully.")


def check_db_health(database_url: str | None = None) -> dict[str, object]:
    """Check database reachability and return non-sensitive health metadata."""
    try:
        with db_session(database_url) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return {"status": "ok", "engine": "postgresql", "pooled": True}
    except (DatabaseError, psycopg.Error) as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return {"status": "unavailable", "engine": "postgresql", "pooled": True}
