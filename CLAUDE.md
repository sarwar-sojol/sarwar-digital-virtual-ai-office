# CLAUDE.md — Sarwar Digital: Virtual AI Office

This file is the complete handover and engineering guide for continuing work on **Sarwar Digital — Virtual AI Office** using **Claude Code** (including running Claude Code through your local **FreeLLMAPI** router).

---

## 1. Project Identity & Hard Rules

- **Company / Platform:** **Sarwar Digital — Virtual AI Office**
  - Path: `D:\Virtual AI Office`
  - Public GitHub repo: `https://github.com/sarwar-sojol/sarwar-digital-virtual-ai-office` (`main`)
- **Separate Customer Product:** **All In One Rangpur ERP** (Laravel 10)
  - Path: `c:\laragon\www\allinone-rangpur-erp`
  - Registered inside the live Virtual AI Office as project `proj-dca2bec3`.
- **Strict Separation Rule:** Keep Virtual AI Office and All In One Rangpur ERP completely decoupled. Never hardcode ERP branding into Virtual AI Office UI chrome, and never auto-merge or push to `allinone-rangpur-erp`'s `main` branch without Sojol's explicit approval.
- **Founder / CEO Name:** Always **`Sojol`** (never `Sajal` or generic `Boss`).
- **AI Employee Naming:** All **15** AI employees are strictly named by their **Role** (`name == role`, no human first names).
- **2D Only (No 3D):** The UI uses a **Gather.town-style 2D** pixel-art office. 3D (`three`, `@types/three`, `scene3d.ts`, `OfficeCanvas.tsx`) was intentionally removed at Sojol's request — do **not** re-add 3D.
- **Communication Language:** Sojol prefers concise **Bengali** responses with natural English technical terms.

---

## 2. Architecture & File Map

### Backend (`FastAPI` + SQLite WAL + WebSocket `/ws`)
- `backend/db.py` — Thread-safe SQLite WAL connection with `get_db_lock(conn)` (`RLock`) and `PRAGMA busy_timeout=5000`.
- `backend/engine/state_machine.py` — Task state transitions (`backlog` -> `assigned` -> `in_progress` -> `in_review` -> `testing` -> `done`, plus `blocked` / `needs_human` retries).
- `backend/engine/store.py` — `OfficeStore` managing `projects`, `agents`, `office_tasks`, `messages`, `escalations`, `settings`; seeds the 15 role-named AI employees and masks `api_key` (`••••` + last 4 chars).
- `backend/engine/router.py` — `LLMRouter` tier rate tracker (`fast`, `balanced`, `powerful`).
- `backend/executor/workspace_tools.py` — Sandboxed `WorkspaceToolset` (`list_files`, `search_text`, `read_file`, `write_file`, `edit_file`, `run_tests`), OpenAI function-calling schemas (`get_openai_tools`), native `tool_calls` ID extraction, `build_repo_primer()`, and `check_syntax()` (`php -l`, Python `py_compile`, JSON validation).
- `backend/executor/drivers.py` — `OpenAICompatDriver` (FreeLLMAPI / OpenAI-compatible routing, native tool calling + automatic JSON-prompt fallback, context compaction, model fallback, `probe_openai_models()`), `CLIDriver`, `DemoDriver`.
- `backend/executor/orchestrator.py` — Async `OfficeOrchestrator` with per-project FIFO lock, live settings reload per attempt, isolated git worktrees (`.worktrees/<task_id>` excluded via `.git/info/exclude`), Windows directory junctions for `vendor`/`node_modules`, safe `_detach_worktree_links()`, `cancel_task()`, `recover_orphaned_runs()`, `merge_task_branch()`, HITL escalation & `resume_task()`.
- `backend/api/main.py` — FastAPI REST + `WS /ws` (Origin allowlist), `lifespan` startup orphan recovery (preserves lazy-DB guarantee when no `state.db` exists), `/office/*` endpoints including `POST /office/drivers/models`, `POST /office/drivers/test-models`, `POST /office/tasks/{id}/cancel`, `POST /office/tasks/{id}/approve`, `POST /office/tasks/{id}/resume`, `POST /office/tasks/{id}/request-changes`.

### Frontend (`React` + `Vite` + `Tailwind CSS`)
- `frontend/src/App.tsx` — Main layout, live **Active Work Ticker** bar below `TopBar`, collapsible right drawer (`]` hotkey, `localStorage['vo.drawerOpen']`), toast notifications.
- `frontend/src/components/TopBar.tsx` — Brand header (`Sarwar Digital`, `CEO: Sojol`), project selector, mode badge, scaled `total_tokens` counter, action buttons.
- `frontend/src/components/SideDrawer.tsx` — 4 tabs: **`Inspector`**, **`Board`** (live logs, `Stop` on running cards, `Retry` on paused cards), **`Chat`**, **`Diff`** (git diff viewer, `■ Stop Task`, `✓ Approve & Merge`, `Approve Only`, inline `Request Changes`).
- `frontend/src/components/Modals.tsx` — `GiveWorkModal` (with Quick ERP Sprint presets), `HireAgentModal`, `SettingsModal` (with `Fetch Models` and **`Test & Auto-Pick`** button).
- `frontend/src/lib/officeApi.ts` & `useOfficeSocket.ts` — REST client and live WebSocket state hook.
- `frontend/src/office/OfficeView.tsx` & `frontend/src/office/gather/{mapData.ts,draw.ts,GatherOffice.tsx}` — Bright 2D Gather.town-style virtual office canvas.

### Launchers & Tests
- `start_office.bat` / `start_office.ps1` — Windows launchers (use `npm.cmd`).
- `tests/api/test_office_v2.py` — Full backend API/orchestrator/toolset test suite.
- `README.md` — Public repository documentation.

---

## 3. Recently Completed P0 + P1 + P2 Optimizations

**P0 — Code Quality & Reliability**
- Native OpenAI `tools` function-calling with automatic retry fallback to JSON prompt mode on HTTP `400`/`422`.
- Raised coding tool loop limit (`max_steps = 30`), added 60% step nudge when no files have been modified, and added mandatory pre-finish syntax gate (`php -l`, Python, JSON).
- Per-project FIFO `asyncio.Lock` queue in `OfficeOrchestrator` so multiple briefs never collide on the same agent.
- Live `store.get_settings()` reload before every task attempt so model switches take effect immediately.

**P1 — Speed, Token Efficiency & Recovery**
- Automatic `build_repo_primer()` prepended to `plan` and `code` prompts (stack, top files, first 65 lines of `routes/web.php`).
- `_compact_messages()` compresses older bulky tool outputs while keeping the initial prompt and latest 6 messages intact.
- Scaled token accounting (`tokens / 1000.0` against `budget_cap`, exact `total_tokens` displayed in UI).
- Startup `recover_orphaned_runs()` in FastAPI `lifespan` converts interrupted tasks to `needs_human` and resets stuck agents to `idle`.
- Added `POST /office/tasks/{id}/cancel` and `POST /office/drivers/test-models`.

**P2 — UI Visibility & Controls**
- Live **Active Work Ticker** bar right below `TopBar`.
- Inline latest log line + **`Stop`** / **`Retry`** buttons on `Board` cards and **`■ Stop Task`** in `Diff`.
- **`Test & Auto-Pick`** button in `SettingsModal` to probe live models and auto-fill tiers.

---

## 4. Windows Environment & Verification Commands

- **Python:** `C:\laragon\bin\python\python-3.13\python.exe`
- **PHP (ERP tests):** `C:\laragon\bin\php\php-8.3.38-Win32-vs16-x64\php.exe`
- **Node/npm:** Always use **`npm.cmd`** (PowerShell ExecutionPolicy blocks `npm.ps1`).
- **Start Backend (port 8000):**
  ```powershell
  Set-Location 'D:\Virtual AI Office'
  & 'C:\laragon\bin\python\python-3.13\python.exe' -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
  ```
- **Start Frontend (port 5173):**
  ```powershell
  Set-Location 'D:\Virtual AI Office\frontend'
  npm.cmd run dev -- --port 5173
  ```
