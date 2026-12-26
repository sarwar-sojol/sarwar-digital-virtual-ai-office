from backend.engine.state_machine import StateMachine


def test_status_transition():
    sm = StateMachine()
    sm.update_status("task1", "in_progress")
    assert sm.get_status("task1") == "in_progress"