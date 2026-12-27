import sqlite3
import threading

_LOCK_REGISTRY_MUTEX = threading.Lock()
_DB_LOCKS: dict[int, threading.RLock] = {}


def get_db_lock(conn: sqlite3.Connection) -> threading.RLock:
    """Return a per-connection reentrant lock for thread-safe transactions."""
    key = id(conn)
    with _LOCK_REGISTRY_MUTEX:
        lock = _DB_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _DB_LOCKS[key] = lock
        return lock


def get_db(db_path: str = "backend/state.db") -> sqlite3.Connection:
    """Return a WAL-enabled sqlite3 connection.

    The connection runs in autocommit mode (``isolation_level=None``) so
    callers own transaction boundaries explicitly: wrap
    read-then-write sequences in ``BEGIN IMMEDIATE`` ... ``COMMIT`` and
    roll back on failure. Callers sharing a connection across threads
    must synchronize with ``get_db_lock(conn)``.
    """
    conn = sqlite3.connect(
        db_path,
        timeout=30.0,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn
