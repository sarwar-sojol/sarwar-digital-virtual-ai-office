"""Tests for the sandboxed Git worktree executor with a QA retry loop.

Design notes
------------
* The QA verdict is pluggable: tests inject deterministic passing/failing
  ``qa_check`` callables so retry behaviour never depends on real LLM output.
* Git worktrees are created in a throwaway fixture repo (``tmp_path``), never
  in the project repo itself.
* ``Executor`` is imported lazily inside fixtures/tests so that while the
  module does not yet exist (TDD RED phase) the suite reports a clean
  ``ModuleNotFoundError`` per test instead of a collection error.
"""

import os
import subprocess
import sys

import pytest

from backend.engine.state_machine import StateMachine


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------

def _git(repo: str, *args: str) -> str:
    """Run a git command in ``repo`` and return stdout (raises on failure)."""
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {args} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def _make_repo(repo_path: str) -> None:
    """Create a throwaway git repo with one initial commit."""
    os.makedirs(repo_path, exist_ok=True)
    _git(repo_path, "init", "-q")
    _git(repo_path, "config", "user.name", "Test")
    _git(repo_path, "config", "user.email", "test@example.com")
    marker = os.path.join(repo_path, "README.md")
    with open(marker, "w", encoding="utf-8") as fh:
        fh.write("# fixture repo\n")
    _git(repo_path, "add", "README.md")
    _git(repo_path, "commit", "-q", "-m", "initial commit")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def repo(tmp_path):
    """A throwaway git repository for worktree creation (never the project)."""
    repo_path = tmp_path / "repo"
    _make_repo(str(repo_path))
    return str(repo_path)


@pytest.fixture
def sm(tmp_path):
    """Fresh StateMachine backed by a throwaway database."""
    return StateMachine(db_path=str(tmp_path / "test_state.db"))


def make_executor(repo, sm, max_retries=3, qa_check=None, worktree_failure=None):
    """Build an Executor for tests, injected with deterministic QA behaviour.

    ``qa_check`` and ``worktree_failure`` are captured as mutable closures so
    tests can observe how many times the executor ran QA and whether it
    attempted a worktree add.
    """
    from backend.executor.runner import Executor  # lazy: clean RED

    qa_calls = []
    wt_calls = []

    if qa_check is None:
        qa_check = lambda task_id, worktree_path, attempt: True  # noqa: E731

    if worktree_failure is None:
        worktree_failure = lambda task_id, branch: None  # noqa: E731

    def spy_qa(task_id, worktree_path, attempt):
        qa_calls.append((task_id, worktree_path, attempt))
        return bool(qa_check(task_id, worktree_path, attempt))

    def spy_worktree(task_id, branch):
        wt_calls.append((task_id, branch))
        return worktree_failure(task_id, branch)

    executor = Executor(
        max_retries=max_retries,
        qa_check=spy_qa,
        repo_path=repo,
        state_machine=sm,
        worktree_hook=spy_worktree,
    )
    executor._test_qa_calls = qa_calls
    executor._test_wt_calls = wt_calls
    return executor


# ---------------------------------------------------------------------------
# Canonical test from the brief
# ---------------------------------------------------------------------------

def test_retry_loop_maxes_out():
    """The brief's canonical test: an Executor never exceeds max_retries."""
    from backend.executor.runner import Executor  # lazy: clean RED

    executor = Executor(max_retries=3)
    assert executor.attempts <= 3


# ---------------------------------------------------------------------------
# Successful QA pass: task advances the state machine, run_task -> True
# ---------------------------------------------------------------------------

def test_successful_qa_pass_advances_to_testing(repo, sm):
    executor = make_executor(repo, sm)

    assert executor.run_task("task-ok") is True
    assert sm.get_status("task-ok") == "testing"
    # Exactly one QA attempt was made.
    assert len(executor._test_qa_calls) == 1
    assert executor.attempts == 1


def test_successful_run_creates_and_removes_worktree(repo, sm):
    executor = make_executor(repo, sm)

    assert executor.run_task("task-ok") is True

    worktree = os.path.join(repo, ".worktrees", "task-ok")
    # Worktree must be torn down when the run ends.
    assert not os.path.exists(worktree)
    assert not os.path.exists(os.path.join(repo, ".git", "worktrees", "task-ok"))


