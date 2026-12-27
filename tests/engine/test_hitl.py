"""Tests for the HITL escalation engine (backend/engine/hitl.py).

All state machine instances are backed by throwaway databases in pytest's
tmp_path; nothing here ever touches backend/state.db.
"""

import pytest

from backend.engine.hitl import HITLEngine
from backend.engine.state_machine import StateMachine

EXPECTED_PAYLOAD_KEYS = {
    "task_id",
    "blocker_description",
    "attempted_actions",
    "suggested_options",
    "status",
}


@pytest.fixture
def sm(tmp_path):
    """Fresh StateMachine backed by a throwaway database."""
    return StateMachine(db_path=str(tmp_path / "hitl_test.db"))


@pytest.fixture
def hitl(sm):
    return HITLEngine(state_machine=sm)


def _drive_to_blocked(sm, task_id="t1"):
    """Walk a task down the legal chain to `blocked`."""
    for status in ("backlog", "assigned", "in_progress", "in_review", "testing", "blocked"):
        sm.update_status(task_id, status)


# ---------------------------------------------------------------------------
# Structured needs_human payload
# ---------------------------------------------------------------------------

def test_hitl_payload(sm, hitl):
    """escalate() returns the exact structured payload contract."""
    _drive_to_blocked(sm, "t1")
    attempted = ["retry", "check docs"]
    options = ["Ignore", "Abort"]

    payload = hitl.escalate("t1", "Auth error", attempted, options)

    assert set(payload.keys()) == EXPECTED_PAYLOAD_KEYS
    assert payload["task_id"] == "t1"
    assert payload["status"] == "needs_human"
    assert payload["blocker_description"] == "Auth error"
    assert payload["attempted_actions"] == attempted
    assert payload["suggested_options"] == ["Ignore", "Abort"]


# ---------------------------------------------------------------------------
# State transition
# ---------------------------------------------------------------------------

def test_escalate_marks_task_needs_human(sm, hitl):
    """After escalate() the task board reflects the escalation."""
    _drive_to_blocked(sm, "t1")
    hitl.escalate("t1", "Auth error", ["retry"], ["Ignore", "Abort"])
    assert sm.get_status("t1") == "needs_human"


def test_escalate_from_non_blocked_raises(sm, hitl):
    """escalating from a state that cannot transition to needs_human
    (backlog here) propagates the state machine's ValueError."""
    sm.update_status("t1", "backlog")  # backlog -> needs_human is illegal
    with pytest.raises(ValueError, match="Invalid transition from backlog to needs_human"):
        hitl.escalate("t1", "Auth error", ["retry"], ["Ignore", "Abort"])
    # The task must remain in its original state.
    assert sm.get_status("t1") == "backlog"


# ---------------------------------------------------------------------------
# Defensive copies
# ---------------------------------------------------------------------------

def test_payload_lists_are_defensive_copies(sm, hitl):
    """Mutating the caller's lists after escalate() cannot corrupt the payload."""
    _drive_to_blocked(sm, "t1")
    attempted = ["retry"]
    options = ["Ignore", "Abort"]

    payload = hitl.escalate("t1", "Auth error", attempted, options)

    attempted.append("escalated later")
    options.append("Resume")

    assert payload["attempted_actions"] == ["retry"]
    assert payload["suggested_options"] == ["Ignore", "Abort"]


# ---------------------------------------------------------------------------
# Lazy default state machine
# ---------------------------------------------------------------------------

def test_construction_is_side_effect_free():
    """HITLEngine() defers default StateMachine construction; no DB side effects."""
    engine = HITLEngine()
    assert engine.state_machine is None


def test_default_state_machine_is_constructed_lazily(monkeypatch):
    """Without injection, the first escalate() builds the default StateMachine
    exactly once and reuses it for subsequent calls."""
    import backend.engine.state_machine as sm_module

    constructed = []

    class _SpySM:
        def __init__(self, db_path="backend/state.db"):
            constructed.append(db_path)
            self.updates = []

        def update_status(self, task_id, new_status):
            self.updates.append((task_id, new_status))

    spy = _SpySM()
    monkeypatch.setattr(sm_module, "StateMachine", lambda *a, **kw: spy)

    engine = HITLEngine()
    engine.escalate("t1", "blocker", ["a"], ["b"])
    engine.escalate("t1", "blocker", ["a"], ["b"])

    assert len(constructed) == 1  # default SM built only on first escalate
    assert spy.updates == [("t1", "needs_human"), ("t1", "needs_human")]
