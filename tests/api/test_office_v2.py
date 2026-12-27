"""Tests for Virtual AI Office v2 store, drivers, orchestrator, and API/WS."""

import subprocess

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.engine.router import LLMRouter
from backend.engine.state_machine import StateMachine
from backend.engine.store import OfficeStore
from backend.executor.orchestrator import OfficeOrchestrator


def _init_git_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=path, check=True)
    (path / "README.md").write_text("# test repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=path, check=True)


@pytest.fixture
def office(tmp_path):
    sm = StateMachine(db_path=str(tmp_path / "office.db"))
    store = OfficeStore(state_machine=sm)
    router = LLMRouter(budget_cap=5000)
    orch = OfficeOrchestrator(
        store=store,
        router=router,
        sandbox_root=str(tmp_path / "sandboxes"),
        demo_step_delay=0.0,
    )
    app = create_app(sm=sm, router=router, store=store, orchestrator=orch)
    return TestClient(app), store, orch, tmp_path


def test_default_agents_seeded_and_hire_delete(office):
    client, _, _, _ = office
    state = client.get("/office/state").json()
    assert len(state["agents"]) == 15
    assert all(a["name"] == a["role"] for a in state["agents"])
    assert {a["role"] for a in state["agents"]} == {
        "Product Manager",
        "Business Analyst",
        "Scrum Master",
        "UI/UX Designer",
        "Technical Writer",
        "Solutions Architect",
        "Frontend Engineer",
        "Backend Engineer",
        "Mobile Developer",
        "Database Engineer",
        "AI/ML Engineer",
        "Lead Code Reviewer",
        "QA Automation",
        "Security Engineer",
        "DevOps / SRE",
    }

    hired = client.post(
        "/office/agents",
        json={
            "name": "Hasan",
            "role": "Performance Engineer",
            "system_prompt": "Profile and optimize latency",
            "color": "#14b8a6",
            "room": "engineering",
        },
    )
    assert hired.status_code == 200
    aid = hired.json()["id"]
    assert len(client.get("/office/agents").json()["agents"]) == 16

    deleted = client.delete(f"/office/agents/{aid}")
    assert deleted.status_code == 200
    assert len(client.get("/office/agents").json()["agents"]) == 15


def test_settings_and_drivers_status(office):
    client, _, _, _ = office
    ds = client.get("/office/drivers/status")
    assert ds.status_code == 200
    assert ds.json()["demo_available"] is True

    updated = client.put(
        "/office/settings",
        json={"default_driver": "auto", "max_retries": "4"},
    )
    assert updated.status_code == 200
    assert updated.json()["default_driver"] == "auto"
    assert updated.json()["max_retries"] == "4"


def test_direct_chat_with_agent(office):
    client, _, _, _ = office
    msg = client.post("/office/agents/pm-1/chat", json={"message": "Status update?"})
    assert msg.status_code == 200
    assert msg.json()["from_agent"] == "Product Manager"
    messages = client.get("/office/messages").json()["messages"]
    assert len(messages) == 2
    assert messages[0]["from_agent"] == "Sojol"
    assert "Sojol" in messages[1]["content"]


def test_models_endpoint_returns_401_hint_without_key(office):
    client, _, _, _ = office
    # Without a reachable server or key, returns structured response (ok: False)
    res = client.post(
        "/office/drivers/models",
        json={"api_base_url": "http://127.0.0.1:31415/v1", "api_key": ""},
    )
    assert res.status_code == 200
    body = res.json()
    assert "ok" in body and "models" in body


def test_full_demo_brief_with_real_git_diff(office):
    import asyncio

    client, store, orch, tmp_path = office
    repo = tmp_path / "sample_repo"
    _init_git_repo(repo)

    proj = client.post(
        "/office/projects",
        json={
            "name": "Sample ERP",
            "repo_path": str(repo),
            "test_command": "",
            "driver_mode": "demo",
        },
    ).json()

    results = asyncio.run(orch.run_brief(proj["id"], "Add inventory alert badge"))
    assert len(results) == 3
    assert all(r["status"] == "done" for r in results)
    # First task demonstrates a review catch-and-retry cycle (2 attempts).
    assert results[0]["retry_count"] == 2
    # Real git diff captured from worktree.
    assert "virtual_office_deliverables" in results[0]["diff_text"]
    assert results[0]["handover_summary"]

    # Boss approve handover works cleanly.
    res = client.post(f"/office/tasks/{results[0]['task_id']}/approve")
    assert res.status_code == 200
    assert res.json()["approved"] is True


def test_hitl_escalation_persisted_and_resumed(office):
    import asyncio

    client, store, orch, tmp_path = office
    proj = client.post(
        "/office/projects",
        json={"name": "Deploy Test", "repo_path": "", "driver_mode": "demo"},
    ).json()

    results = asyncio.run(orch.run_brief(proj["id"], "Configure production secret api_key"))
    assert any(r["status"] == "needs_human" for r in results)
    escalations = client.get("/office/state").json()["escalations"]
    open_esc = [e for e in escalations if not e["resolved"]]
    assert len(open_esc) >= 1

    for esc in open_esc:
        resumed = client.post(
            f"/office/tasks/{esc['task_id']}/resume",
            json={"answer": "Use staging key from .env", "retry": False},
        )
        assert resumed.status_code == 200
        assert resumed.json()["status"] == "done"
    assert all(e["resolved"] for e in store.list_escalations())


def test_websocket_sends_initial_snapshot(office):
    client, _, _, _ = office
    with client.websocket_connect("/ws") as ws:
        event = ws.receive_json()
        assert event["type"] == "snapshot"
        assert len(event["payload"]["agents"]) == 15


def test_api_key_masking_and_preservation(office, monkeypatch):
    client, store, _, _ = office

    saved = client.put("/office/settings", json={"api_key": "sk-test-secret-9876"})
    assert saved.status_code == 200
    assert saved.json()["api_key"] == "••••9876"
    assert store.get_settings()["api_key"] == "sk-test-secret-9876"

    assert client.get("/office/settings").json()["api_key"] == "••••9876"
    assert client.get("/office/state").json()["settings"]["api_key"] == "••••9876"
    with client.websocket_connect("/ws") as ws:
        snap = ws.receive_json()
        assert snap["payload"]["settings"]["api_key"] == "••••9876"

    # Echoing masked key does not overwrite the real stored key.
    echoed = client.put("/office/settings", json={"api_key": "••••9876", "max_retries": "5"})
    assert echoed.status_code == 200
    assert echoed.json()["api_key"] == "••••9876"
    assert echoed.json()["max_retries"] == "5"
    assert store.get_settings()["api_key"] == "sk-test-secret-9876"

    # /office/drivers/models falls back to unmasked key when masked/empty is sent.
    captured_keys = []

    async def fake_fetch(base_url: str, api_key: str, timeout: int = 15):
        captured_keys.append(api_key)
        return {"ok": True, "models": ["gpt-test"], "error": None}

    monkeypatch.setattr("backend.api.main.fetch_openai_models", fake_fetch)
    res = client.post(
        "/office/drivers/models",
        json={"api_base_url": "http://127.0.0.1:31415/v1", "api_key": "••••9876"},
    )
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert captured_keys == ["sk-test-secret-9876"]

    # Sending empty string clears the key.
    cleared = client.put("/office/settings", json={"api_key": ""})
    assert cleared.status_code == 200
    assert cleared.json()["api_key"] == ""
    assert store.get_settings()["api_key"] == ""


def test_input_validation_and_ws_origin(office):
    from starlette.websockets import WebSocketDisconnect

    client, _, _, tmp_path = office

    bad_proj = client.post(
        "/office/projects",
        json={"name": "Bad", "repo_path": str(tmp_path / "does_not_exist"), "driver_mode": "demo"},
    )
    assert bad_proj.status_code == 400

    assert client.put("/office/settings", json={"max_retries": "0"}).status_code == 400
    assert client.put("/office/settings", json={"budget_cap": "-5"}).status_code == 400
    assert client.put("/office/settings", json={"api_base_url": "ftp://bad-host"}).status_code == 400
    assert client.post("/office/agents", json={"name": "X", "role": "QA", "room": "mars"}).status_code == 400
    assert client.patch("/office/agents/pm-1", json={"driver": "bogus"}).status_code == 400

    # Allowed localhost origin connects; disallowed external origin is rejected.
    with client.websocket_connect("/ws", headers={"Origin": "http://localhost:5173"}) as ws:
        assert ws.receive_json()["type"] == "snapshot"

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}) as ws:
            ws.receive_json()
    assert exc_info.value.code == 1008


