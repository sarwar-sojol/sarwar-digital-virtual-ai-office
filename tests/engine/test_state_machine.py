import pytest

from backend.engine.state_machine import StateMachine


@pytest.fixture
def sm(tmp_path):
    """Fresh StateMachine backed by a throwaway database."""
    return StateMachine(db_path=str(tmp_path / "test_state.db"))


# ---------------------------------------------------------------------------
# Backlog-first invariant
# ---------------------------------------------------------------------------

def test_first_write_must_be_backlog(sm):
    """First write for a new task_id must be 'backlog'."""
    sm.update_status("t1", "backlog")
    assert sm.get_status("t1") == "backlog"


def test_first_write_not_backlog_raises(sm):
    """Creating a task directly at a non-backlog state raises ValueError."""
    with pytest.raises(ValueError, match="New tasks must start in 'backlog'"):
        sm.update_status("t1", "in_progress")


# ---------------------------------------------------------------------------
# Direct completion and retry edges
# ---------------------------------------------------------------------------

def test_testing_to_done_allowed(sm):
    """`testing` can transition directly to `done` when QA passes."""
    for status in ("backlog", "assigned", "in_progress", "in_review", "testing"):
        sm.update_status("t1", status)
    sm.update_status("t1", "done")
    assert sm.get_status("t1") == "done"


def test_review_and_testing_retry_to_in_progress(sm):
    """Review and QA failures can loop back to `in_progress`."""
    for status in ("backlog", "assigned", "in_progress", "in_review"):
        sm.update_status("t1", status)
    sm.update_status("t1", "in_progress")
    sm.update_status("t1", "in_review")
    sm.update_status("t1", "testing")
    sm.update_status("t1", "in_progress")
    assert sm.get_status("t1") == "in_progress"


def test_needs_human_to_in_progress_allowed(sm):
    """A human answer can send a task back to `in_progress` for rework."""
    for status in (
        "backlog", "assigned", "in_progress", "in_review",
        "testing", "blocked", "needs_human",
    ):
        sm.update_status("t1", status)
    sm.update_status("t1", "in_progress")
    assert sm.get_status("t1") == "in_progress"


def test_backlog_to_done_not_allowed(sm):
    """Illegal jumps such as `backlog -> done` still raise ValueError."""
    sm.update_status("t1", "backlog")
    with pytest.raises(ValueError, match="Invalid transition from backlog to done"):
        sm.update_status("t1", "done")


def test_testing_to_blocked_allowed(sm):
    """`testing` can still transition to `blocked` on retry exhaustion."""
    sm.update_status("t1", "backlog")
    sm.update_status("t1", "assigned")
    sm.update_status("t1", "in_progress")
    sm.update_status("t1", "in_review")
    sm.update_status("t1", "testing")
    sm.update_status("t1", "blocked")
    assert sm.get_status("t1") == "blocked"


# ---------------------------------------------------------------------------
# Full chain: backlog → assigned → in_progress → in_review → testing
#            → blocked → needs_human → done
# ---------------------------------------------------------------------------

def test_full_chain(sm):
    """Walk the entire legal status chain end-to-end."""
    chain = [
        "backlog",
        "assigned",
        "in_progress",
        "in_review",
        "testing",
        "blocked",
        "needs_human",
        "done",
    ]
    for status in chain:
        sm.update_status("t1", status)
        assert sm.get_status("t1") == status


# ---------------------------------------------------------------------------
# Invalid status name
# ---------------------------------------------------------------------------

def test_invalid_status_raises(sm):
    with pytest.raises(ValueError, match="Invalid status"):
        sm.update_status("t1", "nonsense")


# ---------------------------------------------------------------------------
# list_tasks
# ---------------------------------------------------------------------------

def test_list_tasks_empty_on_fresh_machine(sm):
    """A fresh machine with no writes returns an empty list."""
    assert sm.list_tasks() == []


def test_list_tasks_returns_row_after_first_write(sm):
    """After a first write, list_tasks returns the row in task_id order."""
    sm.update_status("t1", "backlog")
    sm.update_status("t0", "backlog")
    assert sm.list_tasks() == [
        {"task_id": "t0", "status": "backlog"},
        {"task_id": "t1", "status": "backlog"},
    ]


# ---------------------------------------------------------------------------
# get_status on a non-existent task
# ---------------------------------------------------------------------------

def test_get_status_nonexistent_raises(sm):
    with pytest.raises(ValueError, match="does not exist"):
        sm.get_status("no_such_task")
