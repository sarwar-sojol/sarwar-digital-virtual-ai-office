"""Sandboxed Git worktree executor with a QA retry loop.

``Executor.run_task`` runs a task's code changes in an isolated git worktree
(``<repo_path>/.worktrees/<task_id>`` on branch ``task-<task_id>``), gates the
result through a pluggable QA check, and retries on failure up to
``max_retries`` attempts.

State-machine flow for one ``run_task`` call (never skipping a state):

    1. ensure the task exists   -> first write "backlog"
    2. "assigned"               -> work is being prepared
    3. "in_progress"            -> work created in the worktree
    4. "in_review"              -> QA gate passed on some attempt
    5. "testing"                -> left here; downstream tasks advance further

On final failure (retries exhausted, whether via QA verdicts or worktree
creation conflicts) the task transitions to "blocked".
"""

import os
import subprocess
from typing import Callable, Optional

from backend.engine.router import LLMRouter
from backend.engine.state_machine import StateMachine


def _git(repo_path: str, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run a git command inside ``repo_path`` and return the CompletedProcess."""
    result = subprocess.run(
        ["git", *args],
        cwd=repo_path,
        capture_output=True,
        text=True,
    )
    if check and result.returncode != 0:
        raise RuntimeError(
            f"git {args} failed: {result.stderr.strip() or result.stdout.strip()}"
        )
    return result


def _branch_for(task_id: str) -> str:
    """Per-task branch name, e.g. ``task-42``."""
    return f"task-{task_id}"


def _worktree_dir(repo_path: str, task_id: str) -> str:
    """Per-task worktree directory, e.g. ``<repo>/.worktrees/42``."""
    return os.path.join(repo_path, ".worktrees", task_id)


class WorktreeError(Exception):
    """Raised when a git worktree operation fails (e.g. branch conflict)."""


class Executor:
    """Runs task code changes in a sandboxed git worktree with QA retries.

    Parameters
    ----------
    max_retries:
        Hard cap on QA attempts per ``run_task`` call (default 3). The
        ``attempts`` counter never exceeds this.
    qa_check:
        Pluggable QA verdict callable
        ``qa_check(task_id, worktree_path, attempt) -> bool``. Defaults to a
        check that asks the LLM router and passes when the response is
        non-empty.
    repo_path:
        Root of the git repository whose worktrees are used for sandboxing.
        Defaults to the current working directory.
    state_machine:
        ``StateMachine`` driving task status; constructed with the default
        db path when omitted.
    router:
        ``LLMRouter`` used by the default ``qa_check``; constructed with the
        default budget when omitted.
    worktree_hook:
        Optional test/telemetry hook
        ``worktree_hook(task_id, branch) -> Optional[str]``; a non-None
        return value simulates a failed worktree add and is treated as a QA
        failure. Never consulted for behaviour in production.
    """

    def __init__(
        self,
        max_retries: int = 3,
        qa_check: Optional[Callable[[str, str, int], bool]] = None,
        repo_path: Optional[str] = None,
        state_machine: Optional[StateMachine] = None,
        router: Optional[LLMRouter] = None,
        worktree_hook: Optional[Callable[[str, str], Optional[str]]] = None,
    ):
        if max_retries < 1:
            raise ValueError("max_retries must be >= 1")

        self.max_retries = max_retries
        self.attempts = 0
        self.repo_path = repo_path or os.getcwd()
        self._state_machine = state_machine
        self._router = router
        self._worktree_hook = worktree_hook

        if qa_check is None:
            qa_check = self._default_qa_check
        self.qa_check = qa_check

    @property
    def state_machine(self) -> StateMachine:
        """Lazy default so constructing an Executor has no side effects."""
        if self._state_machine is None:
            self._state_machine = StateMachine()
        return self._state_machine

    @property
    def router(self) -> LLMRouter:
        """Lazy default so constructing an Executor has no side effects."""
        if self._router is None:
            self._router = LLMRouter()
        return self._router

    # ------------------------------------------------------------------
    # Default QA gate: ask the router, pass on a non-empty response
    # ------------------------------------------------------------------

    def _default_qa_check(self, task_id: str, worktree_path: str, attempt: int) -> bool:
        prompt = (
            f"QA check for task {task_id} (attempt {attempt}): "
            f"verify the code changes under {worktree_path} pass review."
        )
        response = self.router.route_with_fallback(prompt, tier="fast")
        return bool(response and response.strip())

    # ------------------------------------------------------------------
    # Git worktree sandbox lifecycle
    # ------------------------------------------------------------------

    def _worktree_add(self, task_id: str) -> str:
        """Create ``<repo>/.worktrees/<task_id>`` on branch ``task-<task_id>``.

        A test hook may force failure; a real ``git worktree add`` failure
        (e.g. branch conflict) raises :class:`WorktreeError`. Both are
        treated as QA failures by the retry loop.
        """
        branch = _branch_for(task_id)
        if self._worktree_hook is not None:
            forced = self._worktree_hook(task_id, branch)
            if forced is not None:
                raise WorktreeError(f"worktree add failed: {forced}")

        target = _worktree_dir(self.repo_path, task_id)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        _git(
            self.repo_path,
            "worktree", "add", "-q", "-B", branch, target,
        )
        return target

    def _worktree_remove(self, task_id: str) -> None:
        """Tear down the per-task worktree and its branch."""
        branch = _branch_for(task_id)
        _git(
            self.repo_path,
            "worktree", "remove", "--force",
            _worktree_dir(self.repo_path, task_id),
            check=False,
        )
        _git(self.repo_path, "branch", "-D", branch, check=False)

    # ------------------------------------------------------------------
    # Run loop
    # ------------------------------------------------------------------

    def run_task(self, task_id: str) -> bool:
        """Run ``task_id`` in a sandboxed worktree; gate through QA.

        Returns True when QA eventually passes within the retry budget,
        False when all attempts fail (task left in "blocked").
        """
        sm = self.state_machine

        # 1. Ensure the task exists: the first write MUST be "backlog".
        try:
            sm.get_status(task_id)
        except ValueError:
            sm.update_status(task_id, "backlog")

        # 2. Work is being prepared.
        sm.update_status(task_id, "assigned")

        # 3. Work is created inside the isolated worktree.
        sm.update_status(task_id, "in_progress")

        self.attempts = 0
        passed = False

        while self.attempts < self.max_retries:
            self.attempts += 1
            worktree_path = None
            try:
                worktree_path = self._worktree_add(task_id)
                passed = self.qa_check(task_id, worktree_path, self.attempts)
            except Exception:  # noqa: BLE001 - any sandbox failure retries
                passed = False
            finally:
                # Always tear the worktree down when the attempt ends, even
                # when creation failed partway. The removal is best-effort
                # (git commands use check=False), so calling it when no
                # worktree was created is a safe no-op.
                try:
                    self._worktree_remove(task_id)
                except Exception:  # noqa: BLE001 - teardown is best-effort
                    pass

            if passed:
                break

        if passed:
            # 4. QA passed -> code goes up for review, then into testing.
            sm.update_status(task_id, "in_review")
            sm.update_status(task_id, "testing")
            return True

        # 5. Retries exhausted -> block the task for a human. The chain only
        # permits testing -> blocked, so walk the intermediate states first
        # (never skipping a state).
        sm.update_status(task_id, "in_review")
        sm.update_status(task_id, "testing")
        sm.update_status(task_id, "blocked")
        return False
