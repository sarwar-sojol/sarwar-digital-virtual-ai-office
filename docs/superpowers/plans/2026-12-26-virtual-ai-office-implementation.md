# Virtual AI Office Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a production-ready Virtual AI Office orchestration system that enables autonomous agent collaboration, structured task management, and human-in-the-loop escalation.

**Architecture:** The system uses a modular Python FastAPI backend with SQLite (WAL mode) for state management and an asynchronous task runner utilizing Git worktrees for sandboxed execution. Frontend integration is achieved through a React/Vite/Tailwind dashboard communicating via REST/WebSockets, with department-specific configurations managed via JSON/YAML presets.

**Tech Stack:** Python 3.10+ (FastAPI, SQLite, AIOHTTP, Git), React (Vite, Tailwind, TypeScript).

**Spec:** [docs/superpowers/specs/2026-12-26-virtual-ai-office-design.md](../specs/2026-12-26-virtual-ai-office-design.md)

## Global Constraints

- Python 3.10+ (async/await)
- Git worktree per task for sandboxed code execution
- SQLite in WAL mode for atomic state transitions
- `max_retries: 3` hard limit per task for QA/Review failure
- Enforced budget/token caps per task and per run
- Structured `needs_human` escalation payload: `{task_id, blocker_description, attempted_actions, suggested_options}`

## Review Focus

- Ambiguous project brief: System must halt and trigger HITL escalation with requirement clarification options.
- Secret/credential leakage: Runner must detect sensitive patterns and trigger HITL alert before proceeding.
- Budget cap exhaustion: Engine must halt task execution and alert the human supervisor.
- Agent role/department mismatch: Configuration loader must validate agent capabilities against task assignments.
- Git merge conflict in worktree: Execution engine must treat conflicts as QA/Review failures and initiate retry or escalation.
- LLM provider failure: LLM router must fallback to secondary provider on exception.

---

### Task 1: Core Engine & Department Configs

**Files:**
- Create: `backend/engine/config_loader.py`
- Create: `backend/configs/departments/software.yaml`
- Test: `tests/engine/test_config_loader.py`

**Interfaces:**
- Produces: `load_department_config(name: str) -> dict`

- [ ] **Step 1: Write the failing test for `load_department_config`**

```python
import pytest
from backend.engine.config_loader import load_department_config

def test_load_software_config():
    config = load_department_config("software")
    assert "roles" in config
    assert "PM" in config["roles"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/engine/test_config_loader.py -v`
Expected: FAIL "ModuleNotFoundError" or "FileNotFoundError"

- [ ] **Step 3: Implement `load_department_config` in `backend/engine/config_loader.py`**

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/engine/test_config_loader.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/engine/config_loader.py backend/configs/departments/software.yaml tests/engine/test_config_loader.py
git commit -m "feat: add engine config loader and software department preset"
```

### Task 2: LLM Router with Mock & Budget Tracking

**Files:**
- Create: `backend/engine/router.py`
- Test: `tests/engine/test_router.py`

**Interfaces:**
- Consumes: `load_department_config`
- Produces: `LLMRouter.route(prompt: str, tier: str) -> str`, `LLMRouter.track_cost(tokens: int)`

- [ ] **Step 1: Write the failing test for `LLMRouter` mock and cost tracking**

```python
from backend.engine.router import LLMRouter

def test_router_budget_tracking():
    router = LLMRouter(budget_cap=1000)
    router.track_cost(tokens=500)
    assert router.get_remaining_budget() == 500
    with pytest.raises(Exception):
        router.track_cost(tokens=600)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/engine/test_router.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `LLMRouter` in `backend/engine/router.py`**

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/engine/test_router.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/engine/router.py tests/engine/test_router.py
git commit -m "feat: implement mock LLM router with budget tracking"
```

### Task 3: Task Board & State Machine (SQLite WAL)

**Files:**
- Create: `backend/engine/state_machine.py`
- Create: `backend/db.py`
- Test: `tests/engine/test_state_machine.py`

**Interfaces:**
- Produces: `StateMachine.update_status(task_id: str, new_status: str)`, `StateMachine.get_status(task_id: str)`

- [ ] **Step 1: Write the failing test for `StateMachine` transitions**

```python
from backend.engine.state_machine import StateMachine

