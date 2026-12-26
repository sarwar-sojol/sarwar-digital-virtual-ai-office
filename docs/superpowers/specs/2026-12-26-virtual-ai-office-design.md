# Virtual AI Office Orchestration System - Design Document

## Intent and The Why
Modern software engineering and multidisciplinary team workflows can be supercharged by autonomous, specialized AI agents collaborating in a virtual office. Users need a system where a single high-level project brief is automatically decomposed, assigned across specialized AI roles (PM, Architect, Engineers, QA, Reviewer, DevOps, Marketing, Design), executed in sandboxed workspaces with strict review and QA retry gates, escalated to humans when ambiguous or blocked, and monitored via a clean real-time web dashboard.

## Goals, Non-Goals, Anti-Goals
### Goals
- **Config-Driven Department Packs:** JSON/YAML definitions for custom agents, departments, prompts, models, and allowed tools without core engine changes.
- **Robust LLM Router:** Tier-based routing (cheap/fast models for formatting/triage, high-capability models for architecture and complex coding) with fallback and token/cost tracking.
- **Autonomous Task Board & Handoffs:** SQLite WAL backend with atomic status transitions (`backlog` -> `assigned` -> `in_progress` -> `in_review` -> `testing` -> `blocked` -> `needs_human` -> `done`). Structured inter-agent message bus.
- **Sandboxed Execution & Review Gate:** Git worktree per task, automatic unit test / build execution, up to `max_retries: 3` on QA/review failure before HITL escalation.
- **Human-in-the-Loop (HITL):** Notification triggers for ambiguity, credentials, security risks, or retry exhaustion, with an actionable "Resume with Human Answer" interface.
- **Web Dashboard:** React + Vite + Tailwind CSS frontend providing Agent Roster, Kanban Board, Communication Logs, Diff/Test Viewer, Cost Meter, and HITL Inbox.

### Non-Goals
- Production enterprise Kubernetes distributed actor clusters (single-node async Python worker pool with SQLite WAL is targeted for high reliability and ease of local/headless execution).
- Proprietary SaaS cloud hosting out of the box (runs locally out-of-the-box with `.env` API keys).

### Anti-Goals
- Unstructured free-form chat loops without state validation or test verification.

## Constraints
- Python 3.10+ async backend (FastAPI).
- React + Vite + Tailwind frontend.
- Local SQLite database with WAL mode.
- Git worktree isolation for code execution tasks.

## Approaches Considered
1. **Node.js/TypeScript Stack:** Good for full-stack unification, but Python offers superior stability for LLM orchestration SDKs, subprocess execution control, and tool-calling toolkits. **(Selected)**
2. **Python FastAPI + React SPA:** Clean separation of concerns, robust async Python engine, highly responsive Tailwind dashboard. **(Selected)**

## Architecture & Components

### 1. Engine & Department Packs (`backend/engine/`)
- `config_loader.py`: Parses YAML/JSON definitions for agents and department packs (`software.yaml`, `marketing.yaml`, `design.yaml`).
- `router.py`: LLM router supporting model tiers (`fast`, `balanced`, `powerful`), cost calculation per token, and automatic fallback.
- `state_machine.py`: SQLite WAL state manager enforcing valid transitions and task persistence.
- `message_bus.py`: Structured inter-agent messaging (`task_id`, `from_agent`, `to_agent`, `type`, `payload`).

### 2. Task Board & Execution Loop (`backend/executor/`)
- `planner.py`: PM Agent prompt template to break brief into epics and tasks with dependencies.
- `runner.py`: Git worktree manager, tool execution sandbox, test runner, and QA review loop (up to 3 retries).
- `hitl.py`: Escalation manager for `needs_human` states.

### 3. API & Web Server (`backend/api/`)
- FastAPI REST endpoints + WebSockets for real-time dashboard updates.
- Endpoints for projects, tasks, agents, messages, HITL actions, and cost metrics.

### 4. Frontend Dashboard (`frontend/`)
- React + Vite + Tailwind CSS SPA.
- Views:
  - Kanban Board (drag/drop or live status view)
  - Agent Roster & Department Switcher
  - Agent-to-Agent Communication Log
  - Diff & Test Viewer
  - Cost & Token Meter
  - HITL Escalation Inbox ("Resume with Human Answer")

## Verification Plan
1. Automated unit tests for engine state transitions, LLM router fallbacks, and task handoffs (`pytest`).
2. End-to-end integration demo script (`scripts/demo_pipeline.py`) simulating requirement -> PM plan -> task execution -> test failure -> retry loop -> HITL escalation -> resume -> completion.
3. Verification of frontend build and FastAPI server startup.
