import sqlite3
from pathlib import Path

class StateMachine:
    VALID_STATES = {"backlog", "assigned", "in_progress", "in_review", "testing", "blocked", "needs_human", "done"}

    # Define valid transitions between states
    TRANSITIONS = {
        "backlog": {"assigned"},
        "assigned": {"in_progress"},
        "in_progress": {"in_review"},
        "in_review": {"testing"},
        "testing": {"done", "blocked"},
        "blocked": {"needs_human"},
        "needs_human": {"done"},
        "done": set()
    }

    def __init__(self, db_path: str = "backend/state.db"):
        self.db_path = Path(db_path)
        self.conn = self._connect_db()
        self._create_table()

    def _connect_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _create_table(self):
        with self.conn:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL
                )
            """)

    def update_status(self, task_id: str, new_status: str):
        if new_status not in self.VALID_STATES:
            raise ValueError(f"Invalid status: {new_status}")

        # Get current status if task exists
        current_status = self.get_status(task_id) if self._task_exists(task_id) else None

        # Validate transition if task exists
        if current_status is not None:
            if new_status not in self.TRANSITIONS.get(current_status, set()):
                raise ValueError(
                    f"Invalid transition from {current_status} to {new_status}"
                )

        # Update or insert task status
        with self.conn:
            self.conn.execute(
                "INSERT INTO tasks (task_id, status) VALUES (?, ?) "
                "ON CONFLICT(task_id) DO UPDATE SET status = excluded.status",
                (task_id, new_status)
            )

    def get_status(self, task_id: str) -> str:
        if not self._task_exists(task_id):
            raise ValueError(f"Task {task_id} does not exist")

        cursor = self.conn.execute(
            "SELECT status FROM tasks WHERE task_id = ?", (task_id,)
        )
        row = cursor.fetchone()
        if row is None:
            raise ValueError(f"Task {task_id} does not exist")
        return row[0]

    def _task_exists(self, task_id: str) -> bool:
        cursor = self.conn.execute(
            "SELECT 1 FROM tasks WHERE task_id = ?", (task_id,)
        )
        return cursor.fetchone() is not None