def test_status_transition():
    sm = StateMachine()
    sm.update_status("task1", "in_progress")
    assert sm.get_status("task1") == "in_progress"
```

- [ ] **Step 2: Run test to verify it fails**

- [ ] **Step 3: Implement `StateMachine` in `backend/engine/state_machine.py`**

- [ ] **Step 4: Run test to verify it passes**

- [ ] **Step 5: Commit**

```bash
git add backend/engine/state_machine.py backend/db.py tests/engine/test_state_machine.py
git commit -m "feat: add task board state machine with SQLite WAL support"
```

### Task 4: Sandboxed Git Worktree Executor & QA Retry Loop

**Files:**
- Create: `backend/executor/runner.py`
- Test: `tests/executor/test_runner.py`

**Interfaces:**
- Consumes: `StateMachine.update_status`, `LLMRouter.route`
- Produces: `Executor.run_task(task_id: str) -> bool`

- [ ] **Step 1: Write failing test for Git worktree creation and retry loop**

```python
from backend.executor.runner import Executor

def test_retry_loop_maxes_out():
    executor = Executor(max_retries=3)
    assert executor.attempts <= 3
```

- [ ] **Step 2: Implement `Executor` and retry logic in `backend/executor/runner.py`**

- [ ] **Step 3: Run test to verify it passes**

Run: `pytest tests/executor/test_runner.py -v`

- [ ] **Step 4: Commit**

```bash
git add backend/executor/runner.py tests/executor/test_runner.py
git commit -m "feat: add sandboxed Git worktree runner with QA retry loop"
```

### Task 5: HITL Escalation Engine

**Files:**
- Create: `backend/engine/hitl.py`
- Test: `tests/engine/test_hitl.py`

**Interfaces:**
- Produces: `HITLEngine.escalate(task_id: str, blocker: str, attempted: list, options: list) -> dict`

- [ ] **Step 1: Write failing test for structured `needs_human` payload**

```python
from backend.engine.hitl import HITLEngine

def test_hitl_payload():
    hitl = HITLEngine()
    payload = hitl.escalate("t1", "Auth error", ["retry"], ["Ignore", "Abort"])
    assert "task_id" in payload
    assert payload["options"] == ["Ignore", "Abort"]
```

- [ ] **Step 2: Implement `HITLEngine` in `backend/engine/hitl.py`**

- [ ] **Step 3: Run test to verify it passes**

Run: `pytest tests/engine/test_hitl.py -v`

- [ ] **Step 4: Commit**

```bash
git add backend/engine/hitl.py tests/engine/test_hitl.py
git commit -m "feat: add HITL escalation engine with structured payload"
```

### Task 6: FastAPI API Layer

**Files:**
- Create: `backend/api/main.py`
- Test: `tests/api/test_api.py`

**Interfaces:**
- Consumes: `Executor.run_task`, `HITLEngine.escalate`
- Produces: `GET /tasks`, `POST /tasks/{id}/resume`

- [ ] **Step 1: Implement FastAPI endpoints**

```python
from fastapi import FastAPI
app = FastAPI()
```

- [ ] **Step 2: Commit**

```bash
git add backend/api/main.py tests/api/test_api.py
git commit -m "feat: add FastAPI API layer"
```

### Task 7: React Frontend Dashboard

**Files:**
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/components/KanbanBoard.tsx`

**Interfaces:**
- Consumes: FastAPI `GET /tasks`

- [ ] **Step 1: Build dashboard views**

- [ ] **Step 2: Commit**

```bash
git add frontend/src/App.tsx frontend/src/components/KanbanBoard.tsx
git commit -m "feat: add React frontend dashboard"
```

### Task 8: Integration Demo Pipeline

**Files:**
- Create: `scripts/demo_pipeline.py`

**Interfaces:**
- Consumes: All previous components

- [ ] **Step 1: Implement demo script simulating full flow**

```python
def main():
    # 1. Init StateMachine
    # 2. Init Router
    # 3. Trigger Planner
    # 4. Run Task (Simulate 2 QA fails)
    # 5. Trigger HITL
    # 6. Resume and complete
```

- [ ] **Step 2: Run demo**

Run: `python scripts/demo_pipeline.py`
Expected: Pipeline completes successfully

- [ ] **Step 3: Commit**

```bash
git add scripts/demo_pipeline.py
git commit -m "chore: add integration demo pipeline"
```