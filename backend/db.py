import sqlite3


def get_db(db_path: str = "backend/state.db") -> sqlite3.Connection:
    """Return a WAL-enabled sqlite3 connection.

    The connection runs in autocommit mode (``isolation_level=None``) so
    callers own transaction boundaries explicitly: wrap
    read-then-write sequences in ``BEGIN IMMEDIATE`` ... ``COMMIT`` and
    roll back on failure. This keeps validation and the write in one
    atomic unit, which matters for the WAL task-state database.
    """
    # The connection is used from FastAPI's thread-pooled endpoints (and
    # TestClient's portal thread), so allow cross-thread use. All
    # read-then-write sequences in StateMachine are already serialized
    # with BEGIN IMMEDIATE, so callers never hold the connection open
    # across threads concurrently.
    conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn
