# Role-Based Parallel Execution Design

## Intent & The Why

Currently, the `OfficeOrchestrator._run_brief_locked` executes all tasks **sequentially** (`for task in created_tasks`) in orchestrator.py:646. Each task runs through the full coder → reviewer → QA pipeline before the next task begins. This creates a severe bottleneck when a brief contains 3+ engineering tasks — the second and third tasks must wait for the first to fully complete, even though they operate on different files, use different agents (e.g., Backend vs Frontend), and have no interdependencies.

The intent is to enable **role-based parallel execution**: tasks assigned to **different AI employee roles** can execute concurrently in their own isolated git worktrees, while tasks of the **same role** continue to execute sequentially (one agent-one-task, as designed). This improves overall throughput without sacrificing the agent-state consistency or merge safety that the existing system provides.

## Goals

- **Throughput improvement**: Multiple tasks of different roles (e.g., Backend + Frontend) execute in parallel, reducing total pipeline time from O(N) to O(parallel_chains + N/same_role).
- **Agent state isolation**: Each agent maintains exactly one active `state`/`room` at a time — parallel execution only occurs across distinct roles, never across the same role.
- **Merge-safe**: Each task produces its own `task-<tid>` branch. Passing branches feed a merge queue (ordered by role and priority) rather than raw sequential chaining. Conflict resolution rebase-then-retry instead of failing the whole pipeline.
- **Backward compatible**: Sequential behavior is preserved for single-task briefs, same-role tasks, and existing deployment pipelines.

## Non-Goals

- Full unconstrained parallelism (same-role tasks still run sequentially).
- Eliminating the merge/QA review gates — those remain per-task and unchanged.
- Removing the per-agent home-room assignment — agents still move to their department desks.

## Constraints

- Python 3.10+ async backend (FastAPI).
- React + Vite + Tailwind frontend.
- Local SQLite database with WAL mode.
- Git worktree isolation per task.
- No modifications to agent system prompts or role definitions.
- Must not break existing HITL escalation, cost tracking, or WebSocket broadcasting.

## Approaches Considered

| Approach | Description | Trade-offs |
|---|---|---|
| **A. Role-based parallel (SELECTED)** | Group tasks by role. Execute all Backend tasks sequentially, all Frontend tasks sequentially, but Backend ∥ Frontend in parallel. Merge queue orders branches: Backend first (by priority), then Frontend. Conflict: rebase branch onto current `main` + retry. | Best throughput gain (2–3× for mixed teams). Minimal state changes. Merge conflicts are isolated per-role. |
| **B. Full parallel (all tasks)** | All tasks from a brief run simultaneously, each with its own agent, worktree, and reviewer/QA. | Maximum theoretical speed, but: agent-state clashes (two tasks same room), merge explosion (N branches merge at once), reviewer/QA bottleneck, higher cost. High risk of breaking existing workflows. |
| **C. Parallel coding + sequential review** | All tasks code in parallel, but review/QA runs one-at-a-time. | Coding gains, but review becomes the bottleneck; review agent state still serializes; less overall gain than A. |

## Selected Approach: Role-Based Parallel (A)

### High-Level Flow

When `_run_brief_locked` creates `N` tasks from the PM plan:

1. **Group by role**: Tasks are grouped by their `role` field (`Backend`, `Frontend`, `Docs`, etc.).
2. **Parallel groups**: For each unique role group, execute tasks **sequentially** (one agent, one task at a time — unchanged from today).
3. **Cross-role parallel**: Across different role groups, execute **concurrently**. Each role group gets its own git worktree branch; branches of different roles do not block each other.
4. **Merge queue**: After each task finishes (coder → review → QA → done), its branch enters a **merge queue** ordered by:
   - Role priority order (configurable: Backend → Frontend → Docs → ...)
   - Within a role, by task priority and creation order
   - A branch can only merge when:
     - Its direct predecessor (same role, previous task) has successfully merged, **or**
     - It is the first task of its role in this brief (predecessor = `main`)
5. **Conflict handling**: If a merge conflict is detected:
   - Auto-rebase the branch onto the latest `main` (or the merged predecessor)
   - Retry merge up to 2 times
   - If still failing → transition task to `needs_human` with escalation note

### Detailed Changes

#### 1. `_run_brief_locked` (orchestrator.py)

Replace the simple `for task in created_tasks:` loop with:

