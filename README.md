# Sarwar Digital — Virtual AI Office

An interactive **Gather.town-style 2D Virtual AI Office** built for running day-to-day software engineering workflows with a full autonomous AI team. Give your office a project and a requirement — the 15 specialized AI employees plan in the Meeting Room, code inside isolated git worktrees, review real diffs, run automated tests, escalate blockers to you (HITL), and hand over verified commits ready to approve and merge.

## Features

- **Gather.town-Style 2D Virtual Office**
  - Warm top-down pixel-art HQ rendered on a crisp 2× offscreen HTML5 canvas (`960×576` world at `1920×1152` static resolution) with 7 themed rooms (Executive Suite, War & Meeting Room, Design & Docs Studio, Engineering Floor, QA & Security Lab, DevOps & Server Ops, Café & Game Lounge) plus Lobby.
  - Walk around with **WASD / Arrow keys** or **click-to-walk** using BFS pathfinding through doorways and around furniture.
  - Proximity circle & quick interaction (**`X`** to talk to the nearest AI employee), zoom & pan, room jump pills, live minimap, and a collapsible right panel (**`»`**, top bar toggle, or **`]`**).
- **Complete 15-Role Software Company Roster**
  - Role-named AI employees across every department:
    - *Product & Delivery:* `Product Manager`, `Business Analyst`, `Scrum Master`
    - *Design & Docs:* `UI/UX Designer`, `Technical Writer`
    - *Engineering:* `Solutions Architect`, `Frontend Engineer`, `Backend Engineer`, `Mobile Developer`, `Database Engineer`, `AI/ML Engineer`, `Lead Code Reviewer`
    - *QA & Security:* `QA Automation`, `Security Engineer`
    - *Operations:* `DevOps / SRE`
  - Hire custom roles into any department or chat directly with any employee.
- **Pluggable AI Drivers & Multi-Model Routing**
  - **OpenAI-Compatible API / FreeLLMAPI Router:** Connect to local FreeLLMAPI (`http://127.0.0.1:31415/v1`), OpenAI, OpenRouter, or Ollama. Fetch connected models directly in Settings and route tasks across `Fast` (QA/Chat), `Balanced` (PM/Review), and `Powerful` (Coding) tiers with automatic fallback.
  - **Local Coding CLI:** Execute local coding CLIs (e.g. `claude`, `gemini`, `codex`, or custom command templates) with live streamed output.
  - **Demo Mode:** Safe interactive simulation out of the box when no API key or CLI is configured.
- **Sandboxed Real File-Editing & Test Runner**
  - Multi-turn agentic loop with safe, workspace-confined tools: `list_files`, `search_text`, `read_file`, `write_file`, `edit_file`, and `run_tests`.
  - Blocks path traversal, `.git`/`.worktrees` access, `.env` secrets, and writes to `vendor/` or `node_modules/`.
- **Isolated Git Worktrees & Approve/Merge Gate**
  - Each task runs in its own git worktree branch (with automatic `vendor`/`node_modules` linking and Laravel `storage/framework/*` bootstrapping).
  - Multi-task briefs chain passing branches, auto-commit verified work, display unified `git diff` + test output, and let you **Approve & Merge**, **Approve Only**, or **Request Changes**.
- **Human-in-the-Loop (HITL) & Real-Time Sync**
  - Persisted SQLite WAL state (`projects`, `agents`, `office_tasks`, `messages`, `escalations`, `settings`).
  - Live FastAPI WebSocket (`WS /ws`) streaming agent movement, terminal logs, Kanban updates, and alerts.

## Architecture

```text
├── backend/
│   ├── api/main.py                  # FastAPI REST + WebSocket server (/ws, /office/*)
│   ├── db.py                        # Thread-safe SQLite WAL connection & locking
│   ├── engine/
│   │   ├── config_loader.py         # Department YAML preset loader
│   │   ├── hitl.py                  # Human-in-the-loop escalation payloads
│   │   ├── router.py                # Tiered budget/token tracker
│   │   ├── state_machine.py         # Atomic task state transitions & retry edges
│   │   └── store.py                 # OfficeStore schema, 15-role seed & secret masking
│   └── executor/
│       ├── drivers.py               # OpenAICompatDriver (multi-turn), CLIDriver, DemoDriver
│       ├── orchestrator.py          # Planning, worktrees, commits, merge & WS broadcasts
│       ├── runner.py                # Legacy sandboxed worktree QA runner
│       └── workspace_tools.py       # Sandboxed file editing & test runner tools
├── frontend/
│   └── src/
│       ├── office/
│       │   ├── map.ts               # Room layout, waypoints & short role labels
│       │   ├── OfficeView.tsx       # 2D office shell
│       │   └── gather/              # Gather-style 2D renderer, BFS pathfinding & HUD
│       ├── components/              # TopBar, SideDrawer, Modals, KanbanBoard, HitlInbox
│       └── lib/                     # Typed REST client & auto-reconnecting WS hook
├── scripts/demo_pipeline.py         # End-to-end throwaway orchestration demo
├── tests/                           # Pytest suite (API, WS, tools, security, orchestration)
├── start_office.bat                 # Windows one-click launcher
└── start_office.ps1                 # PowerShell launcher
```

## Quick Start

### Prerequisites
- Python 3.10+ (tested on Python 3.13)
- Node.js 18+ & npm
- Git

### 1. Install Dependencies
```bash
pip install -r requirements.txt
cd frontend
npm install
cd ..
```

### 2. Run the Office
**One-click (Windows):** Double-click `start_office.bat`.

**Manual:**
```bash
# Terminal 1 — Backend API (port 8000)
python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend UI (port 5173)
cd frontend
npm run dev -- --port 5173
```
Open `http://localhost:5173`.

### 3. Configure AI Models (Optional)
Click **`⚡ FreeLLMAPI / Settings`** in the top bar (or paste your key inside **`+ Give Work`**) to connect an OpenAI-compatible router such as FreeLLMAPI (`http://127.0.0.1:31415/v1`), OpenAI, or OpenRouter, and click **Fetch Models**.

## Verification & Tests

```bash
# Backend test suite
cd backend && python -m pytest -v

# Frontend TypeScript check & production build
cd frontend && npm run build

# Throwaway end-to-end demo pipeline
python scripts/demo_pipeline.py
```

## License

Private/Personal project by **Sarwar Digital** (MIT-style open sharing).
