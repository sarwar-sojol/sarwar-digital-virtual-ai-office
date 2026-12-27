"""FastAPI API layer for the Virtual AI Office.

Exposes the task board and the HITL resume/escalate actions over REST so
the dashboard (Task 7) can list tasks and let a human resolve escalated
ones. The module holds no sqlite connections of its own; all task-board
state lives in the injected StateMachine.
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from backend.engine.hitl import HITLEngine
from backend.engine.router import LLMRouter
from backend.engine.state_machine import StateMachine


class ResumeBody(BaseModel):
    answer: str = ""


class EscalateBody(BaseModel):
    blocker: str
    attempted: list = []
    options: list = []


def create_app(
    sm: StateMachine = None,
    hitl: HITLEngine = None,
    router: LLMRouter = None,
) -> FastAPI:
    """Build the FastAPI app.

    Any component left as ``None`` is constructed lazily on the first
    request that needs it, so ``import backend.api.main`` and
    ``create_app()`` have no side effects (no database file is created or
    opened) — mirroring the HITLEngine lazy-default pattern.
    """
    app = FastAPI()
    # Per-app lazy holder: a None slot is filled on first use.
    defaults = {"sm": sm, "hitl": hitl, "router": router}

    def get_sm() -> StateMachine:
        if defaults["sm"] is None:
            defaults["sm"] = StateMachine()
        return defaults["sm"]

    def get_hitl() -> HITLEngine:
        if defaults["hitl"] is None:
            defaults["hitl"] = HITLEngine(state_machine=get_sm())
        return defaults["hitl"]

    def get_router() -> LLMRouter:
        if defaults["router"] is None:
            defaults["router"] = LLMRouter()
        return defaults["router"]

    @app.get("/tasks")
    def list_tasks() -> dict:
        return {"tasks": get_sm().list_tasks()}

    @app.get("/tasks/{task_id}")
    def get_task(task_id: str) -> dict:
        try:
            status = get_sm().get_status(task_id)
        except ValueError as exc:
            # Unknown task: never let the state machine's ValueError
            # escape as a 500.
            raise HTTPException(status_code=404, detail=str(exc))
        return {"task_id": task_id, "status": status}

    @app.post("/tasks/{task_id}/resume")
    def resume_task(task_id: str, body: ResumeBody = ResumeBody()) -> dict:
        machine = get_sm()
        try:
            machine.get_status(task_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        try:
            # The needs_human -> done resume edge; the human's answer is
            # echoed back to the dashboard.
            machine.update_status(task_id, "done")
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        return {"task_id": task_id, "status": "done", "answer": body.answer}

    @app.get("/cost")
    def cost() -> dict:
        machine_router = get_router()
        return {
            "total_spent": machine_router.total_spent,
            "remaining_budget": machine_router.get_remaining_budget(),
        }

    @app.post("/escalate/{task_id}")
    def escalate(task_id: str, body: EscalateBody) -> dict:
        try:
            get_sm().get_status(task_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        try:
            return get_hitl().escalate(
                task_id,
                blocker=body.blocker,
                attempted=body.attempted,
                options=body.options,
            )
        except ValueError as exc:
            # Task exists but is not in `blocked`: the only legal source
            # state for escalation.
            raise HTTPException(status_code=409, detail=str(exc))

    return app


# Production entry point for `uvicorn backend.api.main:app`.
app = create_app()
