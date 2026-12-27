"""HITL (human-in-the-loop) escalation engine.

Produces the structured `needs_human` payload that the dashboard's HITL
Inbox surfaces when a task is stuck (retry exhaustion, ambiguity,
credential/security issues).

The engine is thin: it builds the payload and delegates the task-board
state transition to the shipped StateMachine, so the board stays the
single source of truth for task status.
"""


class HITLEngine:
    """Builds HITL escalation payloads and marks tasks `needs_human`.

    When no state_machine is injected, a default ``StateMachine()`` is
    constructed lazily — only on the first call to :meth:`escalate` — so
    constructing ``HITLEngine()`` has no side effects (no database file
    is created or opened).
    """

    def __init__(self, state_machine=None):
        self.state_machine = state_machine
        self._default_state_machine = None

    def _get_state_machine(self):
        if self.state_machine is not None:
            return self.state_machine
        if self._default_state_machine is None:
            # Imported here so that merely constructing HITLEngine()
            # touches no database.
            from backend.engine.state_machine import StateMachine

            self._default_state_machine = StateMachine()
        return self._default_state_machine

    def escalate(self, task_id: str, blocker: str, attempted: list, options: list) -> dict:
        """Escalate a stuck task to a human.

        Builds a structured payload and transitions the task to
        `needs_human` on the task board.

        Returns a dict with exactly these keys:

            task_id, blocker_description, attempted_actions,
            suggested_options, status ("needs_human")

        Inputs are copied defensively so later mutation by the caller
        cannot corrupt the returned payload.

        Raises:
            ValueError: if the task is not currently in a state that
                can transition to `needs_human` (the only legal source
                state is `blocked`). The state machine's error is
                propagated to the caller and the task's status is left
                unchanged.
        """
        payload = {
            "task_id": task_id,
            "blocker_description": blocker,
            "attempted_actions": list(attempted),
            "suggested_options": list(options),
            "status": "needs_human",
        }
        # Transition the board after the payload is built; an illegal
        # transition propagates as ValueError from update_status.
        self._get_state_machine().update_status(task_id, "needs_human")
        return payload