- **Run Backend Tests (CRITICAL: back up & restore `backend\state.db`):**
  > `test_import_and_default_app_create_no_state_db` expects no `backend/state.db` while running pytest. Stop uvicorn first, move `backend\state.db` aside, run pytest, and restore it in `finally` so Sojol's saved FreeLLMAPI key and project are never lost.
  ```powershell
  $db = 'D:\Virtual AI Office\backend\state.db'
  $bak = 'D:\Virtual AI Office\backend\state.db.bak'
  if (Test-Path $db) { Move-Item $db $bak -Force }
  try {
    Set-Location 'D:\Virtual AI Office'
    & 'C:\laragon\bin\python\python-3.13\python.exe' -m pytest -q
  } finally {
    if (Test-Path $bak) { Move-Item $bak $db -Force }
  }
  ```
  Last verified result: **`87 passed, 1 warning`**.
- **Build Frontend:**
  ```powershell
  Set-Location 'D:\Virtual AI Office\frontend'
  npm.cmd run build
  ```
  Last verified result: **`EXIT 0`** (`dist/assets/index-BnrbC08Y.js 231.23 kB`).

---

## 5. FreeLLMAPI Integration (Office + Claude Code)

- **Local Router Base URL:** `http://127.0.0.1:31415/v1` (API key is saved inside `backend/state.db`; **never** commit or hardcode the real key in git or markdown files).
- **Verified Working Models (from live probe):**
  - Coding / Default (`api_model_powerful` & `api_model`): **`claude-sonnet-4-5`**
  - Planning & Review (`api_model_balanced`): **`gpt-4.1-mini`**
  - Fast Chat / QA (`api_model_fast`): **`deepseek-v4-flash`**
  - *(Avoided: `gpt-4.1` returned 429; `qwen3-coder` / `qwen3-coder-plus` / `gemini-2.5-flash` returned 400; `deepseek-v4-pro` returned 502.)*
- **Running Claude Code with FreeLLMAPI in PowerShell:**
  ```powershell
  Set-Location 'D:\Virtual AI Office'
  $env:ANTHROPIC_BASE_URL = 'http://127.0.0.1:31415'
  $env:ANTHROPIC_AUTH_TOKEN = '<YOUR_FREELMAPI_KEY>'
  $env:ANTHROPIC_MODEL = 'claude-sonnet-4-5'
  claude
  ```

---

## 6. Current Clean State

- `backend/state.db` is freshly reset for incremental development:
  - `projects`: **1** (`All In One Rangpur ERP`, `proj-dca2bec3`)
  - `agents`: **15** (all `idle`, `Ready`)
  - `office_tasks`: **0**, `tasks`: **0**, `messages`: **0**, `escalations`: **0**, `total_tokens`: **0**
  - `settings`: FreeLLMAPI URL, saved key (masked), and verified models intact.
- `c:\laragon\www\allinone-rangpur-erp` is clean on `main` (all old `.worktrees` folders and `task-*` branches removed; `vendor/` intact).
- Latest P0+P1+P2 changes in `D:\Virtual AI Office` are **live and tested** locally, ready to be committed/pushed to GitHub when Sojol approves.

---

## 7. Next Steps (Incremental)

1. Review `git status` and commit/push the P0+P1+P2 optimizations (and this `CLAUDE.md`) to `sarwar-sojol/sarwar-digital-virtual-ai-office` if Sojol wants them saved on GitHub.
2. Start with **small, focused single-feature tasks** in the Virtual AI Office (one brief at a time) and verify live tool calls, syntax checks, git diff, and `✓ Approve & Merge`.
3. Continue improving agent prompting, error handling, or UI polish based on real run logs.

---

## Ready-to-Paste Prompt for Claude Code

> Read `CLAUDE.md` in `D:\Virtual AI Office` first. This is **Sarwar Digital — Virtual AI Office** (separate from **All In One Rangpur ERP** at `c:\laragon\www\allinone-rangpur-erp`). Respect all rules (my name is `Sojol`, employees use strictly role names, 2D only — no 3D, never touch/commit API keys, always back up & restore `backend\state.db` when running pytest, use `npm.cmd`). Respond concisely in Bengali with English technical terms. Tell me you understand the current state and ask which small task we should tackle first.