```python
# Group tasks by role
role_groups: dict[str, list[dict]] = {}
for task in created_tasks:
    role = task.get("assignee_agent_role") or "Backend"
    role_groups.setdefault(role, []).append(task)

# Execute each role group in parallel (asyncio.gather)
# Within each group, tasks run sequentially as before
# Across groups, they run truly in parallel

async def _execute_role_group(role: str, tasks: list[dict]) -> list[dict]:
    results = []
    last_passed_branch: Optional[str] = None
    for task in tasks:
        res_task = await self._execute_single_task(
            project=project,
            task=task,
            requirement=requirement,
            driver_mode=driver_mode,
            settings=settings,
            reviewer=reviewer,
            qa=qa,
            base_ref=last_passed_branch,
        )
        results.append(res_task)
        if res_task.get("status") == "done" and res_task.get("branch_name"):
            repo_path = (project.get("repo_path") or "").strip()
            if repo_path and _is_git_repo(repo_path):
                chk = _git_cmd(repo_path, "rev-parse", "--verify", res_task["branch_name"])
                if chk.returncode == 0:
                    last_passed_branch = res_task["branch_name"]
    return results

# Run all role groups in parallel
if len(role_groups) > 1:
    group_tasks = [
        _execute_role_group(role, tasks)
        for role, tasks in role_groups.items()
    ]
    group_results = await asyncio.gather(*group_tasks)
    # Flatten results preserving original task order
    flat_results: list[dict] = []
    for role in role_groups:
        flat_results.extend(group_results[list(role_groups).index(role)])
else:
    flat_results = await _execute_role_group(
        list(role_groups.keys())[0],
        list(role_groups.values())[0],
    )
```

#### 2. Merge Queue (new function or integrated into `_execute_single_task`)

Each task's `_execute_single_task` returns `{"status": "done", "branch_name": "task-<tid>"}`. After each task, instead of immediately starting the next task in the same role, we check the merge queue:

- The merge queue maintains per-role state: `last_merged_branch[role]` = the git branch most recently merged for this role.
- A newly-done task's branch can merge when:
  - `last_merged_branch[role]` is `None` (first task of this role → merge into `main`), **or**
  - The branch can fast-forward or three-way merge from `last_merged_branch[role]` without conflicts
- If merge fails after retries, transition task to `needs_human` and persist escalation.

The merge logic can live in a new `_try_merge_branch` method on `OfficeOrchestrator`, or be integrated into the existing `merge_task_branch` flow.

#### 3. Agent State Management

- Each agent's `_set_agent(state="coding", ...)` is per-task — no change needed since each role group has its own agent (or re-uses the same agent for sequential tasks within the role).
- The `home_room` assignment ensures the agent moves to the correct department desk. Since tasks within a role run sequentially, the agent stays in that room across tasks — no extra logic needed.
- For cross-role parallel: each role's agent is identified by `find_agent_by_role(role)`. If two roles share an agent (unlikely in default config), the system still works because tasks within a role are sequential.

#### 4. Frontend Updates (minimal)

- The Kanban Board already shows live status per task — no change needed for the initial implementation.
- The Active Work Ticker may show multiple active tasks concurrently (bonus, not required for MVP).
- No new UI components needed for the orchestrator changes.

#### 5. Testing Considerations

- Existing E2E test `tests/api/test_office_v2.py` continues to pass for single-task and same-role multi-task briefs.
- Add a new test scenario: brief with 2+ tasks of different roles (e.g., Backend + Frontend) → verify parallel execution reduces total time vs sequential.
- Merge conflict test: configure a brief where task code intentionally conflicts → verify rebase+retry or `needs_human` escalation.

## Verification Plan

1. **Unit tests**: `_run_brief_locked` with role-grouped tasks → `asyncio.gather` vs sequential timing test.
2. **Integration**: Brief `Add user auth + dashboard` (Backend + Frontend tasks) → measure total time, verify both branches merge successfully into `main`.
3. **Conflict**: Brief with tasks that modify same file → verify `needs_human` escalation instead of infinite retry.
4. **Frontend**: Build passes, SideDrawer/Board displays concurrent task status correctly.

## Builder Notes (for future implementation)

- The `_execute_role_group` helper can be factored out into `planner.py` or kept in `orchestrator.py` — both are acceptable.
- Merge queue per-role state can be stored in `self._project_locks[project_id]` (already a dict of locks) or a new `self._role_merge_state: dict[str, str]` on the orchestrator.
- Use `asyncio.Semaphore(1)` per role group if you want to limit concurrent role groups (default: unlimited, all roles run in parallel).
- The `base_ref` chaining in `_execute_single_task` already handles the "pass branch to next task" logic — for parallel, each role group starts its own chain from `main` (or from the previous role's merged branch, if you want inter-role dependencies).