def test_hire_agent_places_desk_in_chosen_room(office):
    client, _, _, _ = office
    hired = client.post(
        "/office/agents",
        json={"name": "Pen Tester", "role": "Pen Tester", "room": "qa_lab"},
    )
    assert hired.status_code == 200
    agent = hired.json()
    assert agent["room"] == "qa_lab"
    assert 17 <= agent["desk_x"] <= 23
    assert 7 <= agent["desk_y"] <= 12


def test_approve_cleans_worktree_and_preserves_branch(office):
    import asyncio
    from pathlib import Path

    client, store, orch, tmp_path = office
    repo = tmp_path / "wt_repo"
    _init_git_repo(repo)

    proj = client.post(
        "/office/projects",
        json={"name": "WT Cleanup", "repo_path": str(repo), "driver_mode": "demo"},
    ).json()
    results = asyncio.run(orch.run_brief(proj["id"], "Add telemetry endpoint"))
    tid = results[0]["task_id"]
    wt_dir = repo / ".worktrees" / tid
    assert wt_dir.is_dir()

    res = client.post(f"/office/tasks/{tid}/approve")
    assert res.status_code == 200
    assert not wt_dir.exists()
    branch_check = subprocess.run(
        ["git", "branch", "--list", f"task-{tid}"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    assert f"task-{tid}" in branch_check.stdout
    msgs = client.get("/office/messages").json()["messages"]
    assert msgs[-1]["from_agent"] == "Sojol"


def test_request_changes_validates_and_spawns_bounded_revision(office):
    import asyncio

    client, store, orch, tmp_path = office
    proj = client.post(
        "/office/projects",
        json={"name": "Revision Flow", "repo_path": "", "driver_mode": "demo"},
    ).json()
    results = asyncio.run(orch.run_brief(proj["id"], "Add export button"))
    tid = results[0]["task_id"]

    assert client.post(f"/office/tasks/{tid}/request-changes", json={"feedback": "   "}).status_code == 400

    rev1 = client.post(
        f"/office/tasks/{tid}/request-changes",
        json={"feedback": "Include CSV header row"},
    )
    assert rev1.status_code == 200
    rev1_id = rev1.json()["revision_task_id"]
    assert len(rev1_id) <= 48

    rev2 = client.post(
        f"/office/tasks/{rev1_id}/request-changes",
        json={"feedback": "Also quote commas"},
    )
    assert rev2.status_code == 200
    rev2_id = rev2.json()["revision_task_id"]
    assert len(rev2_id) <= 48
    assert rev2_id != rev1_id
    assert store.get_task(rev2_id) is not None


def test_hitl_retry_reexecutes_and_completes(office):
    import asyncio

    client, store, orch, tmp_path = office
    proj = client.post(
        "/office/projects",
        json={"name": "HITL Retry", "repo_path": "", "driver_mode": "demo"},
    ).json()
    results = asyncio.run(orch.run_brief(proj["id"], "Configure production secret api_key"))
    escalated = next(r for r in results if r["status"] == "needs_human")

    res = client.post(
        f"/office/tasks/{escalated['task_id']}/resume",
        json={"answer": "Use vault secret", "retry": True},
    )
    assert res.status_code == 200
    # Wait briefly for background retry task to finish in demo mode (delay=0.0).
    for _ in range(50):
        task_now = store.get_task(escalated["task_id"])
        if task_now and task_now["status"] == "done":
            break
        import time
        time.sleep(0.05)
    assert store.get_task(escalated["task_id"])["status"] == "done"


def test_store_startup_migrates_legacy_founder_rows(tmp_path):
    legacy_name = "Sa" + "jal"
    db_path = tmp_path / "legacy.db"
    sm = StateMachine(db_path=str(db_path))
    store1 = OfficeStore(state_machine=sm)
    store1.add_message(from_agent=legacy_name, to_agent="team", content=f"{legacy_name} brief")
    store1.update_agent("pm-1", status_text=f"Need {legacy_name}!")

    # Reopening OfficeStore normalizes legacy strings idempotently.
    store2 = OfficeStore(state_machine=StateMachine(db_path=str(db_path)))
    msgs = store2.list_messages()
    assert msgs[0]["from_agent"] == "Sojol"
    assert msgs[0]["content"] == "Sojol brief"
    assert store2.get_agent("pm-1")["status_text"] == "Need Sojol!"


def test_openai_driver_reasoning_fallback_and_plan_parser(office, monkeypatch):
    import asyncio
    import httpx
    from backend.executor.drivers import OpenAICompatDriver

    _, _, orch, _ = office

    # Plan parser handles prose containing braces before JSON block.
    prose = "Note: {foo} is not tasks. ```json\n{\"tasks\": [{\"title\": \"T1\", \"description\": \"D1\", \"role\": \"Backend\", \"priority\": \"high\"}]}\n```"
    parsed = orch._parse_plan_tasks(prose, "req", None)
    assert parsed[0]["title"] == "T1"

    calls = {"count": 0}

    class FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request("POST", "http://127.0.0.1:31415/v1/chat/completions")
                raise httpx.HTTPStatusError("err", request=req, response=self)

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                return FakeResp(429, {"error": "rate limited"})
            return FakeResp(
                200,
                {"choices": [{"message": {"content": None, "reasoning_content": "Implemented cleanly"}}]},
            )

    monkeypatch.setattr("backend.executor.drivers.httpx.AsyncClient", FakeClient)
    drv = OpenAICompatDriver(
        {"api_base_url": "http://127.0.0.1:31415/v1", "api_key": "k", "api_model": "m1"}
    )

    async def noop_log(_line: str) -> None:
        return None

    res = asyncio.run(drv.run("hi", ".", "sys", noop_log))
    assert res.success is True
    assert res.output == "Implemented cleanly"
    assert calls["count"] == 2


def test_settings_rejects_non_finite_budget_cap(office):
    client, _, _, _ = office
    for bad in ("nan", "NaN", "inf", "-inf", "Infinity"):
        res = client.put("/office/settings", json={"budget_cap": bad})
        assert res.status_code == 400, f"Expected 400 for budget_cap={bad!r}, got {res.status_code}"


def test_workspace_toolset_sandboxing_and_edits(tmp_path):
    from backend.executor.workspace_tools import WorkspaceToolset

    repo = tmp_path / "ws"
    repo.mkdir()
    (repo / ".env").write_text("SECRET=123\n", encoding="utf-8")
    ts = WorkspaceToolset(str(repo), allow_writes=True)

    # Write + read + edit + search + list
    assert ts.write_file("app/Http/Hello.php", "<?php\n// old\n").startswith("OK:")
    assert "app/Http/Hello.php" in ts.list_files(".")
    assert "1: <?php" in ts.read_file("app/Http/Hello.php")
    assert ts.edit_file("app/Http/Hello.php", "// old", "// new").startswith("OK:")
    assert "// new" in ts.search_text("new")

    # Security blocks: path traversal, .env read/write, vendor write
    import asyncio
    assert "Error:" in asyncio.run(ts.dispatch("read_file", {"path": "../outside.txt"}))
    assert "Error:" in asyncio.run(ts.dispatch("write_file", {"path": "../evil.txt", "content": "x"}))
    assert "Error:" in asyncio.run(ts.dispatch("read_file", {"path": ".env"}))
    assert "Error:" in asyncio.run(ts.dispatch("write_file", {"path": ".env", "content": "HACK=1"}))
    assert "Error:" in asyncio.run(ts.dispatch("write_file", {"path": "vendor/hack.php", "content": "x"}))


def test_openai_driver_multi_turn_code_and_merge_on_approve(office, monkeypatch):
    import asyncio
    import json
    import httpx

    client, store, orch, tmp_path = office
    repo = tmp_path / "real_api_repo"
    _init_git_repo(repo)

    store.update_settings({"api_key": "test-key", "api_base_url": "http://127.0.0.1:31415/v1", "api_model": "mock"})
    proj = client.post(
        "/office/projects",
        json={"name": "Real Coding Test", "repo_path": str(repo), "test_command": "", "driver_mode": "api"},
    ).json()

    seq = [
        # 1. PM plan (single task)
        json.dumps({"tasks": [{"title": "Add greeting file", "description": "Create hello.txt", "role": "Backend", "priority": "high"}]}),
        # 2. Coder write_file tool call
        json.dumps({"tool": "write_file", "args": {"path": "hello.txt", "content": "Hello from AI Office!\n"}}),
        # 3. Coder finish tool call
        json.dumps({"tool": "finish", "args": {"summary": "Created hello.txt"}}),
        # 4. Reviewer approve
        json.dumps({"tool": "finish", "args": {"verdict": "approve", "summary": "LGTM"}}),
        # 5. QA single-turn pass
        "QA passed.",
    ]
    idx = {"i": 0}

    class FakeResp:
        status_code = 200

        def __init__(self, text):
            self._text = text

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": self._text}}], "usage": {"total_tokens": 10}}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            text = seq[min(idx["i"], len(seq) - 1)]
            idx["i"] += 1
            return FakeResp(text)

    monkeypatch.setattr("backend.executor.drivers.httpx.AsyncClient", FakeClient)

    results = asyncio.run(orch.run_brief(proj["id"], "Create hello.txt"))
    assert len(results) == 1
    task = results[0]
    assert task["status"] == "done"
    assert "Hello from AI Office!" in task["diff_text"]
    assert not (repo / "hello.txt").exists()

    # Approve & merge brings commit into repo main branch
    merged = client.post(f"/office/tasks/{task['task_id']}/approve", json={"merge": True})
    assert merged.status_code == 200
    assert merged.json()["merged"] is True
    assert (repo / "hello.txt").exists()
    assert (repo / "hello.txt").read_text(encoding="utf-8") == "Hello from AI Office!\n"




def test_workspace_tools_schemas_primer_and_syntax(tmp_path):
    from backend.executor.workspace_tools import (
        build_repo_primer,
        check_syntax,
        extract_tool_calls,
        get_openai_tools,
    )

    # 1. OpenAI tool schemas
    code_tools = get_openai_tools("code", has_tests=True)
    names = {t["function"]["name"] for t in code_tools}
    assert {"list_files", "search_text", "read_file", "write_file", "edit_file", "run_tests", "finish"} <= names

    review_tools = get_openai_tools("review", has_tests=False)
    rev_names = {t["function"]["name"] for t in review_tools}
    assert "write_file" not in rev_names
    assert "finish" in rev_names

    # 2. Native tool_calls ID preservation
    msg = {
        "tool_calls": [
            {
                "id": "call_abc123",
                "function": {"name": "read_file", "arguments": '{"path": "app.py"}'},
            }
        ]
    }
    calls = extract_tool_calls("", msg)
    assert calls == [{"tool": "read_file", "args": {"path": "app.py"}, "id": "call_abc123"}]

    # 3. Repo primer
    (tmp_path / "artisan").write_text("", encoding="utf-8")
    (tmp_path / "routes").mkdir()
    (tmp_path / "routes" / "web.php").write_text("<?php\nRoute::get('/', fn() => 'ok');\n", encoding="utf-8")
    primer = build_repo_primer(str(tmp_path))
    assert "Laravel / PHP" in primer
    assert "routes/web.php" in primer

    # 4. Syntax check (Python & JSON)
    good_py = tmp_path / "ok.py"
    good_py.write_text("x = 1 + 2\n", encoding="utf-8")
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{broken", encoding="utf-8")
    ok, err = check_syntax(str(tmp_path), ["ok.py", "bad.json"])
    assert not ok
    assert "bad.json" in err
    ok2, _ = check_syntax(str(tmp_path), ["ok.py"])
    assert ok2


def test_compact_messages_and_probe_models_endpoint(office, monkeypatch):
    from backend.executor.drivers import _compact_messages

    long_obs = "A" * 1000
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "task"},
        {"role": "assistant", "content": "calling tool"},
        {"role": "tool", "tool_call_id": "1", "content": long_obs},
        *[{"role": "user", "content": f"tail {i}"} for i in range(6)],
    ]
    compacted = _compact_messages(msgs, keep_tail=6)
    assert len(compacted) == len(msgs)
    assert "compacted" in compacted[3]["content"]
    assert compacted[0]["content"] == "sys"
    assert compacted[-1]["content"] == "tail 5"

    async def fake_probe(base_url, api_key):
        return {
            "ok": True,
            "results": [{"model": "claude-sonnet-4-5", "ok": True, "status": 200, "latency_ms": 120, "error": None}],
            "recommended": {
                "api_model": "claude-sonnet-4-5",
                "api_model_powerful": "claude-sonnet-4-5",
                "api_model_balanced": "claude-sonnet-4-5",
                "api_model_fast": "claude-sonnet-4-5",
            },
            "error": None,
        }

    monkeypatch.setattr("backend.api.main.probe_openai_models", fake_probe)
    client, _, _, _ = office
    resp = client.post("/office/drivers/test-models", json={})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["recommended"]["api_model_powerful"] == "claude-sonnet-4-5"


def test_cancel_task_and_recover_orphaned_runs(office):
    import asyncio

    client, store, orch, _ = office
    proj = store.create_project("TestERP", "", "", "demo")
    t1 = store.create_task("t-stuck-1", "Stuck task", "desc", project_id=proj["id"], assignee_agent_id="be-1")
    store.transition_task(t1["task_id"], "assigned")
    store.transition_task(t1["task_id"], "in_progress")
    store.update_agent("be-1", state="coding", status_text="Working", current_task_id=t1["task_id"])

    recovered = asyncio.run(orch.recover_orphaned_runs())
    assert recovered == 1
    assert store.get_task(t1["task_id"])["status"] == "needs_human"
    assert store.get_agent("be-1")["state"] == "idle"

    t2 = store.create_task("t-cancel-2", "Cancel me", "desc", project_id=proj["id"], assignee_agent_id="fe-1")
    store.transition_task(t2["task_id"], "assigned")
    store.transition_task(t2["task_id"], "in_progress")
    resp = client.post(f"/office/tasks/{t2['task_id']}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "needs_human"
    assert "Cancelled" in resp.json()["handover_summary"]

    not_found = client.post("/office/tasks/does-not-exist/cancel")
    assert not_found.status_code == 404