def test_run_task_returns_true_for_passing_qa(repo, sm):
    executor = make_executor(repo, sm, qa_check=lambda tid, wt, a: True)
    assert executor.run_task("t1") is True


# ---------------------------------------------------------------------------
# QA failure: retried up to max_retries, then blocked, run_task -> False
# ---------------------------------------------------------------------------

def test_failing_qa_blocked_after_max_retries(repo, sm):
    executor = make_executor(repo, sm, qa_check=lambda tid, wt, a: False)

    assert executor.run_task("task-fail") is False
    assert sm.get_status("task-fail") == "blocked"
    # The 3rd failed attempt must not be retried further.
    assert len(executor._test_qa_calls) == 3
    assert executor.attempts == 3
    assert executor.attempts <= 3


def test_attempts_never_exceed_max_retries(repo, sm):
    executor = make_executor(repo, sm, max_retries=2,
                             qa_check=lambda tid, wt, a: False)

    assert executor.run_task("task-fail2") is False
    assert sm.get_status("task-fail2") == "blocked"
    assert executor.attempts == 2
    assert executor.attempts <= 2
    assert len(executor._test_qa_calls) == 2


def test_qa_retry_then_success(repo, sm):
    """QA fails on attempt 1, passes on attempt 2 -> task reaches testing."""
    seen = []

    def flaky(tid, wt, attempt):
        seen.append(attempt)
        return attempt >= 2

    executor = make_executor(repo, sm, qa_check=flaky)

    assert executor.run_task("task-flaky") is True
    assert sm.get_status("task-flaky") == "testing"
    assert seen == [1, 2]
    assert executor.attempts == 2


# ---------------------------------------------------------------------------
# Worktree failure is treated as a QA failure (consumes a retry)
# ---------------------------------------------------------------------------

def test_worktree_failure_consumes_retry_and_blocks(repo, sm):
    """A worktree add that always fails burns all retries -> blocked."""
    executor = make_executor(repo, sm, worktree_failure=lambda tid, b: "boom")

    assert executor.run_task("task-wt") is False
    assert sm.get_status("task-wt") == "blocked"
    assert executor.attempts == 3
    # QA gate never actually runs when the worktree cannot be created.
    assert len(executor._test_qa_calls) == 0
    # The executor attempted to add the worktree on every retry.
    assert len(executor._test_wt_calls) == 3
    assert all(c[1] == "task-task-wt" for c in executor._test_wt_calls)


def test_worktree_fail_once_then_qa_pass(repo, sm):
    """First worktree add fails, second succeeds and QA passes -> testing."""
    calls = []

    def flaky_wt(tid, branch):
        calls.append(branch)
        return "first attempt failed" if len(calls) == 1 else None

    executor = make_executor(repo, sm, worktree_failure=flaky_wt,
                             qa_check=lambda tid, wt, a: True)

    assert executor.run_task("task-wt2") is True
    assert sm.get_status("task-wt2") == "testing"
    assert executor.attempts == 2
    # QA only runs after a successful worktree.
    assert len(executor._test_qa_calls) == 1


# ---------------------------------------------------------------------------
# Constructor defaults
# ---------------------------------------------------------------------------

def test_constructor_defaults():
    from backend.executor.runner import Executor  # lazy: clean RED

    executor = Executor()
    assert executor.max_retries == 3
    assert executor.attempts == 0
    # Default qa_check is wired to the LLM router (mock response is non-empty).
    assert callable(executor.qa_check)
    assert executor.repo_path is not None


def test_default_qa_check_passes_via_router(repo, sm):
    """The default qa_check calls the LLM router and passes on a non-empty reply."""
    from backend.executor.runner import Executor  # lazy: clean RED

    executor = Executor(repo_path=repo, state_machine=sm)
    assert executor.run_task("task-default") is True
    assert sm.get_status("task-default") == "testing"
    # The default qa_check is the router-backed check (same bound function).
    assert executor.qa_check.__func__ is type(executor)._default_qa_check
    assert executor.attempts == 1


# ---------------------------------------------------------------------------
# Finding 1: the QA gate must enforce the LLM budget cap per run
# ---------------------------------------------------------------------------

