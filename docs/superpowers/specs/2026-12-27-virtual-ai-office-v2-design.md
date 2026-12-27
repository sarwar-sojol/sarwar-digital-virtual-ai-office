# Sarwar Digital — Virtual AI Office v2 Design Document

## Intent & Goals
Transform `D:\Virtual AI Office` into **Sarwar Digital's** interactive **2D Pixel-Art Virtual AI Office** — completely decoupled from any single product or client codebase. The user (Boss) assigns software development requirements for any client or internal project repository, and autonomous AI employees plan, code in isolated git worktrees, review, test, escalate blockers to the Boss, and hand over verified diffs.

### Goals
- **2D Top-Down Pixel-Art Office (HTML5 Canvas):** Boss Office, Meeting Room, Engineering Floor, QA & Testing Lab, and Coffee Lounge. Walkable Boss avatar (WASD/Arrows or click-to-walk); click any agent or desk to inspect live logs, chat, and tasks.
- **Custom Virtual Employees:** Default 6-agent Software Team (`PM`, `Architect`, `Frontend`, `Backend`, `QA`, `Reviewer`) plus **"Hire Agent"** CRUD to add custom employees with custom roles, prompts, drivers, models, and colors.
- **Autonomous Coding & Review Loop:**
  1. Boss submits project path + requirement → `PM` & `Architect` huddle in the Meeting Room and decompose tasks.
  2. Assigned developers work at their desks inside isolated git worktrees (or managed sandbox folders if no git repo is provided).
  3. `Reviewer` reviews real `git diff` and `QA` runs configured test command / QA check. Failed checks loop back to `in_progress` up to `max_retries` (default 3).
  4. Retry exhaustion or blockers transition to `blocked → needs_human`, persisting the escalation, walking the agent to the **Boss Desk**, and triggering a notification alert.
  5. Passing tasks transition to `done` (ready for Boss handover review) with full `git diff`, test output, and handover summary.
- **Pluggable Agent Drivers:**
  - **Local CLI Driver (`CLIDriver`):** Executes `claude`, `gemini`, or custom CLI command templates as async subprocesses with live streaming output.
  - **OpenAI-Compatible API Driver (`OpenAICompatDriver`):** Calls `{base_url}/chat/completions` (OpenAI, FreeLLMAPI, OpenRouter, Ollama).
  - **Interactive Demo Driver (`DemoDriver`):** Generates realistic task breakdowns, writes real files in the task worktree for genuine `git diff` inspection, runs review/QA loops, and demonstrates HITL escalation when triggered.
- **One-Click Launcher:** `start_office.bat` / `start_office.ps1` launches FastAPI + Vite dev server and opens the browser.

### Non-Goals / Anti-Goals
- Multi-tenant cloud SaaS or Kubernetes clusters (single-developer local office).
- Auto-merging to `main` or auto-pushing to remotes without explicit Boss approval.

## Approaches Considered
1. **Approach 1 (Selected): Custom HTML5 Canvas 2D Pixel Office + FastAPI WebSocket Orchestrator** — Lightweight, 60 FPS procedural pixel art, seamless React/Tailwind integration, full control over agent movement and real-time logs.
2. **Approach 2: Phaser 3 Game Engine + FastAPI WebSocket Orchestrator** — Larger bundle and harder React state sync than needed for a crisp top-down office.
3. **Approach 3: Minimal SVG/CSS Grid + Orchestrator First** — Faster backend focus, but lacks the interactive game-like office experience the user asked for.

## Architecture
- **Backend (`backend/`)**
  - `engine/state_machine.py`: Supports retry cycles (`in_review → in_progress`, `testing → in_progress`), direct completion (`testing → done`), and human resume (`needs_human → in_progress | done`).
  - `engine/store.py`: SQLite WAL `OfficeStore` with `projects`, `agents`, `office_tasks`, `messages`, `escalations`, and `settings` tables. Lazy init (no DB created on import).
  - `executor/drivers.py`: `detect_available_drivers()`, `CLIDriver`, `OpenAICompatDriver`, `DemoDriver`.
  - `executor/orchestrator.py`: Async `OfficeOrchestrator` driving room movement, WebSocket broadcasts, git worktree execution, real diff capture, review/QA retry loop, HITL persistence, and Boss chat.
  - `api/main.py`: Preserves legacy `/tasks`, `/cost`, `/escalate/{id}` endpoints; adds `WS /ws` and `/office/*` REST endpoints.
- **Frontend (`frontend/src/`)**
  - `office/map.ts`, `office/sprites.ts`, `office/OfficeCanvas.tsx`: 24×15 tile procedural pixel-art office with smooth path interpolation, walkable Boss avatar, live status bubbles, and HITL alert beacons.
  - `lib/officeApi.ts`, `lib/useOfficeSocket.ts`: Typed REST + auto-reconnecting WebSocket state sync.
  - `components/TopBar.tsx`, `components/SideDrawer.tsx`, `components/Modals.tsx`: Full Command Center (Give Work, Hire Agent, Settings, Agent Inspector + Live Logs + Direct Chat, Kanban, Office Chat, Handover & Diff Viewer).
