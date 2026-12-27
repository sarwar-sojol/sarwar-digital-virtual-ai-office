"""API layer tests.

Builds the FastAPI app with an injected, tmp-path StateMachine so no test
ever constructs the default ``backend/state.db`` (a previous task polluted
the repo that way).
"""

import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.engine.router import LLMRouter
from backend.engine.state_machine import StateMachine


@pytest.fixture
def sm(tmp_path):
    return StateMachine(db_path=str(tmp_path / "test_state.db"))


@pytest.fixture
def client(sm):
    return TestClient(create_app(sm=sm))


def to_needs_human(sm, task_id="t1"):
    """Drive a task through the full chain to `needs_human`."""
    for status in (
        "backlog", "assigned", "in_progress", "in_review",
        "testing", "blocked", "needs_human",
    ):
        sm.update_status(task_id, status)


# ---------------------------------------------------------------------------
# App construction side effects
# ---------------------------------------------------------------------------

def test_import_and_default_app_create_no_state_db(monkeypatch, tmp_path):
    """Importing the module (which builds the module-level `app`) and
    calling create_app() must not create backend/state.db — defaults are
    constructed lazily on first request, mirroring the HITLEngine pattern."""
    import backend.api.main as main

    monkeypatch.chdir(tmp_path)
    main = importlib.reload(main)

    assert not Path("backend/state.db").exists()
    app = main.app
    fresh = main.create_app()
    assert app is not None
    assert fresh is not None
    assert not Path("backend/state.db").exists()


def test_building_test_app_creates_no_default_state_db(sm, monkeypatch, tmp_path):
    """Building the app with an injected StateMachine must not touch the
    default backend/state.db path either."""
    monkeypatch.chdir(tmp_path)
    create_app(sm=sm)
    assert not Path("backend/state.db").exists()


# ---------------------------------------------------------------------------
# CORS middleware (Fix: Vite dev server on :5173 must be allowed cross-origin)
# ---------------------------------------------------------------------------

def test_cors_preflight_tasks_allows_vite_origin(client):
    """An OPTIONS preflight from the Vite dev origin to /tasks is allowed."""
    res = client.options(
        "/tasks",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_get_tasks_from_vite_origin(client):
    """A GET /tasks from the Vite dev origin carries the CORS allow header."""
    res = client.get("/tasks", headers={"Origin": "http://localhost:5173"})
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == "http://localhost:5173"


# ---------------------------------------------------------------------------
# GET /tasks
# ---------------------------------------------------------------------------

def test_get_tasks_empty(client):
    res = client.get("/tasks")
    assert res.status_code == 200
    assert res.json() == {"tasks": []}


def test_get_tasks_lists_rows(client, sm):
    sm.update_status("t1", "backlog")
    sm.update_status("t0", "backlog")
    sm.update_status("t0", "assigned")
    res = client.get("/tasks")
    assert res.status_code == 200
    assert res.json() == {
        "tasks": [
            {"task_id": "t0", "status": "assigned"},
            {"task_id": "t1", "status": "backlog"},
        ]
    }


# ---------------------------------------------------------------------------
# GET /tasks/{task_id}
# ---------------------------------------------------------------------------

def test_get_task(client, sm):
    sm.update_status("t1", "backlog")
    res = client.get("/tasks/t1")
    assert res.status_code == 200
    assert res.json() == {"task_id": "t1", "status": "backlog"}


def test_get_task_unknown_is_404(client):
    res = client.get("/tasks/no_such_task")
    assert res.status_code == 404
    assert "no_such_task" in res.json()["detail"]
    # A state-machine ValueError must never leak through as a 500.
    assert res.status_code != 500


# ---------------------------------------------------------------------------
# POST /tasks/{task_id}/resume  (the needs_human -> done edge)
# ---------------------------------------------------------------------------

def test_resume_needs_human_task(client, sm):
    to_needs_human(sm, "t1")
    res = client.post(
        "/tasks/t1/resume", json={"answer": "use the prod credentials"}
    )
    assert res.status_code == 200
    assert res.json() == {
        "task_id": "t1",
        "status": "done",
        "answer": "use the prod credentials",
    }
    assert sm.get_status("t1") == "done"


def test_resume_without_body_defaults_to_empty_answer(client, sm):
    to_needs_human(sm, "t1")
    res = client.post("/tasks/t1/resume")
    assert res.status_code == 200
    assert res.json()["answer"] == ""
    assert sm.get_status("t1") == "done"


def test_resume_unknown_task_is_404(client):
    res = client.post("/tasks/no_such/resume", json={"answer": "x"})
    assert res.status_code == 404


def test_resume_non_needs_human_is_409(client, sm):
    """A blocked (not yet escalated) task cannot be resumed directly."""
    for status in ("backlog", "assigned", "in_progress", "in_review",
                   "testing", "blocked"):
        sm.update_status("t1", status)
    res = client.post("/tasks/t1/resume", json={"answer": "x"})
    assert res.status_code == 409
    assert sm.get_status("t1") == "blocked"


def test_resume_done_task_is_409(client, sm):
    to_needs_human(sm, "t1")
    client.post("/tasks/t1/resume")
    res = client.post("/tasks/t1/resume")
    assert res.status_code == 409


# ---------------------------------------------------------------------------
# GET /cost
# ---------------------------------------------------------------------------

def test_cost_defaults(client):
    res = client.get("/cost")
    assert res.status_code == 200
    assert res.json() == {"total_spent": 0, "remaining_budget": 1000}


def test_cost_reflects_router_spending(sm):
    router = LLMRouter(budget_cap=1000)
    router.track_cost(50)  # 50 tokens on fast tier -> 50.0
    app = TestClient(create_app(sm=sm, router=router))
    res = app.get("/cost")
    assert res.status_code == 200
    assert res.json() == {"total_spent": 50, "remaining_budget": 950}


# ---------------------------------------------------------------------------
# POST /escalate/{task_id}
# ---------------------------------------------------------------------------

def test_escalate_blocked_task_returns_payload(client, sm):
    for status in ("backlog", "assigned", "in_progress", "in_review",
                   "testing", "blocked"):
        sm.update_status("t1", status)
    res = client.post(
        "/escalate/t1",
        json={
            "blocker": "QA failed twice",
            "attempted": ["retry", "rerun QA"],
            "options": ["fix test", "skip QA"],
        },
    )
    assert res.status_code == 200
    assert res.json() == {
        "task_id": "t1",
        "blocker_description": "QA failed twice",
        "attempted_actions": ["retry", "rerun QA"],
        "suggested_options": ["fix test", "skip QA"],
        "status": "needs_human",
    }
    assert sm.get_status("t1") == "needs_human"


def test_escalate_unknown_task_is_404(client):
    res = client.post("/escalate/no_such", json={"blocker": "x"})
    assert res.status_code == 404


def test_escalate_invalid_source_state_is_409(client, sm):
    """Escalation is only legal from `blocked`; a fresh backlog task is 409."""
    sm.update_status("t1", "backlog")
    res = client.post("/escalate/t1", json={"blocker": "x"})
    assert res.status_code == 409
    assert sm.get_status("t1") == "backlog"
