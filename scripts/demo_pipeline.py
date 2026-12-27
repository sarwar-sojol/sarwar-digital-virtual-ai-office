"""Integration demo pipeline for the Virtual AI Office.

Runs the full orchestration loop end to end and prints a banner per step:

    requirement -> PM plan -> task execution -> test failure -> retry loop
    -> retry exhaustion -> HITL escalation -> resume -> completion

Everything is throwaway: the state machine uses a throwaway SQLite database
and the executor uses a throwaway git fixture repository (both under the
system temp dir), so running this script never creates ``backend/state.db``
or ``.worktrees/`` in the project root. Temp artifacts are removed in a
``finally`` block.

Run from the project root:

    C:/laragon/bin/python/python-3.13/python.exe scripts/demo_pipeline.py

Exit code is 0 on success, non-zero on any failed assertion or error.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

# Make `backend` importable when the script is launched from the project
# root (repo root is the parent of this scripts/ directory).
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)


def _make_fixture_repo(path: str) -> None:
    """Create a throwaway git repository with one initial commit."""
    os.makedirs(path, exist_ok=True)

    def git(*args: str) -> None:
        result = subprocess.run(
            ["git", *args], cwd=path, capture_output=True, text=True
        )
        if result.returncode != 0:
            raise RuntimeError(f"git {args} failed: {result.stderr.strip()}")

    git("init", "-q")
    git("config", "user.name", "Demo Fixture")
    git("config", "user.email", "demo@example.com")
    with open(os.path.join(path, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("# fixture repo\n")
    git("add", "README.md")
    git("commit", "-q", "-m", "initial commit")


def main() -> int:
    # Throwaway directories (never inside the project repo).
    tmp_root = tempfile.mkdtemp(prefix="virtual_ai_office_demo_")
    repo_fixture = os.path.join(tmp_root, "fixture_repo")
    state_db = os.path.join(tmp_root, "state.db")
    _make_fixture_repo(repo_fixture)

    print("=" * 64)
    print("Virtual AI Office - integration demo pipeline")
    print(f"Throwaway workspace: {tmp_root}")
    print("=" * 64)

    try:
        # ------------------------------------------------------------------
        print("=== Step 1: Init StateMachine + LLMRouter ===")
        # ------------------------------------------------------------------
        from backend.engine.router import LLMRouter
        from backend.engine.state_machine import StateMachine

        sm = StateMachine(db_path=state_db)
        router = LLMRouter(budget_cap=1000)
        print(f"State machine ready: {state_db}")
        print(f"Router budget cap: {router.budget_cap} (remaining {router.get_remaining_budget()})")

        # ------------------------------------------------------------------
        print("=== Step 2: Requirement -> PM plan ===")
        # ------------------------------------------------------------------
        requirement = "Add a dark-mode toggle to the dashboard header."
        print(f"Requirement: {requirement}")
        # Simulate the planner step: the PM routes the requirement through
        # the LLM router (balanced tier) and logs the resulting plan.
        plan = router.route_with_fallback(requirement, tier="balanced")
        print(f"PM plan (mock, via router balanced tier): {plan}")

        # ------------------------------------------------------------------
        print("=== Step 3: Create task demo-1 ===")
        # ------------------------------------------------------------------
        # First write for any task must be "backlog".
        sm.update_status("demo-1", "backlog")
        print(f"demo-1 status: {sm.get_status('demo-1')}")

        # ------------------------------------------------------------------
        print("=== Step 4: Run demo-1 (QA fails twice, passes on 3rd) ===")
        # ------------------------------------------------------------------
        from backend.executor.runner import Executor

        demo1_attempts = []

        def qa_flaky(task_id, worktree_path, attempt):
            """Fail the first 2 QA attempts, pass the 3rd."""
            demo1_attempts.append(attempt)
            print(f"  demo-1 QA attempt {attempt} ({len(demo1_attempts)} calls so far)")
            return attempt >= 3

        # Inject the demo's throwaway state machine and router so the
        # executor's lazy defaults never create backend/state.db.
        executor1 = Executor(
            max_retries=3,
            qa_check=qa_flaky,
            repo_path=repo_fixture,
            state_machine=sm,
            router=router,
        )
        result1 = executor1.run_task("demo-1")
        print(f"run_task('demo-1') -> {result1} | attempts used: {executor1.attempts}")
        assert result1 is True, (
            f"demo-1 should pass on its 3rd QA attempt, got {result1}"
        )
        assert executor1.attempts == 3, (
            f"expected 3 QA attempts (2 fails + 1 pass), got {executor1.attempts}"
        )
        assert demo1_attempts == [1, 2, 3], (
            f"QA was called on unexpected attempts: {demo1_attempts}"
        )
        status1 = sm.get_status("demo-1")
        assert status1 == "testing", f"demo-1 should be at 'testing', got {status1!r}"
        print(f"demo-1 status: {status1}")

        # ------------------------------------------------------------------
        print("=== Step 5: Run demo-2 (QA always fails -> retry exhaustion) ===")
        # ------------------------------------------------------------------
        demo2_calls = []

        def qa_always_fail(task_id, worktree_path, attempt):
            demo2_calls.append(attempt)
            print(f"  demo-2 QA attempt {attempt} FAILED")
            return False

        executor2 = Executor(
            max_retries=3,
            qa_check=qa_always_fail,
            repo_path=repo_fixture,
            state_machine=sm,
            router=router,
        )
        result2 = executor2.run_task("demo-2")
        print(f"run_task('demo-2') -> {result2} | attempts used: {executor2.attempts}")
        assert result2 is False, "demo-2 should fail after exhausting retries"
        assert executor2.attempts == 3, (
            f"expected 3 failed QA attempts, got {executor2.attempts}"
        )
        assert demo2_calls == [1, 2, 3], (
            f"QA was called on unexpected attempts: {demo2_calls}"
        )
        status2 = sm.get_status("demo-2")
        assert status2 == "blocked", f"demo-2 should be at 'blocked', got {status2!r}"
        print(f"demo-2 status: {status2}")

        # ------------------------------------------------------------------
        print("=== Step 6: HITL escalation for demo-2 ===")
        # ------------------------------------------------------------------
        from backend.engine.hitl import HITLEngine

        hitl = HITLEngine(state_machine=sm)
        payload = hitl.escalate(
            "demo-2",
            blocker="QA gate failed on all 3 retry attempts in the sandboxed worktree.",
            attempted=[
                "QA check attempt 1 (failed)",
                "QA check attempt 2 (failed)",
                "QA check attempt 3 (failed)",
            ],
            options=[
                "Relax the QA gate thresholds",
                "Provide a pre-approved fix for demo-2",
                "Skip demo-2 and move it to backlog",
            ],
        )
        print(json.dumps(payload, indent=2))
        for key in (
            "task_id",
            "blocker_description",
            "attempted_actions",
            "suggested_options",
            "status",
        ):
            assert key in payload, f"escalation payload missing key {key!r}"
        assert payload["status"] == "needs_human", (
            f"payload status should be 'needs_human', got {payload['status']!r}"
        )
        status_after_escalation = sm.get_status("demo-2")
        assert status_after_escalation == "needs_human", (
            f"demo-2 should be at 'needs_human', got {status_after_escalation!r}"
        )
        print(f"demo-2 status: {status_after_escalation}")

        # ------------------------------------------------------------------
        print("=== Step 7: Resume demo-2 via the API layer ===")
        # ------------------------------------------------------------------
        from fastapi.testclient import TestClient

        from backend.api.main import create_app

        client = TestClient(create_app(sm=sm, hitl=HITLEngine(state_machine=sm), router=router))

        resume = client.post("/tasks/demo-2/resume", json={"answer": "proceed"})
        print(f"POST /tasks/demo-2/resume -> {resume.status_code} {resume.json()}")
        assert resume.status_code == 200, f"resume should be 200, got {resume.status_code}"
        body = resume.json()
        assert body["status"] == "done", f"resume should report 'done', got {body['status']!r}"
        assert sm.get_status("demo-2") == "done"

        tasks_resp = client.get("/tasks")
        tasks = tasks_resp.json()["tasks"]
        print(f"GET /tasks -> {json.dumps(tasks)}")
        assert {t["task_id"]: t["status"] for t in tasks} == {
            "demo-1": "testing",
            "demo-2": "done",
        }, f"unexpected task board: {tasks}"

        # ------------------------------------------------------------------
        print("=== Step 8: Final summary ===")
        # ------------------------------------------------------------------
        # The demo must not have polluted the project root.
        assert not os.path.exists(os.path.join(_REPO_ROOT, "backend", "state.db")), (
            "backend/state.db must not exist after the demo"
        )
        assert not os.path.exists(os.path.join(_REPO_ROOT, ".worktrees")), (
            ".worktrees must not exist after the demo"
        )
        print(f"demo-1: {sm.get_status('demo-1')}")
        print(f"demo-2: {sm.get_status('demo-2')}")
        print(f"Router remaining budget: {router.get_remaining_budget()}")
        print("-" * 64)
        print("DEMO COMPLETE: requirement -> plan -> execute (2 fails + retry) "
              "-> exhaustion -> HITL -> resume -> done.")

        # Tear down throwaway artifacts (best effort; the system temp dir
        # would also clean them up).
        shutil.rmtree(tmp_root, ignore_errors=True)
        print(f"Cleaned up {tmp_root}")
        return 0
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print(f"DEMO FAILED (assertion): {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001 - report any pipeline error readably
        print(f"DEMO FAILED ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(1)
