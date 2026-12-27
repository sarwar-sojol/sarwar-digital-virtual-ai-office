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
import re
import subprocess
from typing import Callable, Optional

from backend.engine.router import LLMRouter
from backend.engine.state_machine import StateMachine


# task_id becomes a directory name under <repo>/.worktrees/<task_id> (and a
# branch name task-<task_id>), so it must stay filesystem-safe. Anything with a
# path separator, dot segment, or shell-metacharacter is rejected before it can
# reach os.path.join / os.makedirs / git.
TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _validate_task_id(task_id: str) -> None:
    """Reject a task_id that would escape the .worktrees sandbox."""
    if not isinstance(task_id, str) or not TASK_ID_RE.match(task_id):
        raise ValueError(f"Invalid task_id: {task_id!r}")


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
    # Default QA gate: ask the router, charge the run, pass on a real reply
    # ------------------------------------------------------------------

    def _default_qa_check(self, task_id: str, worktree_path: str, attempt: int) -> bool:
        prompt = (
            f"QA check for task {task_id} (attempt {attempt}): "
            f"verify the code changes under {worktree_path} pass review."
        )
        response = self.router.route_with_fallback(prompt, tier="fast")
        # Enforce the per-run budget cap from the runner side: charge the
        # tokens this QA call consumed. ``track_cost`` raises
        # ``Exception("Budget exceeded")`` once the cap is reached, which the
        # retry loop treats as a failed QA attempt (so an over-budget run
        # consumes its retries and ends blocked instead of passing on the
        # router's always-non-empty mock response).
        self.router.track_cost(max(1, len(prompt) // 4), tier="fast")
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
    # State-machine helpers (never let a rejection escape run_task)
    # ------------------------------------------------------------------

    @staticmethod
    def _shortest_path(start: str, target: str) -> list:
        """Breadth-first list of states to visit after ``start`` to reach
        ``target`` along ``StateMachine.TRANSITIONS`` edges.

        Excludes ``start`` itself; the last element is ``target``. Returns
        ``[]`` when ``start == target`` or the target is unreachable.
        """
        if start == target:
            return []
        edges = StateMachine.TRANSITIONS
        queue = [[start]]
        seen = {start}
        while queue:
            path = queue.pop(0)
            node = path[-1]
            for nxt in edges.get(node, ()):
                if nxt in seen:
                    continue
                if nxt == target:
                    return (path + [nxt])[1:]
                seen.add(nxt)
                queue.append(path + [nxt])
        return []

    def _advance_to(self, task_id: str, target: str) -> str:
        """Best-effort walk of ``task_id`` to ``target`` along the legal chain.

        Applies one legal hop at a time, re-reading the current status before
        each hop so the walk adapts if another worker concurrently advances the
        task. Every state-machine write is guarded: a rejection (illegal
        transition under a race, or an unreachable target) is swallowed so that
        a ``ValueError`` can never propagate out of :meth:`run_task`. Returns
        the status the task ended on.
        """
        sm = self.state_machine
        # Bound the loop by the number of states so a malformed edge set
        # can never spin forever.
        for _ in range(len(StateMachine.TRANSITIONS)):
            try:
                current = sm.get_status(task_id)
            except ValueError:
                return target  # task vanished; nothing more we can do
            if current == target:
                return current
            path = self._shortest_path(current, target)
            if not path:
                return current  # target unreachable; leave the task as-is
            try:
                sm.update_status(task_id, path[0])
            except ValueError:
                # State moved mid-flight or the hop was rejected; stop quietly
                # and report where the task actually ended up.
                return self._safe_status(sm, task_id)
        return self._safe_status(sm, task_id)

    @staticmethod
    def _exists(sm, task_id: str) -> bool:
        try:
            sm.get_status(task_id)
            return True
        except ValueError:
            return False

    @staticmethod
    def _safe_status(sm, task_id: str) -> str:
        try:
            return sm.get_status(task_id)
        except ValueError:
            return ""

    # ------------------------------------------------------------------
    # Run loop
    # ------------------------------------------------------------------

    def run_task(self, task_id: str) -> bool:
        """Run ``task_id`` in a sandboxed worktree; gate through QA.

        Returns True when QA eventually passes within the retry and token
        budgets (task left at "testing"), False when every attempt fails
        (task left at "blocked"). ``run_task`` always returns a bool: a
        state-machine rejection, a worktree conflict, or an exhausted LLM
        budget is converted into a failed attempt or a best-effort terminal
        transition -- never an escaping exception.
        """
        sm = self.state_machine

        # 0. Validate task_id BEFORE any filesystem work or state-machine
        #    write: task_id becomes a directory under .worktrees, so a value
        #    like "../../evil" must never reach os.path.join/os.makedirs/git.
        _validate_task_id(task_id)

        # 1. Ensure the task exists: the first write MUST be "backlog".
        if not self._exists(sm, task_id):
            try:
                sm.update_status(task_id, "backlog")
            except ValueError:
                pass  # concurrently created; proceed with whatever status it has

        # 2 + 3. Walk backlog -> assigned -> in_progress (skips hops the task
        # already made past). Guarded: never raises.
        self._advance_to(task_id, "in_progress")

        self.attempts = 0
        passed = False

        while self.attempts < self.max_retries:
            self.attempts += 1
            worktree_path = None
            try:
                # Enforce the per-run token budget before spending more work
                # on a run that cannot pay for its QA call.
                if self.router.get_remaining_budget() <= 0:
                    raise Exception("Budget exceeded")
                worktree_path = self._worktree_add(task_id)
                passed = self.qa_check(task_id, worktree_path, self.attempts)
            except Exception:  # noqa: BLE001 - any QA/sandbox/budget failure retries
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
            #    Terminal state is "testing"; guarded walk never raises.
            self._advance_to(task_id, "testing")
            return True

        # 5. Retries exhausted -> block the task for a human. Walk the chain
        #    through in_review/testing to blocked (no state skipped). Guarded:
        #    a concurrent advance that makes the walk unreachable still cannot
        #    leak a ValueError -- run_task returns False regardless.
        self._advance_to(task_id, "blocked")
        return False
