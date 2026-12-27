from pathlib import Path

from backend.db import get_db


class StateMachine:
    VALID_STATES = {
        "backlog", "assigned", "in_progress", "in_review",
        "testing", "blocked", "needs_human", "done",
    }

    # Valid transitions between states.
    # `done` is reachable only from `needs_human`; the full chain is
    # backlog -> assigned -> in_progress -> in_review -> testing ->
    # blocked -> needs_human -> done
    TRANSITIONS = {
        "backlog": {"assigned"},
        "assigned": {"in_progress"},
        "in_progress": {"in_review"},
        "in_review": {"testing"},
        "testing": {"blocked"},
        "blocked": {"needs_human"},
        "needs_human": {"done"},
        "done": set(),
    }

    def __init__(self, db_path: str = "backend/state.db"):
        self.db_path = Path(db_path)
        self.conn = get_db(str(self.db_path))
        self._create_table()

    def _create_table(self):
        with self.conn:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL
                )
                """
            )

    def update_status(self, task_id: str, new_status: str):
        if new_status not in self.VALID_STATES:
            raise ValueError(f"Invalid status: {new_status}")

        # Atomic check-then-write: BEGIN IMMEDIATE acquires the database
        # write lock up front, so two concurrent workers cannot both pass
        # validation and then clobber each other's status.
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = self.conn.execute(
                "SELECT status FROM tasks WHERE task_id = ?", (task_id,)
            )
            row = cursor.fetchone()

            if row is None:
                # First write for this task_id must always be "backlog".
                if new_status != "backlog":
                    raise ValueError(
                        "New tasks must start in 'backlog'"
                    )
            else:
                current_status = row[0]
                if new_status not in self.TRANSITIONS.get(current_status, set()):
                    raise ValueError(
                        f"Invalid transition from {current_status} to {new_status}"
                    )

            self.conn.execute(
                "INSERT INTO tasks (task_id, status) VALUES (?, ?) "
                "ON CONFLICT(task_id) DO UPDATE SET status = excluded.status",
                (task_id, new_status),
            )
            self.conn.execute("COMMIT")
        except Exception:
            # Only roll back if a transaction is actually open; if the BEGIN
            # itself failed there is nothing to roll back.
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise

    def get_status(self, task_id: str) -> str:
        cursor = self.conn.execute(
            "SELECT status FROM tasks WHERE task_id = ?", (task_id,)
        )
        row = cursor.fetchone()
        if row is None:
            raise ValueError(f"Task {task_id} does not exist")
        return row[0]

    def list_tasks(self) -> list[dict]:
        """Return every task on the board as ``[{"task_id", "status"}, ...]``.

        Rows are ordered by ``task_id``. This is the only place in the API
        layer that knows the task-board schema; the FastAPI module never
        opens its own sqlite connections.
        """
        cursor = self.conn.execute(
            "SELECT task_id, status FROM tasks ORDER BY task_id"
        )
        return [{"task_id": row[0], "status": row[1]} for row in cursor]

    def _task_exists(self, task_id: str) -> bool:
        cursor = self.conn.execute(
            "SELECT 1 FROM tasks WHERE task_id = ?", (task_id,)
        )
        return cursor.fetchone() is not None