def test_exhausted_budget_fails_run(repo, sm):
    """An exhausted router budget must fail the run (blocked / False), not pass.

    The default ``qa_check`` routes through ``LLMRouter``, whose ``route`` /
    ``route_with_fallback`` never charge themselves. The runner must gate on
    the remaining budget (and/or charge ``track_cost``) so an over-budget run
    consumes its retries and lands the task in "blocked" instead of passing on
    the router's always-non-empty mock response.
    """
    from backend.engine.router import LLMRouter
    from backend.executor.runner import Executor

    router = LLMRouter(budget_cap=10)
    router.total_spent = 10  # exhaust before the run -> remaining == 0

    executor = Executor(repo_path=repo, state_machine=sm, router=router)

    assert executor.run_task("task-nobudget") is False
    assert sm.get_status("task-nobudget") == "blocked"
    # Every attempt was consumed; none produced a passing QA verdict.
    assert executor.attempts == executor.max_retries
    assert router.get_remaining_budget() == 0


def test_default_qa_check_charges_router(repo, sm):
    """A passing default QA run records cost against the router budget."""
    from backend.engine.router import LLMRouter
    from backend.executor.runner import Executor

    router = LLMRouter(budget_cap=1000)
    before = router.get_remaining_budget()

    executor = Executor(repo_path=repo, state_machine=sm, router=router)
    assert executor.run_task("task-charge") is True

    after = router.get_remaining_budget()
    assert after < before          # the QA call's tokens were charged
    assert router.total_spent > 0


# ---------------------------------------------------------------------------
# Finding 2: state-machine rejections must never escape run_task
# ---------------------------------------------------------------------------

def test_rejecting_state_machine_still_returns_false_and_blocks(repo, tmp_path):
    """A concurrent run advancing the task must not make run_task raise.

    The task has already been advanced to "testing" (as a concurrent worker
    would), so the executor's normal ``in_progress -> in_review`` terminal step
    is an illegal transition that the real state machine rejects. run_task must
    swallow that rejection, still drive the task to its documented terminal
    state ("blocked" on retry exhaustion), and return a bool -- never let a
    ValueError escape.
    """
    from backend.executor.runner import Executor

    sm = StateMachine(db_path=str(tmp_path / "race_state.db"))
    for status in ("backlog", "assigned", "in_progress", "in_review", "testing"):
        sm.update_status("task-race", status)

    executor = Executor(
        repo_path=repo,
        state_machine=sm,
        qa_check=lambda tid, wt, a: False,  # QA keeps failing -> exhaustion
    )

    # Without the guard this raises:
    #   ValueError: Invalid transition from testing to in_review
    assert executor.run_task("task-race") is False
    assert sm.get_status("task-race") == "blocked"
    assert executor.attempts == executor.max_retries


def test_rejecting_state_machine_still_returns_true_and_testing(repo, tmp_path):
    """Symmetric guarantee on the success path: a rejection must not leak."""
    from backend.executor.runner import Executor

    sm = StateMachine(db_path=str(tmp_path / "race_ok.db"))
    for status in ("backlog", "assigned", "in_progress", "in_review"):
        sm.update_status("task-race-ok", status)

    # Task already at "in_review"; the executor's in_review step is illegal but
    # the subsequent testing step is legal, so the run still completes cleanly.
    executor = Executor(
        repo_path=repo,
        state_machine=sm,
        qa_check=lambda tid, wt, a: True,
    )

    assert executor.run_task("task-race-ok") is True
    assert sm.get_status("task-race-ok") == "testing"
    assert executor.attempts == 1


# ---------------------------------------------------------------------------
# task_id validation (Fix 3: prevent directory traversal / arbitrary creation)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_id", [
    "../../evil",
    "../escape",
    "a/b",
    "task#1",
    "task 1",
    "foo;bar",
    "",
])
def test_run_task_validates_task_id_raises_value_error(repo, sm, bad_id):
    from backend.executor.runner import Executor

    executor = Executor(repo_path=repo, state_machine=sm)
    with pytest.raises(ValueError, match="Invalid task_id"):
        executor.run_task(bad_id)

    # Assert no .worktrees directory or entry was created in the fixture repo.
    worktrees_root = os.path.join(repo, ".worktrees")
    if os.path.exists(worktrees_root):
        # Even if .worktrees was somehow touched, ensure no traversal happened
        # and no files were created outside/inside maliciously.
        assert not os.listdir(worktrees_root) or all(
            d == bad_id for d in os.listdir(worktrees_root)
        )
    # Also assert no state was written for the bad task_id.
    assert sm.list_tasks() == []


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
