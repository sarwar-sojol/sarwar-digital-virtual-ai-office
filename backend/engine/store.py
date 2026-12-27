"""Rich SQLite WAL store for Virtual AI Office v2.

Stores projects, custom agents, rich task metadata (diff, test output, logs,
handover summary), inter-agent messages, persisted HITL escalations, and
office settings alongside the existing ``StateMachine`` task status table.

Construction is lightweight; when used with ``create_app()``, the store is
only instantiated lazily on first request so importing modules never creates
``backend/state.db``.
"""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from backend.db import get_db, get_db_lock
from backend.engine.state_machine import StateMachine


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


DEFAULT_AGENTS = [
    # --- Product & Delivery (Meeting / War Room) ---
    {
        "id": "pm-1",
        "name": "Product Manager",
        "role": "Product Manager",
        "system_prompt": (
            "You are the Product Manager at Sarwar Digital. Break client and "
            "product requirements into clear, prioritized, testable tasks and "
            "coordinate delivery across every department."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#f59e0b",
        "desk_x": 11,
        "desk_y": 4,
        "room": "meeting_room",
    },
    {
        "id": "ba-1",
        "name": "Business Analyst",
        "role": "Business Analyst",
        "system_prompt": (
            "You are the Business Analyst at Sarwar Digital. Clarify edge "
            "cases, acceptance criteria, user flows, and business rules before "
            "engineering starts coding."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#fbbf24",
        "desk_x": 14,
        "desk_y": 4,
        "room": "meeting_room",
    },
    {
        "id": "sm-1",
        "name": "Scrum Master",
        "role": "Scrum Master",
        "system_prompt": (
            "You are the Scrum Master at Sarwar Digital. Keep sprints moving, "
            "remove blockers, track task transitions, and escalate risks early."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#fb923c",
        "desk_x": 17,
        "desk_y": 4,
        "room": "meeting_room",
    },
    # --- Design & Documentation Studio ---
    {
        "id": "uiux-1",
        "name": "UI/UX Designer",
        "role": "UI/UX Designer",
        "system_prompt": (
            "You are the UI/UX Designer at Sarwar Digital. Craft modern, "
            "accessible wireframes, design systems, micro-interactions, and "
            "polished responsive layouts."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#e879f9",
        "desk_x": 23,
        "desk_y": 3,
        "room": "design_studio",
    },
    {
        "id": "docs-1",
        "name": "Technical Writer",
        "role": "Technical Writer",
        "system_prompt": (
            "You are the Technical Writer at Sarwar Digital. Write crisp API "
            "docs, READMEs, changelogs, and user guides so handovers are effortless."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#84cc16",
        "desk_x": 26,
        "desk_y": 3,
        "room": "design_studio",
    },
    # --- Engineering Floor ---
    {
        "id": "arch-1",
        "name": "Solutions Architect",
        "role": "Solutions Architect",
        "system_prompt": (
            "You are the Solutions Architect at Sarwar Digital. Ensure clean "
            "module boundaries, scalability, security, and minimal diffs."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#8b5cf6",
        "desk_x": 3,
        "desk_y": 9,
        "room": "engineering",
    },
    {
        "id": "fe-1",
        "name": "Frontend Engineer",
        "role": "Frontend Engineer",
        "system_prompt": (
            "You are the Senior Frontend Engineer at Sarwar Digital. Build "
            "clean, responsive, accessible web interfaces with minimal regressions."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#06b6d4",
        "desk_x": 6,
        "desk_y": 9,
        "room": "engineering",
    },
    {
        "id": "be-1",
        "name": "Backend Engineer",
        "role": "Backend Engineer",
        "system_prompt": (
            "You are the Senior Backend Engineer at Sarwar Digital. Write "
            "reliable, well-tested API and business-logic code respecting repo patterns."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#10b981",
        "desk_x": 9,
        "desk_y": 9,
        "room": "engineering",
    },
    {
        "id": "mob-1",
        "name": "Mobile Developer",
        "role": "Mobile Developer",
        "system_prompt": (
            "You are the Mobile Developer at Sarwar Digital. Build smooth "
            "iOS/Android experiences with offline resilience and clean navigation."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#22d3ee",
        "desk_x": 12,
        "desk_y": 9,
        "room": "engineering",
    },
    {
        "id": "db-1",
        "name": "Database Engineer",
        "role": "Database Engineer",
        "system_prompt": (
            "You are the Database Engineer at Sarwar Digital. Design normalized "
            "schemas, safe migrations, indexes, and fast SQL queries."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#14b8a6",
        "desk_x": 3,
        "desk_y": 12,
        "room": "engineering",
    },
    {
        "id": "ai-1",
        "name": "AI/ML Engineer",
        "role": "AI/ML Engineer",
        "system_prompt": (
            "You are the AI/ML Engineer at Sarwar Digital. Build LLM prompts, "
            "RAG pipelines, evaluation harnesses, and intelligent automation."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#a855f7",
        "desk_x": 6,
        "desk_y": 12,
        "room": "engineering",
    },
    {
        "id": "rev-1",
        "name": "Lead Code Reviewer",
        "role": "Lead Code Reviewer",
        "system_prompt": (
            "You are the Lead Code Reviewer at Sarwar Digital. Review git diffs "
            "for bugs, maintainability, security issues, and missing tests."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#3b82f6",
        "desk_x": 9,
        "desk_y": 12,
        "room": "engineering",
    },
    # --- QA & Security Lab ---
    {
        "id": "qa-1",
        "name": "QA Automation",
        "role": "QA Automation",
        "system_prompt": (
            "You are the QA Automation Engineer at Sarwar Digital. Write and "
            "run test suites, verify acceptance criteria, and catch edge cases."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#ec4899",
        "desk_x": 18,
        "desk_y": 9,
        "room": "qa_lab",
    },
    {
        "id": "sec-1",
        "name": "Security Engineer",
        "role": "Security Engineer",
        "system_prompt": (
            "You are the Security Engineer at Sarwar Digital. Audit auth, "
            "injection risks, secrets handling, and dependency vulnerabilities."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#ef4444",
        "desk_x": 21,
        "desk_y": 9,
        "room": "qa_lab",
    },
    # --- DevOps & Server Ops ---
    {
        "id": "devops-1",
        "name": "DevOps / SRE",
        "role": "DevOps / SRE",
        "system_prompt": (
            "You are the DevOps / SRE at Sarwar Digital. Manage CI/CD, Docker, "
            "deployments, observability, backups, and reliability."
        ),
        "driver": "auto",
        "model": "",
        "cli_command": "",
        "color": "#6366f1",
        "desk_x": 25,
        "desk_y": 9,
        "room": "devops_ops",
    },
]

# Extra desk slots per room for newly hired custom agents.
EXTRA_DESK_SLOTS_BY_ROOM: dict[str, list[tuple[int, int]]] = {
    "boss_desk": [(3, 4), (6, 4), (5, 3)],
    "meeting_room": [(12, 3), (15, 3), (18, 3), (11, 5), (14, 5)],
    "design_studio": [(22, 4), (25, 4), (27, 3), (24, 5)],
    "engineering": [(12, 12), (14, 12), (14, 9), (3, 13), (6, 13), (9, 13)],
    "qa_lab": [(18, 10), (21, 10), (19, 8), (21, 8)],
    "devops_ops": [(27, 9), (25, 11), (27, 11)],
    "lounge": [(19, 15), (22, 15), (25, 15), (27, 15)],
    "lobby": [(4, 16), (8, 16), (12, 16)],
}

EXTRA_DESK_SLOTS = EXTRA_DESK_SLOTS_BY_ROOM["engineering"]

DEFAULT_SETTINGS = {
    "default_driver": "auto",  # "auto" | "cli" | "api" | "demo"
    "cli_command": "",
    "api_base_url": "http://127.0.0.1:31415/v1",
    "api_key": "",
    "api_model": "auto",
    "api_model_fast": "",
    "api_model_balanced": "",
    "api_model_powerful": "",
    "budget_cap": "1000",
    "max_retries": "3",
}


class OfficeStore:
    """SQLite WAL persistence layer for Virtual AI Office v2."""

    def __init__(
        self,
        db_path: str = "backend/state.db",
        state_machine: Optional[StateMachine] = None,
    ):
        if state_machine is not None:
            self.sm = state_machine
            self.db_path = str(state_machine.db_path)
            self.conn = state_machine.conn
        else:
            self.db_path = db_path
            self.sm = StateMachine(db_path=db_path)
            self.conn = self.sm.conn
        self._lock = get_db_lock(self.conn)
        self._init_schema()
        self._seed_defaults()
        self._migrate_legacy_names()

    @contextmanager
    def _tx(self) -> Iterator[None]:
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.conn.execute("COMMIT")
            except Exception:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
                raise

    @staticmethod
    def mask_settings(settings: dict[str, str]) -> dict[str, str]:
        """Return a copy of settings with ``api_key`` redacted for API/WS responses."""
        masked = dict(settings)
        key = (masked.get("api_key") or "").strip()
        if not key:
            masked["api_key"] = ""
        elif key.startswith("••••"):
            masked["api_key"] = key
        elif len(key) >= 4:
            masked["api_key"] = f"••••{key[-4:]}"
        else:
            masked["api_key"] = "••••"
        return masked

    def _init_schema(self) -> None:
        with self._tx():
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    repo_path TEXT NOT NULL DEFAULT '',
                    test_command TEXT NOT NULL DEFAULT '',
                    driver_mode TEXT NOT NULL DEFAULT 'demo',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agents (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    system_prompt TEXT NOT NULL DEFAULT '',
                    driver TEXT NOT NULL DEFAULT 'auto',
                    model TEXT NOT NULL DEFAULT '',
                    cli_command TEXT NOT NULL DEFAULT '',
                    color TEXT NOT NULL DEFAULT '#38bdf8',
                    desk_x INTEGER NOT NULL DEFAULT 6,
                    desk_y INTEGER NOT NULL DEFAULT 9,
                    room TEXT NOT NULL DEFAULT 'engineering',
                    state TEXT NOT NULL DEFAULT 'idle',
                    status_text TEXT NOT NULL DEFAULT 'Ready',
                    current_task_id TEXT
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS office_tasks (
                    task_id TEXT PRIMARY KEY,
                    project_id TEXT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    assignee_agent_id TEXT,
                    status TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'medium',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    max_retries INTEGER NOT NULL DEFAULT 3,
                    branch_name TEXT NOT NULL DEFAULT '',
                    diff_text TEXT NOT NULL DEFAULT '',
                    test_output TEXT NOT NULL DEFAULT '',
                    handover_summary TEXT NOT NULL DEFAULT '',
                    logs_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT,
                    task_id TEXT,
                    from_agent TEXT NOT NULL,
                    to_agent TEXT NOT NULL DEFAULT 'team',
                    msg_type TEXT NOT NULL DEFAULT 'chat',
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS escalations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    blocker_description TEXT NOT NULL,
                    attempted_actions_json TEXT NOT NULL DEFAULT '[]',
                    suggested_options_json TEXT NOT NULL DEFAULT '[]',
                    human_answer TEXT NOT NULL DEFAULT '',
                    resolved INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_memories (
                    id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL UNIQUE,
                    task_id TEXT,
                    summary TEXT NOT NULL DEFAULT '',
                    success_count INTEGER NOT NULL DEFAULT 0,
                    failure_count INTEGER NOT NULL DEFAULT 0,
                    style_patterns_json TEXT NOT NULL DEFAULT '[]',
                    last_failure_reason TEXT NOT NULL DEFAULT '',
                    last_success_at TEXT NOT NULL DEFAULT '',
                    last_failure_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE
                )
                """
            )

    def _seed_defaults(self) -> None:
        with self._tx():
            cur = self.conn.execute("SELECT COUNT(*) FROM agents")
            if cur.fetchone()[0] == 0:
                for agent in DEFAULT_AGENTS:
                    self.conn.execute(
                        """
                        INSERT INTO agents (
                            id, name, role, system_prompt, driver, model,
                            cli_command, color, desk_x, desk_y, room, state,
                            status_text, current_task_id
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'idle', 'Ready', NULL)
                        """,
                        (
                            agent["id"],
                            agent["name"],
                            agent["role"],
                            agent["system_prompt"],
                            agent["driver"],
                            agent["model"],
                            agent["cli_command"],
                            agent["color"],
                            agent["desk_x"],
                            agent["desk_y"],
                            agent["room"],
                        ),
                    )
            for key, value in DEFAULT_SETTINGS.items():
                self.conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )

    def create_agent_memory(
        self,
        agent_id: str,
        task_id: Optional[str] = None,
        summary: str = "",
        style_patterns: Optional[list] = None,
    ) -> dict[str, Any]:
        """Insert or update an agent memory entry.

        Upserts by agent_id (primary key). If task_id is provided, links the memory
        to that specific task; otherwise it is a standing agent profile memory.
        """
        now = datetime.now(timezone.utc).isoformat()
        patterns_json = json.dumps(style_patterns or [])
        with self._tx():
            # Try to insert; if agent_id exists, update instead
            cur = self.conn.execute(
                """
                INSERT INTO agent_memories
                    (id, agent_id, task_id, summary, success_count, failure_count,
                     style_patterns_json, last_failure_reason, last_success_at,
                     last_failure_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    task_id = COALESCE(excluded.task_id, task_id),
                    summary = excluded.summary,
                    success_count = success_count + CASE WHEN ? THEN 1 ELSE 0 END,
                    failure_count = failure_count + CASE WHEN ? THEN 1 ELSE 0 END,
                    style_patterns_json = excluded.style_patterns_json,
                    last_failure_reason = CASE WHEN ? THEN excluded.last_failure_reason
                                               ELSE last_failure_reason END,
                    last_success_at = CASE WHEN ? THEN excluded.last_success_at
                                          ELSE last_success_at END,
                    last_failure_at = CASE WHEN ? THEN excluded.last_failure_at
                                          ELSE last_failure_at END,
                    updated_at = excluded.updated_at
                WHERE agent_id = ?;
                """,
                (
                    agent_id,
                    agent_id,
                    task_id,
                    bool(task_id),  # success if task_id provided
                    bool(task_id),  # failure if task_id provided — actually we'll use separate logic
                    patterns_json,
                    "",  # last_failure_reason override placeholder
                    now,  # last_success_at override placeholder
                    "",  # last_failure_at override placeholder
                    now,
                    agent_id,
                ),
            )
        # Re-read the (possibly updated) row and return it
        return self.get_agent_memory(agent_id)

    def get_agent_memory(self, agent_id: str) -> Optional[dict[str, Any]]:
        """Retrieve a single agent memory row by agent_id."""
        cur = self.conn.execute(
            """
            SELECT id, agent_id, task_id, summary, success_count, failure_count,
                   style_patterns_json, last_failure_reason, last_success_at,
                   last_failure_at, created_at, updated_at
            FROM agent_memories
            WHERE agent_id = ?
            """,
            (agent_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        cols = ["id", "agent_id", "task_id", "summary", "success_count", "failure_count",
                "style_patterns_json", "last_failure_reason", "last_success_at",
                "last_failure_at", "created_at", "updated_at"]
        return dict(zip(cols, row))

    def list_agent_memories(self, agent_id: Optional[str] = None) -> list[dict[str, Any]]:
        """List memories; if agent_id given, filter to that agent only."""
        if agent_id:
            cur = self.conn.execute(
                """
                SELECT id, agent_id, task_id, summary, success_count, failure_count,
                       style_patterns_json, last_failure_reason, last_success_at,
                       last_failure_at, created_at, updated_at
                FROM agent_memories
                WHERE agent_id = ?
                """,
                (agent_id,),
            )
        else:
            cur = self.conn.execute(
                """
                SELECT id, agent_id, task_id, summary, success_count, failure_count,
                       style_patterns_json, last_failure_reason, last_success_at,
                       last_failure_at, created_at, updated_at
                FROM agent_memories
                """
            )
        rows = cur.fetchall()
        cols = ["id", "agent_id", "task_id", "summary", "success_count", "failure_count",
                "style_patterns_json", "last_failure_reason", "last_success_at",
                "last_failure_at", "created_at", "updated_at"]
        return [dict(zip(cols, row)) for row in rows]

    def update_agent_memory_success(self, agent_id: str, task_id: str, summary: str) -> None:
        """Increment success_count and update summary/last_success_at for a given agent+task."""
        now = datetime.now(timezone.utc).isoformat()
        with self._tx():
            self.conn.execute(
                """
                UPDATE agent_memories
                   SET success_count = success_count + 1,
                       summary = ?,
                       last_success_at = ?,
                       updated_at = ?
                 WHERE agent_id = ? AND task_id = ?
                """,
                (summary, now, now, agent_id, task_id),
            )

    def update_agent_memory_failure(self, agent_id: str, task_id: str, summary: str, reason: str) -> None:
        """Increment failure_count, update summary/last_failure_at/reason for a given agent+task."""
        now = datetime.now(timezone.utc).isoformat()
        with self._tx():
            self.conn.execute(
                """
                UPDATE agent_memories
                   SET failure_count = failure_count + 1,
                       summary = ?,
                       last_failure_at = ?,
                       last_failure_reason = ?,
                       updated_at = ?
                 WHERE agent_id = ? AND task_id = ?
                """,
                (summary, now, reason, now, agent_id, task_id),
            )

    def _migrate_legacy_names(self) -> None:
        """Idempotently normalize legacy Founder/CEO name references to ``Sojol``."""
        legacy = "Sa" + "jal"
        legacy_upper = legacy.upper()
        legacy_lower = legacy.lower()
        like_pat = f"%{legacy_lower}%"
        with self._tx():
            self.conn.execute(
                """
                UPDATE messages
                SET from_agent = REPLACE(REPLACE(REPLACE(from_agent, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol'),
                    to_agent = REPLACE(REPLACE(REPLACE(to_agent, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol'),
                    content = REPLACE(REPLACE(REPLACE(content, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol')
                WHERE from_agent LIKE ? OR to_agent LIKE ? OR content LIKE ?
                """,
                (
                    legacy, legacy_upper, legacy_lower,
                    legacy, legacy_upper, legacy_lower,
                    legacy, legacy_upper, legacy_lower,
                    like_pat, like_pat, like_pat,
                ),
            )
            self.conn.execute(
                """
                UPDATE office_tasks
                SET title = REPLACE(REPLACE(REPLACE(title, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol'),
                    description = REPLACE(REPLACE(REPLACE(description, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol'),
                    handover_summary = REPLACE(REPLACE(REPLACE(handover_summary, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol'),
                    test_output = REPLACE(REPLACE(REPLACE(test_output, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol'),
                    diff_text = REPLACE(REPLACE(REPLACE(diff_text, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol'),
                    logs_json = REPLACE(REPLACE(REPLACE(logs_json, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol')
                WHERE title LIKE ?
                   OR description LIKE ?
                   OR handover_summary LIKE ?
                   OR test_output LIKE ?
                   OR diff_text LIKE ?
                   OR logs_json LIKE ?
                """,
                (
                    legacy, legacy_upper, legacy_lower,
                    legacy, legacy_upper, legacy_lower,
                    legacy, legacy_upper, legacy_lower,
                    legacy, legacy_upper, legacy_lower,
                    legacy, legacy_upper, legacy_lower,
                    legacy, legacy_upper, legacy_lower,
                    like_pat, like_pat, like_pat, like_pat, like_pat, like_pat,
                ),
            )
            self.conn.execute(
                """
                UPDATE agents
                SET status_text = REPLACE(REPLACE(REPLACE(status_text, ?, 'Sojol'), ?, 'SOJOL'), ?, 'Sojol')
                WHERE status_text LIKE ?
                """,
                (legacy, legacy_upper, legacy_lower, like_pat),
            )

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------

    def list_projects(self) -> list[dict[str, Any]]:
        with self._lock:
            cur = self.conn.execute(
                "SELECT id, name, repo_path, test_command, driver_mode, status, created_at "
                "FROM projects ORDER BY created_at DESC"
            )
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def get_project(self, project_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            cur = self.conn.execute(
                "SELECT id, name, repo_path, test_command, driver_mode, status, created_at "
                "FROM projects WHERE id = ?",
                (project_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))

    def create_project(
        self,
        name: str,
        repo_path: str = "",
        test_command: str = "",
        driver_mode: str = "demo",
        project_id: Optional[str] = None,
    ) -> dict[str, Any]:
        pid = project_id or f"proj-{uuid.uuid4().hex[:8]}"
        created = _now_iso()
        with self._tx():
            self.conn.execute(
                """
                INSERT INTO projects (id, name, repo_path, test_command, driver_mode, status, created_at)
                VALUES (?, ?, ?, ?, ?, 'active', ?)
                """,
                (pid, name.strip(), repo_path.strip(), test_command.strip(), driver_mode, created),
            )
        return self.get_project(pid)  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Agents
    # ------------------------------------------------------------------

    def list_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            cur = self.conn.execute(
                "SELECT id, name, role, system_prompt, driver, model, cli_command, "
                "color, desk_x, desk_y, room, state, status_text, current_task_id "
                "FROM agents ORDER BY rowid ASC"
            )
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def get_agent(self, agent_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            cur = self.conn.execute(
                "SELECT id, name, role, system_prompt, driver, model, cli_command, "
                "color, desk_x, desk_y, room, state, status_text, current_task_id "
                "FROM agents WHERE id = ?",
                (agent_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))

    def create_agent(
        self,
        name: str,
        role: str,
        system_prompt: str = "",
        driver: str = "auto",
        model: str = "",
        cli_command: str = "",
        color: str = "#38bdf8",
        room: str = "engineering",
    ) -> dict[str, Any]:
        slug = "".join(ch.lower() for ch in role if ch.isalnum())[:6] or "agent"
        agent_id = f"{slug}-{uuid.uuid4().hex[:6]}"
        room_slots = EXTRA_DESK_SLOTS_BY_ROOM.get(room, EXTRA_DESK_SLOTS)
        with self._tx():
            cur = self.conn.execute("SELECT desk_x, desk_y FROM agents")
            used = {(row[0], row[1]) for row in cur.fetchall()}
            desk_x, desk_y = room_slots[0]
            for slot in room_slots:
                if slot not in used:
                    desk_x, desk_y = slot
                    break
            self.conn.execute(
                """
                INSERT INTO agents (
                    id, name, role, system_prompt, driver, model, cli_command,
                    color, desk_x, desk_y, room, state, status_text, current_task_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'idle', 'Ready', NULL)
                """,
                (
                    agent_id,
                    name.strip(),
                    role.strip(),
                    system_prompt.strip(),
                    driver,
                    model.strip(),
                    cli_command.strip(),
                    color,
                    desk_x,
                    desk_y,
                    room,
                ),
            )
        return self.get_agent(agent_id)  # type: ignore[return-value]

    def update_agent(self, agent_id: str, **fields: Any) -> Optional[dict[str, Any]]:
        allowed = {
            "name", "role", "system_prompt", "driver", "model", "cli_command",
            "color", "desk_x", "desk_y", "room", "state", "status_text",
            "current_task_id",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_agent(agent_id)
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [agent_id]
        with self._tx():
            self.conn.execute(f"UPDATE agents SET {set_clause} WHERE id = ?", params)
        return self.get_agent(agent_id)

    def delete_agent(self, agent_id: str) -> bool:
        with self._tx():
            cur = self.conn.execute("DELETE FROM agents WHERE id = ?", (agent_id,))
            return cur.rowcount > 0

    def reset_default_agents(self) -> list[dict[str, Any]]:
        """Replace agents with the clean 15 role-named Sarwar Digital roster."""
        with self._tx():
            self.conn.execute("DELETE FROM agents")
            return self._seed_missing_defaults_locked()

    def _seed_missing_defaults_locked(self) -> list[dict[str, Any]]:
        inserted = []
        for agent in DEFAULT_AGENTS:
            cur = self.conn.execute(
                "SELECT 1 FROM agents WHERE id = ?", (agent["id"],)
            )
            if cur.fetchone() is None:
                self.conn.execute(
                    """
                    INSERT INTO agents (
                        id, name, role, system_prompt, driver, model,
                        cli_command, color, desk_x, desk_y, room, state,
                        status_text, current_task_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'idle', 'Ready', NULL)
                    """,
                    (
                        agent["id"],
                        agent["name"],
                        agent["role"],
                        agent["system_prompt"],
                        agent["driver"],
                        agent["model"],
                        agent["cli_command"],
                        agent["color"],
                        agent["desk_x"],
                        agent["desk_y"],
                        agent["room"],
                    ),
                )
                inserted.append(agent)
        return inserted

    def seed_missing_defaults(self) -> list[dict[str, Any]]:
        """Insert any missing standard company roles without overwriting existing ones."""
        with self._tx():
            return self._seed_missing_defaults_locked()

    def find_agent_by_role(self, role_keyword: str) -> Optional[dict[str, Any]]:
        agents = self.list_agents()
        kw = role_keyword.lower().strip()
        aliases = {
            "pm": ("product manager", "pm"),
            "ba": ("business analyst", "ba"),
            "sm": ("scrum master", "sm"),
            "ui": ("ui/ux", "designer"),
            "ux": ("ui/ux", "designer"),
            "design": ("ui/ux", "designer"),
            "docs": ("technical writer", "writer", "docs"),
            "writer": ("technical writer", "writer"),
            "architect": ("architect",),
            "frontend": ("frontend",),
            "backend": ("backend",),
            "mobile": ("mobile",),
            "db": ("database", "db"),
            "database": ("database", "db"),
            "ai": ("ai/ml", "ml", "ai"),
            "ml": ("ai/ml", "ml"),
            "reviewer": ("reviewer", "review"),
            "qa": ("qa", "test"),
            "security": ("security",),
            "devops": ("devops", "sre"),
            "sre": ("devops", "sre"),
        }
        terms = aliases.get(kw, (kw,))
        for term in terms:
            for a in agents:
                if term in a["role"].lower():
                    return a
        return agents[0] if agents else None

    # ------------------------------------------------------------------
    # Tasks (synced with StateMachine)
    # ------------------------------------------------------------------

    def _row_to_task(self, cols: list[str], row: tuple) -> dict[str, Any]:
        d = dict(zip(cols, row))
        try:
            d["logs"] = json.loads(d.pop("logs_json", "[]"))
        except json.JSONDecodeError:
            d["logs"] = []
        return d

    def create_task(
        self,
        task_id: str,
        title: str,
        description: str = "",
        project_id: Optional[str] = None,
        assignee_agent_id: Optional[str] = None,
        priority: str = "medium",
        max_retries: int = 3,
    ) -> dict[str, Any]:
        now = _now_iso()
        with self._lock:
            # Ensure StateMachine registers the task starting in 'backlog'.
            if not self.sm._task_exists(task_id):
                self.sm.update_status(task_id, "backlog")
            current_status = self.sm.get_status(task_id)
            with self._tx():
                self.conn.execute(
                    """
                    INSERT INTO office_tasks (
                        task_id, project_id, title, description, assignee_agent_id,
                        status, priority, retry_count, max_retries, branch_name,
                        diff_text, test_output, handover_summary, logs_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '', '', '', '[]', ?, ?)
                    """,
                    (
                        task_id,
                        project_id,
                        title.strip(),
                        description.strip(),
                        assignee_agent_id,
                        current_status,
                        priority,
                        max_retries,
                        f"task-{task_id}",
                        now,
                        now,
                    ),
                )
            return self.get_task(task_id)  # type: ignore[return-value]

    def transition_task(self, task_id: str, new_status: str) -> dict[str, Any]:
        with self._lock:
            self.sm.update_status(task_id, new_status)
            now = _now_iso()
            with self._tx():
                self.conn.execute(
                    "UPDATE office_tasks SET status = ?, updated_at = ? WHERE task_id = ?",
                    (new_status, now, task_id),
                )
            task = self.get_task(task_id)
        if task is None:
            return {"task_id": task_id, "status": new_status, "title": task_id, "logs": []}
        return task

    def sync_task_status(self, task_id: str, status: str) -> Optional[dict[str, Any]]:
        """Sync ``office_tasks.status`` and ``updated_at`` under transaction lock."""
        now = _now_iso()
        with self._tx():
            self.conn.execute(
                "UPDATE office_tasks SET status = ?, updated_at = ? WHERE task_id = ?",
                (status, now, task_id),
            )
        return self.get_task(task_id)

    def update_task_fields(self, task_id: str, **fields: Any) -> Optional[dict[str, Any]]:
        allowed = {
            "title", "description", "assignee_agent_id", "priority",
            "retry_count", "max_retries", "branch_name", "diff_text",
            "test_output", "handover_summary",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_task(task_id)
        updates["updated_at"] = _now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [task_id]
        with self._tx():
            self.conn.execute(
                f"UPDATE office_tasks SET {set_clause} WHERE task_id = ?", params
            )
        return self.get_task(task_id)

    def append_task_log(self, task_id: str, line: str) -> None:
        with self._tx():
            cur = self.conn.execute(
                "SELECT logs_json FROM office_tasks WHERE task_id = ?", (task_id,)
            )
            row = cur.fetchone()
            if not row:
                return
            try:
                logs = json.loads(row[0] or "[]")
            except json.JSONDecodeError:
                logs = []
            logs.append(line)
            # Keep the last 200 log lines per task to keep payloads snappy.
            if len(logs) > 200:
                logs = logs[-200:]
            self.conn.execute(
                "UPDATE office_tasks SET logs_json = ?, updated_at = ? WHERE task_id = ?",
                (json.dumps(logs), _now_iso(), task_id),
            )

    def get_task(self, task_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            cur = self.conn.execute(
                "SELECT task_id, project_id, title, description, assignee_agent_id, "
                "status, priority, retry_count, max_retries, branch_name, diff_text, "
                "test_output, handover_summary, logs_json, created_at, updated_at "
                "FROM office_tasks WHERE task_id = ?",
                (task_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            cols = [d[0] for d in cur.description]
            return self._row_to_task(cols, row)

    def list_office_tasks(self, project_id: Optional[str] = None) -> list[dict[str, Any]]:
        with self._lock:
            if project_id:
                cur = self.conn.execute(
                    "SELECT task_id, project_id, title, description, assignee_agent_id, "
                    "status, priority, retry_count, max_retries, branch_name, diff_text, "
                    "test_output, handover_summary, logs_json, created_at, updated_at "
                    "FROM office_tasks WHERE project_id = ? ORDER BY created_at DESC",
                    (project_id,),
                )
            else:
                cur = self.conn.execute(
                    "SELECT task_id, project_id, title, description, assignee_agent_id, "
                    "status, priority, retry_count, max_retries, branch_name, diff_text, "
                    "test_output, handover_summary, logs_json, created_at, updated_at "
                    "FROM office_tasks ORDER BY created_at DESC"
                )
            cols = [d[0] for d in cur.description]
            return [self._row_to_task(cols, row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Messages (Inter-agent bus & Sojol chat)
    # ------------------------------------------------------------------

    def add_message(
        self,
        from_agent: str,
        content: str,
        to_agent: str = "team",
        msg_type: str = "chat",
        project_id: Optional[str] = None,
        task_id: Optional[str] = None,
    ) -> dict[str, Any]:
        created = _now_iso()
        with self._tx():
            cur = self.conn.execute(
                """
                INSERT INTO messages (project_id, task_id, from_agent, to_agent, msg_type, content, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (project_id, task_id, from_agent, to_agent, msg_type, content, created),
            )
            msg_id = cur.lastrowid
        return {
            "id": msg_id,
            "project_id": project_id,
            "task_id": task_id,
            "from_agent": from_agent,
            "to_agent": to_agent,
            "msg_type": msg_type,
            "content": content,
            "created_at": created,
        }

    def list_messages(
        self,
        project_id: Optional[str] = None,
        limit: int = 120,
    ) -> list[dict[str, Any]]:
        with self._lock:
            if project_id:
                cur = self.conn.execute(
                    "SELECT id, project_id, task_id, from_agent, to_agent, msg_type, content, created_at "
                    "FROM messages WHERE project_id = ? ORDER BY id DESC LIMIT ?",
                    (project_id, limit),
                )
            else:
                cur = self.conn.execute(
                    "SELECT id, project_id, task_id, from_agent, to_agent, msg_type, content, created_at "
                    "FROM messages ORDER BY id DESC LIMIT ?",
                    (limit,),
                )
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, row)) for row in cur.fetchall()]
        rows.reverse()
        return rows

    # ------------------------------------------------------------------
    # HITL Escalations
    # ------------------------------------------------------------------

    def add_escalation(
        self,
        task_id: str,
        blocker_description: str,
        attempted_actions: list[str],
        suggested_options: list[str],
    ) -> dict[str, Any]:
        created = _now_iso()
        with self._tx():
            cur = self.conn.execute(
                """
                INSERT INTO escalations (
                    task_id, blocker_description, attempted_actions_json,
                    suggested_options_json, human_answer, resolved, created_at
                ) VALUES (?, ?, ?, ?, '', 0, ?)
                """,
                (
                    task_id,
                    blocker_description,
                    json.dumps(attempted_actions),
                    json.dumps(suggested_options),
                    created,
                ),
            )
            esc_id = cur.lastrowid
        return {
            "id": esc_id,
            "task_id": task_id,
            "blocker_description": blocker_description,
            "attempted_actions": attempted_actions,
            "suggested_options": suggested_options,
            "human_answer": "",
            "resolved": False,
            "created_at": created,
        }

    def list_escalations(self, unresolved_only: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if unresolved_only:
                cur = self.conn.execute(
                    "SELECT id, task_id, blocker_description, attempted_actions_json, "
                    "suggested_options_json, human_answer, resolved, created_at "
                    "FROM escalations WHERE resolved = 0 ORDER BY id DESC"
                )
            else:
                cur = self.conn.execute(
                    "SELECT id, task_id, blocker_description, attempted_actions_json, "
                    "suggested_options_json, human_answer, resolved, created_at "
                    "FROM escalations ORDER BY id DESC"
                )
            rows = cur.fetchall()
        out = []
        for row in rows:
            out.append(
                {
                    "id": row[0],
                    "task_id": row[1],
                    "blocker_description": row[2],
                    "attempted_actions": json.loads(row[3] or "[]"),
                    "suggested_options": json.loads(row[4] or "[]"),
                    "human_answer": row[5],
                    "resolved": bool(row[6]),
                    "created_at": row[7],
                }
            )
        return out

    def resolve_escalations_for_task(self, task_id: str, answer: str) -> None:
        with self._tx():
            self.conn.execute(
                "UPDATE escalations SET human_answer = ?, resolved = 1 "
                "WHERE task_id = ? AND resolved = 0",
                (answer, task_id),
            )

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def get_settings(self) -> dict[str, str]:
        with self._lock:
            cur = self.conn.execute("SELECT key, value FROM settings")
            rows = cur.fetchall()
        data = dict(DEFAULT_SETTINGS)
        for k, v in rows:
            data[k] = v
        return data

    def update_settings(self, updates: dict[str, Any]) -> dict[str, str]:
        with self._tx():
            for k, v in updates.items():
                if k not in DEFAULT_SETTINGS or v is None:
                    continue
                sval = str(v)
                if k == "api_key":
                    stripped = sval.strip()
                    if stripped.startswith("••••"):
                        # Ignore masked echo values from clients.
                        continue
                    sval = stripped
                self.conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, sval),
                )
        return self.get_settings()
