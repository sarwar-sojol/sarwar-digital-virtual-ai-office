"""Async autonomous orchestrator for Virtual AI Office v2.

Coordinates:
- PM & Architect planning in the Meeting Room
- Task creation and assignment synced with SQLite WAL ``OfficeStore`` + ``StateMachine``
- Isolated git worktree execution (or managed sandbox folder if no git repo)
- Real ``git diff`` capture and optional real test command execution
- Reviewer + QA retry loop up to ``max_retries``
- Persisted HITL escalation (``needs_human``) + Boss notification
- Boss handover summary, Approve / Request Changes, and direct agent chat
- Live WebSocket broadcasting to the 2D Office frontend
- Budget cap enforcement (clean ``needs_human`` escalation when exceeded)
- Worktree cleanup on cancel/failure
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from backend.engine.hitl import HITLEngine
from backend.engine.router import LLMRouter
from backend.engine.store import DEFAULT_AGENTS, OfficeStore
from backend.executor.drivers import build_driver, detect_available_drivers

logger = logging.getLogger(__name__)
_DEFAULT_HOME_ROOMS = {a["id"]: a["room"] for a in DEFAULT_AGENTS}

EventListener = Callable[[dict[str, Any]], Awaitable[None]]

TASK_ID_SAFE_RE = re.compile(r"[^A-Za-z0-9_-]+")

BUDGET_EXCEEDED_MSG = "Budget exceeded"


class BudgetExceeded(Exception):
    """Raised when ``LLMRouter.track_cost`` hits ``budget_cap`` mid-task."""


def _safe_task_id(raw: str) -> str:
    return TASK_ID_SAFE_RE.sub("-", raw).strip("-")[:48] or f"task-{uuid.uuid4().hex[:6]}"


def _is_git_repo(path: str) -> bool:
    if not path or not os.path.isdir(path):
        return False
    res = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=path,
        capture_output=True,
        text=True,
    )
    return res.returncode == 0


def _git_cmd(cwd: str, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=check,
    )


def _is_link_or_junction(path: str) -> bool:
    if os.path.islink(path):
        return True
    is_junc = getattr(os.path, "isjunction", None)
    if callable(is_junc):
        try:
            return bool(is_junc(path))
        except OSError:
            return False
    return False


def _ensure_worktrees_excluded(repo_path: str) -> None:
    """Add `.worktrees/` to `.git/info/exclude` without editing tracked `.gitignore`."""
    try:
        exclude_path = Path(repo_path) / ".git" / "info" / "exclude"
        if not exclude_path.parent.is_dir():
            return
        existing = exclude_path.read_text(encoding="utf-8", errors="ignore") if exclude_path.exists() else ""
        lines = [ln.strip() for ln in existing.splitlines()]
        if ".worktrees/" in lines or ".worktrees" in lines:
            return
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        with exclude_path.open("a", encoding="utf-8") as fh:
            fh.write(f"{prefix}.worktrees/\n")
    except OSError:
        logger.debug("Could not update .git/info/exclude for %s", repo_path)


def _setup_worktree_env(repo_path: str, wt_dir: str) -> None:
    """Link vendor/node_modules into a git worktree and bootstrap Laravel writable dirs."""
    for dirname in ("vendor", "node_modules"):
        src = os.path.join(repo_path, dirname)
        dst = os.path.join(wt_dir, dirname)
        if os.path.isdir(src) and not os.path.exists(dst) and not _is_link_or_junction(dst):
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["cmd", "/c", "mklink", "/J", dst, src],
                        capture_output=True,
                        text=True,
                    )
                else:
                    os.symlink(src, dst, target_is_directory=True)
            except OSError:
                logger.debug("Could not link %s into worktree %s", dirname, wt_dir)

    if os.path.isfile(os.path.join(wt_dir, "artisan")):
        for rel in (
            "storage/framework/cache/data",
            "storage/framework/sessions",
            "storage/framework/testing",
            "storage/framework/views",
            "bootstrap/cache",
        ):
            os.makedirs(os.path.join(wt_dir, rel), exist_ok=True)


def _detach_worktree_links(wt_dir: str) -> None:
    """Remove vendor/node_modules junctions or symlinks WITHOUT deleting target contents."""
    for dirname in ("vendor", "node_modules"):
        p = os.path.join(wt_dir, dirname)
        if _is_link_or_junction(p):
            try:
                if os.name == "nt" and not os.path.islink(p):
                    os.rmdir(p)
                else:
                    os.unlink(p)
            except OSError:
                logger.debug("Could not detach link %s", p)


def _capture_git_diff(worktree_path: str) -> str:
    """Capture both tracked modifications and untracked new file previews."""
    parts: list[str] = []
    diff_res = _git_cmd(worktree_path, "diff")
    if diff_res.returncode == 0 and diff_res.stdout.strip():
        parts.append(diff_res.stdout.strip())
    status_res = _git_cmd(worktree_path, "status", "--porcelain")
    if status_res.returncode == 0:
        for line in status_res.stdout.splitlines():
            if line.startswith("?? "):
                rel = line[3:].strip()
                full = os.path.join(worktree_path, rel)
                if os.path.isfile(full):
                    try:
                        with open(full, "r", encoding="utf-8", errors="replace") as fh:
                            content = fh.read(4000)
                        added = "\n".join(f"+{ln}" for ln in content.splitlines())
                        parts.append(
                            f"diff --git a/{rel} b/{rel}\n"
                            f"new file mode 100644\n"
                            f"--- /dev/null\n"
                            f"+++ b/{rel}\n"
                            f"{added}"
                        )
                    except OSError:
                        pass
    return "\n\n".join(parts)


class OfficeOrchestrator:
    """Runs autonomous multi-agent workflows and broadcasts live office events."""

    def __init__(
        self,
        store: OfficeStore,
        router: Optional[LLMRouter] = None,
        hitl: Optional[HITLEngine] = None,
        sandbox_root: str = "backend/sandboxes",
        demo_step_delay: float = 0.35,
    ):
        self.store = store
        self.router = router or LLMRouter()
        self.hitl = hitl or HITLEngine(state_machine=store.sm)
        self.sandbox_root = sandbox_root
        self.demo_step_delay = demo_step_delay
        self._listeners: list[EventListener] = []
        self._bg_tasks: set[asyncio.Task] = set()
        self._project_locks: dict[str, asyncio.Lock] = {}
        self._running_task_futures: dict[str, asyncio.Task] = {}
        self._cancelled_tasks: set[str] = set()
        self.total_tokens_used: int = 0

    # ------------------------------------------------------------------
    # WebSocket pub/sub
    # ------------------------------------------------------------------

    def subscribe(self, listener: EventListener) -> None:
        self._listeners.append(listener)

    def unsubscribe(self, listener: EventListener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        event = {"type": event_type, "payload": payload}
        dead: list[EventListener] = []
        for listener in list(self._listeners):
            try:
                await listener(event)
            except Exception:
                dead.append(listener)
        for d in dead:
            self.unsubscribe(d)

    def _spawn(self, coro: Awaitable[Any]) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    def _spawn_with_error_reporting(
        self,
        coro: Awaitable[Any],
        *,
        context: str,
        project_id: Optional[str] = None,
    ) -> asyncio.Task:
        async def _runner() -> Any:
            try:
                return await coro
            except Exception as exc:
                logger.exception("%s failed", context)
                err_msg = f"{context} failed: {exc}"
                try:
                    await self.broadcast(
                        "system_error",
                        {"message": err_msg, "project_id": project_id},
                    )
                    await self._post_message(
                        from_agent="System",
                        to_agent="team",
                        msg_type="error",
                        content=err_msg,
                        project_id=project_id,
                    )
                except Exception:
                    logger.exception("Failed to broadcast background error")
                return None

        return self._spawn(_runner())

    def _home_room_for_agent(self, agent: Optional[dict[str, Any]]) -> str:
        if not agent:
            return "engineering"
        if agent["id"] in _DEFAULT_HOME_ROOMS:
            return _DEFAULT_HOME_ROOMS[agent["id"]]
        room = agent.get("room") or "engineering"
        return "engineering" if room == "boss_desk" else room

    # ------------------------------------------------------------------
    # Snapshot & helpers
    # ------------------------------------------------------------------

    def get_snapshot(self) -> dict[str, Any]:
        settings = self.store.get_settings()
        return {
            "projects": self.store.list_projects(),
            "agents": self.store.list_agents(),
            "tasks": self.store.list_office_tasks(),
            "messages": self.store.list_messages(limit=120),
            "escalations": self.store.list_escalations(),
            "settings": self.store.mask_settings(settings),
            "drivers": detect_available_drivers(settings),
            "cost": {
                "total_spent": self.router.total_spent,
                "remaining_budget": self.router.get_remaining_budget(),
                "total_tokens": self.total_tokens_used,
            },
        }

    async def _set_agent(
        self,
        agent_id: str,
        *,
        state: str,
        status_text: str,
        room: Optional[str] = None,
        current_task_id: Optional[str] = None,
    ) -> None:
        fields: dict[str, Any] = {
            "state": state,
            "status_text": status_text,
            "current_task_id": current_task_id,
        }
        if room is not None:
            fields["room"] = room
        updated = self.store.update_agent(agent_id, **fields)
        if updated:
            await self.broadcast("agent_updated", updated)

    async def _post_message(
        self,
        from_agent: str,
        content: str,
        to_agent: str = "team",
        msg_type: str = "chat",
        project_id: Optional[str] = None,
        task_id: Optional[str] = None,
    ) -> dict[str, Any]:
        msg = self.store.add_message(
            from_agent=from_agent,
            to_agent=to_agent,
            msg_type=msg_type,
            content=content,
            project_id=project_id,
            task_id=task_id,
        )
        await self.broadcast("message_posted", msg)
        return msg

    async def _log(self, task_id: str, agent_id: str, line: str) -> None:
        self.store.append_task_log(task_id, line)
        await self.broadcast(
            "agent_log",
            {"task_id": task_id, "agent_id": agent_id, "line": line},
        )

    def _charge_tokens(self, tokens: int, tier: str = "balanced") -> None:
        if tokens <= 0:
            return
        self.total_tokens_used += max(0, int(tokens))
        try:
            # Scale raw tokens to per-1k units so budget_cap=1000 represents ~1M fast-equiv tokens
            self.router.track_cost(round(tokens / 1000.0, 4), tier=tier)
        except Exception as exc:
            if BUDGET_EXCEEDED_MSG in str(exc):
                raise BudgetExceeded(str(exc)) from exc
            logger.exception("Failed to charge tokens for tier=%s", tier)
            # Keep office alive for non-budget errors; UI shows remaining=0.
            pass

    def _prepare_workspace(
        self,
        project: dict[str, Any],
        task_id: str,
        base_ref: Optional[str] = None,
    ) -> tuple[str, bool]:
        """Return ``(workspace_path, is_worktree)`` for a task."""
        repo_path = (project.get("repo_path") or "").strip()
        if repo_path and _is_git_repo(repo_path):
            _ensure_worktrees_excluded(repo_path)
            wt_dir = os.path.join(repo_path, ".worktrees", task_id)
            os.makedirs(os.path.dirname(wt_dir), exist_ok=True)
            branch = f"task-{task_id}"
            args = ["worktree", "add", "-q", "-B", branch, wt_dir]
            if base_ref:
                args.append(base_ref)
            res = _git_cmd(repo_path, *args)
            if res.returncode == 0:
                _setup_worktree_env(repo_path, wt_dir)
                return wt_dir, True
        # Fallback: managed local sandbox directory (works without any git repo).
        fallback = os.path.join(self.sandbox_root, project["id"], task_id)
        os.makedirs(fallback, exist_ok=True)
        return os.path.abspath(fallback), False

    def _commit_worktree_changes(self, wt_dir: str, task_id: str, title: str) -> tuple[bool, str]:
        """Commit worktree changes cleanly without staging vendor/node_modules links."""
        _git_cmd(wt_dir, "add", "-A")
        _git_cmd(wt_dir, "reset", "-q", "--", "vendor", "node_modules")
        status_res = _git_cmd(wt_dir, "status", "--porcelain")
        if status_res.returncode != 0 or not status_res.stdout.strip():
            return False, ""
        commit_msg = f"feat({task_id}): {title[:64]}"
        commit_res = _git_cmd(
            wt_dir,
            "-c",
            "user.name=Sarwar Digital AI",
            "-c",
            "user.email=ai@sarwardigital.local",
            "commit",
            "-q",
            "-m",
            commit_msg,
        )
        if commit_res.returncode != 0:
            return False, ""
        show_res = _git_cmd(wt_dir, "show", "--stat", "--patch", "--format=", "HEAD")
        diff_text = show_res.stdout.strip() if show_res.returncode == 0 else ""
        return True, diff_text

    def _parse_plan_tasks(self, output: str, requirement: str, data: Optional[dict]) -> list[dict]:
        if data and isinstance(data.get("tasks"), list) and data["tasks"]:
            return data["tasks"]

        # 1. Try fenced ```json ... ``` or ``` ... ``` blocks first.
        for fence_match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", output, re.IGNORECASE):
            block = fence_match.group(1).strip()
            try:
                parsed = json.loads(block)
                if isinstance(parsed, dict) and isinstance(parsed.get("tasks"), list) and parsed["tasks"]:
                    return parsed["tasks"]
            except json.JSONDecodeError:
                pass

        # 2. Scan with JSONDecoder.raw_decode across '{' positions so prose braces don't break parsing.
        decoder = json.JSONDecoder()
        idx = 0
        while idx < len(output):
            brace = output.find("{", idx)
            if brace == -1:
                break
            try:
                parsed, end_idx = decoder.raw_decode(output, brace)
                if isinstance(parsed, dict) and isinstance(parsed.get("tasks"), list) and parsed["tasks"]:
                    return parsed["tasks"]
                idx = max(brace + 1, end_idx)
            except json.JSONDecodeError:
                idx = brace + 1

        # 3. Fallback: split requirement into clean, non-overlapping tasks.
        req = (requirement or "").strip()
        if not req:
            return [
                {
                    "title": "Implement requirement",
                    "description": "",
                    "role": "Backend",
                    "priority": "medium",
                }
            ]

        sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", req) if s.strip()]
        if len(sentences) >= 3:
            n = 3
        elif len(sentences) == 2:
            n = 2
        else:
            n = 1

        fallback_tasks: list[dict] = []
        chunk_size = max(1, math.ceil(len(sentences) / n)) if sentences else 1
        for i in range(n):
            start = i * chunk_size
            chunk = sentences[start : start + chunk_size] if sentences else []
            text = " ".join(chunk).strip() or req
            title = text[:60] + ("..." if len(text) > 60 else "")
            fallback_tasks.append(
                {
                    "title": title,
                    "description": text,
                    "role": "Backend",
                    "priority": "high" if i == 0 else "medium",
                }
            )
        return fallback_tasks

    async def _run_test_command(
        self,
        test_command: str,
        cwd: str,
        task_id: str,
        qa_id: str,
    ) -> tuple[bool, str]:
        await self._log(task_id, qa_id, f"$ {test_command}")
        proc = None
        try:
            proc = await asyncio.create_subprocess_shell(
                test_command,
                cwd=cwd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            out_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=180)
            out = out_bytes.decode("utf-8", errors="replace").strip()
            for line in out.splitlines()[-20:]:
                await self._log(task_id, qa_id, line)
            return proc.returncode == 0, out
        except Exception as exc:
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
            err = f"Test command failed: {exc}"
            await self._log(task_id, qa_id, err)
            return False, err

    def cleanup_task_worktree(self, task: dict[str, Any]) -> bool:
        """Remove ``<repo>/.worktrees/<task_id>`` after containment check while preserving branch."""
        project_id = task.get("project_id")
        if not project_id:
            return False
        project = self.store.get_project(project_id)
        if not project:
            return False
        repo_path = (project.get("repo_path") or "").strip()
        if not repo_path or not _is_git_repo(repo_path):
            return False
        tid = str(task.get("task_id") or "").strip()
        if not tid:
            return False
        worktrees_root = (Path(repo_path).resolve() / ".worktrees").resolve()
        wt_path = (worktrees_root / tid).resolve()
        if wt_path.parent != worktrees_root or not wt_path.is_relative_to(worktrees_root):
            return False
        if not wt_path.exists():
            return False
        _detach_worktree_links(str(wt_path))
        res = _git_cmd(repo_path, "worktree", "remove", "--force", str(wt_path))
        return res.returncode == 0

    def merge_task_branch(self, task_id: str) -> dict[str, Any]:
        """Clean up worktree and merge the task branch into the repo's current branch.

        On merge conflict, rebases the task branch onto the current branch and
        retries the merge up to 2 times before escalating to needs_human.
        """
        task = self.store.get_task(task_id)
        if not task:
            raise ValueError(f"Task {task_id} not found")
        project_id = task.get("project_id")
        if not project_id:
            raise ValueError(f"Task {task_id} has no associated project")
        project = self.store.get_project(project_id)
        if not project:
            raise ValueError(f"Project {project_id} not found")
        repo_path = (project.get("repo_path") or "").strip()
        if not repo_path or not _is_git_repo(repo_path):
            raise ValueError("Project repo_path is not a valid git repository.")
        branch = (task.get("branch_name") or f"task-{task_id}").strip()
        self.cleanup_task_worktree(task)
        check = _git_cmd(repo_path, "rev-parse", "--verify", branch)
        if check.returncode != 0:
            raise ValueError(f"Branch '{branch}' does not exist in {repo_path}.")

        last_detail = ""
        for attempt in range(3):
            _git_cmd(repo_path, "merge", "--abort")
            res = _git_cmd(repo_path, "merge", "--no-edit", branch)
            if res.returncode == 0:
                return {"merged": True, "branch": branch}
            last_detail = (res.stderr or res.stdout).strip() or "Merge conflict detected."
            if attempt == 2:
                break
            # Rebase task branch onto current branch and retry
            _git_cmd(repo_path, "merge", "--abort")
            cur_branch = (_git_cmd(repo_path, "branch", "--show-current").stdout.strip()) or "main"
            rb = None
            if _git_cmd(repo_path, "checkout", "-q", branch).returncode == 0:
                rb = _git_cmd(repo_path, "rebase", cur_branch)
                if rb.returncode != 0:
                    _git_cmd(repo_path, "rebase", "--abort")
                _git_cmd(repo_path, "checkout", "-q", cur_branch)
            if rb is None or rb.returncode != 0:
                break

        raise ValueError(f"Merge failed for '{branch}' after 3 attempts: {last_detail}")

    # ------------------------------------------------------------------
    # Public workflows
    # ------------------------------------------------------------------

    def submit_brief_async(self, project_id: str, requirement: str) -> asyncio.Task:
        return self._spawn_with_error_reporting(
            self.run_brief(project_id, requirement),
            context=f"Brief execution for project {project_id}",
            project_id=project_id,
        )

    async def run_brief(self, project_id: str, requirement: str) -> list[dict[str, Any]]:
        """Decompose Sojol's requirement and run all tasks autonomously (FIFO per project)."""
        project = self.store.get_project(project_id)
        if not project:
            raise ValueError(f"Project {project_id} does not exist")

        lock = self._project_locks.setdefault(project_id, asyncio.Lock())
        if lock.locked():
            await self._post_message(
                from_agent="System",
                to_agent="team",
                msg_type="plan",
                content=f"Queued new brief for project {project['name']} (waiting for active sprint to finish).",
                project_id=project_id,
            )

        async with lock:
            return await self._run_brief_locked(project_id, requirement)

    async def _run_brief_locked(self, project_id: str, requirement: str) -> list[dict[str, Any]]:
        project = self.store.get_project(project_id)
        if not project:
            raise ValueError(f"Project {project_id} does not exist")
        settings = self.store.get_settings()
        driver_mode = project.get("driver_mode") or settings.get("default_driver", "demo")
        max_retries = max(1, int(settings.get("max_retries", "3") or "3"))

        pm = self.store.find_agent_by_role("PM")
        ba = self.store.find_agent_by_role("BA")
        sm_agent = self.store.find_agent_by_role("SM")
        arch = self.store.find_agent_by_role("Architect")
        reviewer = self.store.find_agent_by_role("Reviewer")
        qa = self.store.find_agent_by_role("QA")

        await self._post_message(
            from_agent="Sojol",
            to_agent=pm["name"] if pm else "Product Manager",
            msg_type="brief",
            content=requirement,
            project_id=project_id,
        )

        # 1. Planning huddle in War & Meeting Room
        if pm:
            await self._set_agent(
                pm["id"],
                state="meeting",
                status_text="Planning requirement...",
                room="meeting_room",
            )
        for buddy, msg in (
            (ba, "Clarifying acceptance criteria..."),
            (sm_agent, "Preparing sprint board..."),
            (arch, "Reviewing architecture..."),
        ):
            if buddy and (not pm or buddy["id"] != pm["id"]):
                await self._set_agent(
                    buddy["id"],
                    state="meeting",
                    status_text=msg,
                    room="meeting_room",
                )

        pm_driver = build_driver(driver_mode, settings, pm, step_delay=self.demo_step_delay)
        plan_prompt = (
            f"Decompose this software requirement into 1-3 concrete engineering tasks.\n"
            f"Return JSON with key `tasks`: list of {{title, description, role, priority}}.\n\n"
            f"Requirement: {requirement}"
        )
        plan_res = await pm_driver.run(
            plan_prompt,
            cwd=project.get("repo_path") or os.getcwd(),
            system_prompt=pm["system_prompt"] if pm else "",
            on_log=lambda line: self.broadcast(
                "agent_log",
                {"task_id": "planning", "agent_id": pm["id"] if pm else "pm", "line": line},
            ),
            stage="plan",
            requirement=requirement,
            agent_name=pm["name"] if pm else "PM",
            agent_role=pm["role"] if pm else "PM",
        )
        self._charge_tokens(plan_res.tokens_used, tier="balanced")

        raw_tasks = self._parse_plan_tasks(plan_res.output, requirement, plan_res.data)
        run_tag = uuid.uuid4().hex[:4]
        created_tasks: list[dict[str, Any]] = []

        for idx, spec in enumerate(raw_tasks, start=1):
            role = str(spec.get("role") or "Backend")
            assignee = self.store.find_agent_by_role(role)
            tid = _safe_task_id(f"{project_id}-{run_tag}-{idx}")
            task = self.store.create_task(
                task_id=tid,
                title=str(spec.get("title") or f"Task {idx}"),
                description=str(spec.get("description") or requirement),
                project_id=project_id,
                assignee_agent_id=assignee["id"] if assignee else None,
                priority=str(spec.get("priority") or "medium"),
                max_retries=max_retries,
            )
            task = self.store.transition_task(tid, "assigned")
            await self.broadcast("task_updated", task)
            created_tasks.append(task)

        await self._post_message(
            from_agent=pm["name"] if pm else "PM",
            to_agent="team",
            msg_type="plan",
            content=(
                f"Created {len(created_tasks)} task(s) from Sojol's brief: "
                + ", ".join(f"{t['task_id']} ({t['title'][:40]})" for t in created_tasks)
            ),
            project_id=project_id,
        )

        if pm:
            await self._set_agent(pm["id"], state="idle", status_text="Monitoring board", room="meeting_room")
        if ba and (not pm or ba["id"] != pm["id"]):
            await self._set_agent(ba["id"], state="idle", status_text="Ready", room="meeting_room")
        if sm_agent and (not pm or sm_agent["id"] != pm["id"]):
            await self._set_agent(sm_agent["id"], state="idle", status_text="Tracking sprint", room="meeting_room")
        if arch and (not pm or arch["id"] != pm["id"]):
            await self._set_agent(arch["id"], state="idle", status_text="Ready", room="engineering")

        # 2. Execute tasks in parallel by role groups.
        # Within each role, tasks run sequentially to preserve agent state/workspace.
        # Roles run in parallel, and successful branches are merged sequentially.

        # Group tasks by role
        role_groups: dict[str, list[dict]] = {}
        for task in created_tasks:
            # Need to store the role in task or infer from assignee
            assignee = self.store.get_agent(task.get("assignee_agent_id", ""))
            role = assignee["role"] if assignee else "Backend"
            role_groups.setdefault(role, []).append(task)

        async def _execute_role_group(role: str, tasks: list[dict]) -> list[dict]:
            group_results = []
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
                group_results.append(res_task)
                if res_task.get("status") == "done" and res_task.get("branch_name"):
                    repo_path = (project.get("repo_path") or "").strip()
                    if repo_path and _is_git_repo(repo_path):
                        chk = _git_cmd(repo_path, "rev-parse", "--verify", res_task["branch_name"])
                        if chk.returncode == 0:
                            last_passed_branch = res_task["branch_name"]
            return group_results

        # Execute role groups in parallel
        group_tasks = [
            _execute_role_group(role, tasks)
            for role, tasks in role_groups.items()
        ]

        # Collect all results
        all_group_results = await asyncio.gather(*group_tasks)
        results: list[dict[str, Any]] = []
        for group_res in all_group_results:
            results.extend(group_res)

        await self.broadcast(
            "cost_updated",
            {
                "total_spent": self.router.total_spent,
                "remaining_budget": self.router.get_remaining_budget(),
                "total_tokens": self.total_tokens_used,
            },
        )
        return results

    async def _execute_single_task(
        self,
        *,
        project: dict[str, Any],
        task: dict[str, Any],
        requirement: str,
        driver_mode: str,
        settings: dict[str, str],
        reviewer: Optional[dict[str, Any]],
        qa: Optional[dict[str, Any]],
        initial_feedback: str = "",
        base_ref: Optional[str] = None,
    ) -> dict[str, Any]:
        tid = task["task_id"]
        assignee = (
            self.store.get_agent(task["assignee_agent_id"])
            if task.get("assignee_agent_id")
            else self.store.find_agent_by_role("Backend")
        )
        coder_id = assignee["id"] if assignee else "be-1"
        coder_name = assignee["name"] if assignee else "Backend"
        coder_role = assignee["role"] if assignee else "Backend"
        max_retries = int(task.get("max_retries") or 3)
        test_cmd = (project.get("test_command") or "").strip()

        agent_driver_val = (assignee or {}).get("driver", "auto")
        effective_mode = driver_mode if driver_mode and driver_mode != "auto" else agent_driver_val
        if effective_mode == "auto":
            effective_mode = detect_available_drivers(settings)["resolved_mode"]

        workspace, is_worktree = self._prepare_workspace(project, tid, base_ref=base_ref)
        attempt = int(task.get("retry_count") or 0)
        last_feedback = initial_feedback
        diff_text = ""
        test_output = ""
        escalate_now = False
        current_coro_task = asyncio.current_task()
        if current_coro_task is not None:
            self._running_task_futures[tid] = current_coro_task

        try:
            while attempt < max_retries:
                if tid in self._cancelled_tasks:
                    return self.store.get_task(tid) or task
                # Reload live settings before every attempt so model switches apply immediately
                settings = self.store.get_settings()
                fresh_project = self.store.get_project(project["id"])
                if fresh_project:
                    project = fresh_project
                driver_mode = project.get("driver_mode") or settings.get("default_driver", "demo")
                agent_driver_val = (assignee or {}).get("driver", "auto")
                effective_mode = driver_mode if driver_mode and driver_mode != "auto" else agent_driver_val
                if effective_mode == "auto":
                    effective_mode = detect_available_drivers(settings)["resolved_mode"]

                attempt += 1
                self.store.update_task_fields(tid, retry_count=attempt)
                if self.store.sm.get_status(tid) != "in_progress":
                    task = self.store.transition_task(tid, "in_progress")
                    await self.broadcast("task_updated", task)

                # Coding stage (keep employee in their home department)
                home_room = self._home_room_for_agent(assignee)
                await self._set_agent(
                    coder_id,
                    state="coding",
                    status_text=f"Working on {tid} (try {attempt})",
                    room=home_room,
                    current_task_id=tid,
                )
                coder_driver = build_driver(driver_mode, settings, assignee, step_delay=self.demo_step_delay)
                code_prompt = task["description"]
                if last_feedback:
                    code_prompt += f"\n\nFix feedback from previous attempt:\n{last_feedback}"

                code_res = await coder_driver.run(
                    code_prompt,
                    cwd=workspace,
                    system_prompt=assignee["system_prompt"] if assignee else "",
                    on_log=lambda line: self._log(tid, coder_id, line),
                    stage="code",
                    task_id=tid,
                    task_title=task["title"],
                    requirement=requirement,
                    attempt=attempt,
                    agent_name=coder_name,
                    agent_role=coder_role,
                    test_command=test_cmd,
                )
                if tid in self._cancelled_tasks:
                    return self.store.get_task(tid) or task
                self._charge_tokens(code_res.tokens_used, tier="powerful")

                diff_text = _capture_git_diff(workspace) if is_worktree else ""
                if code_res.success and not diff_text:
                    if effective_mode == "demo":
                        deliverable_dir = os.path.join(workspace, "virtual_office_deliverables")
                        os.makedirs(deliverable_dir, exist_ok=True)
                        deliverable_path = os.path.join(deliverable_dir, f"{tid}.md")
                        if not os.path.exists(deliverable_path) or is_worktree:
                            body = (code_res.output or code_res.summary or "Completed.").strip()
                            with open(deliverable_path, "w", encoding="utf-8") as fh:
                                fh.write(
                                    f"# {task['title']}\n\n"
                                    f"- **Task ID:** `{tid}`\n"
                                    f"- **Owner:** {coder_name} ({coder_role})\n"
                                    f"- **Attempt:** {attempt}\n\n"
                                    f"{body}\n"
                                )
                        if is_worktree:
                            diff_text = _capture_git_diff(workspace)
                    elif is_worktree:
                        last_feedback = (
                            "No files were created or modified in the workspace. "
                            "You MUST use write_file or edit_file to implement actual code changes."
                        )
                        await self._post_message(
                            from_agent=coder_name,
                            to_agent="team",
                            msg_type="error",
                            content=f"Attempt {attempt} produced no file edits on {tid}; retrying.",
                            project_id=project["id"],
                            task_id=tid,
                        )
                        continue
                if not diff_text and code_res.output:
                    diff_text = f"# Sandbox output (non-git workspace)\n{code_res.output[:2000]}"
                self.store.update_task_fields(tid, diff_text=diff_text)

                if not code_res.success:
                    last_feedback = code_res.error or code_res.summary
                    await self._post_message(
                        from_agent=coder_name,
                        to_agent="team",
                        msg_type="error",
                        content=f"Attempt {attempt} hit an error on {tid}: {last_feedback}",
                        project_id=project["id"],
                        task_id=tid,
                    )
                    continue

                # Review stage
                task = self.store.transition_task(tid, "in_review")
                await self.broadcast("task_updated", task)
                rev_id = reviewer["id"] if reviewer else coder_id
                rev_name = reviewer["name"] if reviewer else "Reviewer"
                if reviewer:
                    await self._set_agent(
                        rev_id,
                        state="reviewing",
                        status_text=f"Reviewing {tid}",
                        room="engineering",
                        current_task_id=tid,
                    )
                rev_driver = build_driver(driver_mode, settings, reviewer, step_delay=self.demo_step_delay)
                rev_res = await rev_driver.run(
                    f"Review this git diff for task '{task['title']}':\n\n{diff_text[:4000]}",
                    cwd=workspace,
                    system_prompt=reviewer["system_prompt"] if reviewer else "",
                    on_log=lambda line: self._log(tid, rev_id, line),
                    stage="review",
                    task_id=tid,
                    task_title=task["title"],
                    requirement=requirement,
                    attempt=attempt,
                    diff_text=diff_text,
                    agent_name=rev_name,
                    agent_role="Reviewer",
                )
                if tid in self._cancelled_tasks:
                    return self.store.get_task(tid) or task
                self._charge_tokens(rev_res.tokens_used, tier="balanced")
                await self._post_message(
                    from_agent=rev_name,
                    to_agent=coder_name,
                    msg_type="review",
                    content=rev_res.summary,
                    project_id=project["id"],
                    task_id=tid,
                )
                if reviewer:
                    await self._set_agent(rev_id, state="idle", status_text="Ready", room="engineering")

                if not rev_res.success:
                    last_feedback = rev_res.summary
                    continue

                # QA Testing stage
                task = self.store.transition_task(tid, "testing")
                await self.broadcast("task_updated", task)
                qa_id = qa["id"] if qa else coder_id
                qa_name = qa["name"] if qa else "QA"
                if qa:
                    await self._set_agent(
                        qa_id,
                        state="testing",
                        status_text=f"Testing {tid}",
                        room="qa_lab",
                        current_task_id=tid,
                    )

                test_cmd = (project.get("test_command") or "").strip()
                if test_cmd and driver_mode != "demo":
                    qa_ok, test_output = await self._run_test_command(test_cmd, workspace, tid, qa_id)
                    qa_summary = "Automated test suite passed." if qa_ok else "Automated test suite failed."
                else:
                    qa_driver = build_driver(driver_mode, settings, qa, step_delay=self.demo_step_delay)
                    qa_res = await qa_driver.run(
                        f"Run QA verification for '{task['title']}'.",
                        cwd=workspace,
                        system_prompt=qa["system_prompt"] if qa else "",
                        on_log=lambda line: self._log(tid, qa_id, line),
                        stage="qa",
                        task_id=tid,
                        task_title=task["title"],
                        requirement=requirement,
                        attempt=attempt,
                        agent_name=qa_name,
                        agent_role="QA",
                    )
                    self._charge_tokens(qa_res.tokens_used, tier="fast")
                    qa_ok = qa_res.success
                    test_output = qa_res.output
                    qa_summary = qa_res.summary
                    if qa_res.data and qa_res.data.get("escalate"):
                        escalate_now = True

                if tid in self._cancelled_tasks:
                    return self.store.get_task(tid) or task

                self.store.update_task_fields(tid, test_output=test_output)
                await self._post_message(
                    from_agent=qa_name,
                    to_agent=coder_name,
                    msg_type="qa",
                    content=qa_summary,
                    project_id=project["id"],
                    task_id=tid,
                )
                if qa:
                    await self._set_agent(qa_id, state="idle", status_text="Ready", room="qa_lab")

                if qa_ok:
                    committed = False
                    if is_worktree:
                        committed, commit_diff = self._commit_worktree_changes(workspace, tid, task["title"])
                        if committed and commit_diff:
                            diff_text = commit_diff
                            self.store.update_task_fields(tid, diff_text=diff_text)
                    handover = (
                        f"{coder_name} completed **{task['title']}** after {attempt} attempt(s).\n"
                        f"- Review: approved by {rev_name}.\n"
                        f"- QA: {qa_summary}\n"
                        f"- Workspace: `{workspace}`"
                        + (
                            f" (branch `{task['branch_name']}`"
                            + (", committed" if committed else "")
                            + ")"
                            if is_worktree
                            else ""
                        )
                    )
                    self.store.update_task_fields(tid, handover_summary=handover)
                    task = self.store.transition_task(tid, "done")
                    await self.broadcast("task_updated", task)
                    # Persist agent memory on success
                    self.store.update_agent_memory_success(
                        agent_id=coder_id,
                        task_id=tid,
                        summary=f"Completed task {task['title']} after {attempt} attempt(s); QA: {qa_summary}",
                    )
                    await self._set_agent(
                        coder_id,
                        state="handover",
                        status_text=f"Handover ready: {tid}",
                        room="boss_desk",
                        current_task_id=tid,
                    )
                    await self._post_message(
                        from_agent=coder_name,
                        to_agent="Sojol",
                        msg_type="handover",
                        content=f"Ready for Sojol's review! {task['title']} passed review & QA ({attempt} try).",
                        project_id=project["id"],
                        task_id=tid,
                    )
                    await self.broadcast(
                        "handover_ready",
                        {"task_id": tid, "title": task["title"], "agent_name": coder_name},
                    )
                    return task

                last_feedback = qa_summary
                if escalate_now:
                    break
        except asyncio.CancelledError:
            await self._reset_agents_for_task(tid)
            return self.store.get_task(tid) or task
        except BudgetExceeded as exc:
            # Budget cap hit mid-task: clean HITL escalation with remaining_budget=0
            await self._reset_agents_for_task(tid)
            self.store.update_task_fields(
                tid,
                handover_summary=f"Budget exceeded before task could complete: {exc}",
            )
            task = self.store.sync_task_status(tid, "blocked") or task
            task = self.store.sync_task_status(tid, "needs_human") or task
            attempted = [f"Attempt {i}: charged tokens (budget cap reached)" for i in range(1, attempt + 1)]
            options = [
                "Raise budget cap in Settings and retry",
                "Approve current draft as-is",
                "Pause and edit manually",
            ]
            self.hitl.escalate(tid, blocker=str(exc), attempted=attempted, options=options)
            esc = self.store.add_escalation(tid, str(exc), attempted, options)
            task = self.store.update_task_fields(tid, handover_summary=f"Budget exceeded: {exc}")
            task = self.store.sync_task_status(tid, "needs_human") or task
            await self.broadcast("task_updated", task)
            await self._set_agent(
                coder_id,
                state="needs_human",
                status_text="Need Sojol!",
                room="boss_desk",
                current_task_id=tid,
            )
            await self._post_message(
                from_agent=coder_name,
                to_agent="Sojol",
                msg_type="hitl",
                content=f"Sojol, budget exceeded on {tid}: {exc}",
                project_id=project.get("project_id") or project.get("id"),
                task_id=tid,
            )
            await self.broadcast("hitl_alert", esc)
            await self.broadcast(
                "cost_updated",
                {
                    "total_spent": self.router.total_spent,
                    "remaining_budget": self.router.get_remaining_budget(),
                    "total_tokens": self.total_tokens_used,
                },
            )
            return task  # type: ignore[return-value]
        finally:
            self._running_task_futures.pop(tid, None)

        if tid in self._cancelled_tasks:
            return self.store.get_task(tid) or task

        # Persist agent memory on retry exhaustion / blocker
        self.store.update_agent_memory_failure(
            agent_id=coder_id,
            task_id=tid,
            summary=last_feedback or "Blocked after retries",
            reason=last_feedback or "Blocked after retries",
        )

        # Retry exhausted or explicit blocker -> HITL escalation at Sojol's Desk
        task = self.store.transition_task(tid, "blocked")
        await self.broadcast("task_updated", task)
        attempted = [f"Attempt {i}: coded, reviewed, tested" for i in range(1, attempt + 1)]
        options = [
            "Provide the missing guidance/credentials and retry",
            "Approve current draft as-is",
            "Pause and edit manually",
        ]
        self.hitl.escalate(tid, blocker=last_feedback or "Blocked after retries", attempted=attempted, options=options)
        esc = self.store.add_escalation(tid, last_feedback or "Blocked after retries", attempted, options)
        task = self.store.update_task_fields(tid, handover_summary=f"Needs Sojol's input: {last_feedback}")
        task = self.store.sync_task_status(tid, "needs_human") or task  # type: ignore[assignment]
        await self.broadcast("task_updated", task)
        await self._set_agent(
            coder_id,
            state="needs_human",
            status_text="Need Sojol!",
            room="boss_desk",
            current_task_id=tid,
        )
        await self._post_message(
            from_agent=coder_name,
            to_agent="Sojol",
            msg_type="hitl",
            content=f"Sojol, I need your help on {tid}: {last_feedback}",
            project_id=project["id"],
            task_id=tid,
        )
        await self.broadcast("hitl_alert", esc)
        return task  # type: ignore[return-value]

    async def chat_with_agent(self, agent_id: str, message: str) -> dict[str, Any]:
        agent = self.store.get_agent(agent_id)
        if not agent:
            raise ValueError(f"Agent {agent_id} does not exist")
        settings = self.store.get_settings()
        await self._post_message(
            from_agent="Sojol",
            to_agent=agent["name"],
            msg_type="direct",
            content=message,
            task_id=agent.get("current_task_id"),
        )
        driver = build_driver(agent.get("driver", "auto"), settings, agent, step_delay=self.demo_step_delay)
        res = await driver.run(
            message,
            cwd=os.getcwd(),
            system_prompt=agent.get("system_prompt", ""),
            on_log=lambda line: self.broadcast(
                "agent_log",
                {"task_id": agent.get("current_task_id") or "chat", "agent_id": agent_id, "line": line},
            ),
            stage="chat",
            agent_name=agent["name"],
            agent_role=agent["role"],
        )
        self._charge_tokens(res.tokens_used, tier="fast")
        reply_msg = await self._post_message(
            from_agent=agent["name"],
            to_agent="Sojol",
            msg_type="direct",
            content=res.output or res.summary,
            task_id=agent.get("current_task_id"),
        )
        return reply_msg

    async def _reset_agents_for_task(self, task_id: str) -> None:
        for agent in self.store.list_agents():
            if agent.get("current_task_id") == task_id:
                await self._set_agent(
                    agent["id"],
                    state="idle",
                    status_text="Ready",
                    room=self._home_room_for_agent(agent),
                    current_task_id=None,
                )

    async def cancel_task(self, task_id: str) -> dict[str, Any]:
        task = self.store.get_task(task_id)
        if not task:
            raise ValueError(f"Task {task_id} not found")
        self._cancelled_tasks.add(task_id)
        running = self._running_task_futures.pop(task_id, None)
        if running is not None and not running.done():
            running.cancel()
        # Clean up isolated git worktree and its vendor/node_modules links
        try:
            task_dict = self.store.get_task(task_id)
            if task_dict:
                self.cleanup_task_worktree(task_dict)
        except Exception:
            logger.exception("Failed to cleanup worktree for cancelled task %s", task_id)
        task = self.store.update_task_fields(task_id, handover_summary="Cancelled by Sojol.") or task
        task = self.store.sync_task_status(task_id, "needs_human") or task
        await self._reset_agents_for_task(task_id)
        await self._post_message(
            from_agent="Sojol",
            to_agent="team",
            msg_type="error",
            content=f"Cancelled task {task_id}: {task.get('title', task_id)}",
            project_id=task.get("project_id"),
            task_id=task_id,
        )
        await self.broadcast("task_updated", task)
        return task

    async def recover_orphaned_runs(self) -> int:
        """Recover tasks/agents left stuck after a server restart."""
        recovered = 0
        for task in self.store.list_office_tasks():
            tid = task["task_id"]
            if task.get("status") in ("in_progress", "in_review", "testing") and tid not in self._running_task_futures:
                msg = "Server restarted while task was running. Click Retry to resume with current settings."
                self.store.update_task_fields(tid, handover_summary=msg)
                updated = self.store.sync_task_status(tid, "needs_human") or task
                self.store.add_escalation(
                    tid,
                    msg,
                    ["Interrupted by server restart"],
                    ["Retry with current settings", "Approve as-is"],
                )
                await self.broadcast("task_updated", updated)
                recovered += 1

        active_task_ids = set(self._running_task_futures.keys())
        for agent in self.store.list_agents():
            if agent.get("state") in ("meeting", "coding", "reviewing", "testing"):
                if agent.get("current_task_id") not in active_task_ids:
                    await self._set_agent(
                        agent["id"],
                        state="idle",
                        status_text="Ready",
                        room=self._home_room_for_agent(agent),
                        current_task_id=None,
                    )
        return recovered

    async def resume_task(self, task_id: str, answer: str, retry: bool = False) -> dict[str, Any]:
        existing_task = self.store.get_task(task_id)
        self.store.resolve_escalations_for_task(task_id, answer)
        if retry:
            self._cancelled_tasks.discard(task_id)
            task = self.store.transition_task(task_id, "in_progress")
            await self._post_message(
                from_agent="Sojol",
                to_agent="team",
                msg_type="hitl_answer",
                content=f"Answer for {task_id}: {answer} (sent back for retry)",
                project_id=task.get("project_id"),
                task_id=task_id,
            )
            if existing_task is None:
                await self.broadcast("task_updated", task)
                return {"task_id": task_id, "status": "in_progress", "answer": answer}

            new_max = max(
                int(existing_task.get("max_retries") or 3),
                int(existing_task.get("retry_count") or 0) + 1,
            )
            task = self.store.update_task_fields(task_id, max_retries=new_max) or task

            assignee = (
                self.store.get_agent(task["assignee_agent_id"])
                if task.get("assignee_agent_id")
                else self.store.find_agent_by_role("Backend")
            )
            if assignee:
                await self._set_agent(
                    assignee["id"],
                    state="coding",
                    status_text=f"Retrying {task_id}",
                    room=self._home_room_for_agent(assignee),
                    current_task_id=task_id,
                )
            await self.broadcast("task_updated", task)

            settings = self.store.get_settings()
            project = (
                self.store.get_project(task["project_id"])
                if task.get("project_id")
                else None
            )
            if project is None:
                project = {
                    "id": task.get("project_id") or "default",
                    "repo_path": "",
                    "test_command": "",
                    "driver_mode": settings.get("default_driver", "demo"),
                }
            driver_mode = project.get("driver_mode") or settings.get("default_driver", "demo")
            reviewer = self.store.find_agent_by_role("Reviewer")
            qa = self.store.find_agent_by_role("QA")
            self._spawn_with_error_reporting(
                self._execute_single_task(
                    project=project,
                    task=task,
                    requirement=task.get("description") or task.get("title") or task_id,
                    driver_mode=driver_mode,
                    settings=settings,
                    reviewer=reviewer,
                    qa=qa,
                    initial_feedback=answer,
                ),
                context=f"HITL retry for {task_id}",
                project_id=project.get("id"),
            )
            return task

        task = self.store.transition_task(task_id, "done")
        await self._reset_agents_for_task(task_id)
        await self._post_message(
            from_agent="Sojol",
            to_agent="team",
            msg_type="hitl_answer",
            content=f"Resolved {task_id}: {answer}",
            project_id=task.get("project_id"),
            task_id=task_id,
        )
        await self.broadcast("task_updated", task)
        return task

    async def request_changes(self, task_id: str, feedback: str) -> dict[str, Any]:
        task = self.store.get_task(task_id)
        if not task:
            raise ValueError(f"Task {task_id} not found")
        clean_feedback = feedback.strip()
        await self._post_message(
            from_agent="Sojol",
            to_agent="team",
            msg_type="feedback",
            content=f"Requested changes on {task_id}: {clean_feedback}",
            project_id=task.get("project_id"),
            task_id=task_id,
        )

        settings = self.store.get_settings()
        max_retries = max(1, int(settings.get("max_retries", "3") or "3"))
        project = (
            self.store.get_project(task["project_id"])
            if task.get("project_id")
            else None
        )
        if project is None:
            project = {
                "id": task.get("project_id") or "default",
                "repo_path": "",
                "test_command": "",
                "driver_mode": settings.get("default_driver", "demo"),
            }
        driver_mode = project.get("driver_mode") or settings.get("default_driver", "demo")

        assignee_id = task.get("assignee_agent_id")
        if not assignee_id:
            fallback_agent = self.store.find_agent_by_role("Backend")
            assignee_id = fallback_agent["id"] if fallback_agent else None

        base_id = re.sub(r"-rev-[0-9a-f]+$", "", task_id)[:36]
        revision_task_id = _safe_task_id(f"{base_id}-rev-{uuid.uuid4().hex[:6]}")
        orig_title = task.get("title") or task_id
        rev_title = orig_title if orig_title.startswith("[Revision]") else f"[Revision] {orig_title}"
        rev_desc = (
            f"Follow-up revision for {task_id} requested by Sojol:\n{clean_feedback}\n\n"
            f"Original task:\n{task.get('description') or orig_title}"
        )

        rev_task = self.store.create_task(
            task_id=revision_task_id,
            title=rev_title,
            description=rev_desc,
            project_id=task.get("project_id"),
            assignee_agent_id=assignee_id,
            priority=task.get("priority") or "high",
            max_retries=max_retries,
        )
        rev_task = self.store.transition_task(revision_task_id, "assigned")
        await self.broadcast("task_updated", rev_task)

        reviewer = self.store.find_agent_by_role("Reviewer")
        qa = self.store.find_agent_by_role("QA")
        self._spawn_with_error_reporting(
            self._execute_single_task(
                project=project,
                task=rev_task,
                requirement=clean_feedback,
                driver_mode=driver_mode,
                settings=settings,
                reviewer=reviewer,
                qa=qa,
                initial_feedback=clean_feedback,
            ),
            context=f"Revision task {revision_task_id}",
            project_id=project.get("id"),
        )
        return {
            "ok": True,
            "task_id": task_id,
            "feedback": clean_feedback,
            "revision_task_id": revision_task_id,
        }
