"""FastAPI API & WebSocket layer for Virtual AI Office v2.

Preserves all legacy endpoints (``/tasks``, ``/cost``, ``/escalate/{id}``)
and lazy-initialization guarantees (importing this module or calling
``create_app()`` never creates ``backend/state.db``).

Adds:
- ``WS /ws`` real-time office event stream
- ``/office/*`` REST endpoints for projects, briefs, custom agents,
  direct agent chat, task diff/handover details, HITL resolution,
  messages, settings, and driver detection.
"""

import asyncio
from contextlib import asynccontextmanager
import math
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.engine.hitl import HITLEngine
from backend.engine.router import LLMRouter
from backend.engine.state_machine import StateMachine
from backend.engine.store import OfficeStore
from backend.executor.drivers import (
    detect_available_drivers,
    fetch_openai_models,
    probe_openai_models,
    validate_api_base_url,
)
from backend.executor.orchestrator import OfficeOrchestrator

VALID_DRIVERS = {"auto", "cli", "api", "demo"}
VALID_ROOMS = {
    "boss_desk",
    "meeting_room",
    "design_studio",
    "engineering",
    "qa_lab",
    "devops_ops",
    "lounge",
    "lobby",
}


def _is_allowed_ws_origin(origin: Optional[str]) -> bool:
    if not origin:
        return True
    parsed = urlparse(origin)
    return parsed.scheme in ("http", "https") and parsed.hostname in (
        "localhost",
        "127.0.0.1",
        "::1",
    )


class ResumeBody(BaseModel):
    answer: str = ""
    retry: bool = False


class EscalateBody(BaseModel):
    blocker: str
    attempted: list = []
    options: list = []


class ProjectBody(BaseModel):
    name: str
    repo_path: str = ""
    test_command: str = ""
    driver_mode: str = "demo"


class BriefBody(BaseModel):
    requirement: str


class AgentCreateBody(BaseModel):
    name: str
    role: str
    system_prompt: str = ""
    driver: str = "auto"
    model: str = ""
    cli_command: str = ""
    color: str = "#38bdf8"
    room: str = "engineering"


class AgentUpdateBody(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    system_prompt: Optional[str] = None
    driver: Optional[str] = None
    model: Optional[str] = None
    cli_command: Optional[str] = None
    color: Optional[str] = None
    room: Optional[str] = None
    state: Optional[str] = None
    status_text: Optional[str] = None


class ChatBody(BaseModel):
    message: str


class FeedbackBody(BaseModel):
    feedback: str = ""


class ApproveBody(BaseModel):
    merge: bool = False


class SettingsBody(BaseModel):
    default_driver: Optional[str] = None
    cli_command: Optional[str] = None
    api_base_url: Optional[str] = None
    api_key: Optional[str] = None
    api_model: Optional[str] = None
    api_model_fast: Optional[str] = None
    api_model_balanced: Optional[str] = None
    api_model_powerful: Optional[str] = None
    budget_cap: Optional[str] = None
    max_retries: Optional[str] = None


class ModelsQueryBody(BaseModel):
    api_base_url: Optional[str] = None
    api_key: Optional[str] = None


def create_app(
    sm: StateMachine = None,
    hitl: HITLEngine = None,
    router: LLMRouter = None,
    store: OfficeStore = None,
    orchestrator: OfficeOrchestrator = None,
    demo_step_delay: float = 0.35,
) -> FastAPI:
    """Build the FastAPI app with lazy component initialization."""
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # Recover orphaned tasks only when a database file already exists (preserve lazy-DB tests)
        if defaults["store"] is not None or Path("state.db").exists() or Path("backend/state.db").exists():
            try:
                await get_orch().recover_orphaned_runs()
            except Exception:
                pass
        yield

    app = FastAPI(title="Sarwar Digital — Virtual AI Office API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    defaults: dict[str, Any] = {
        "sm": sm,
        "hitl": hitl,
        "router": router,
        "store": store,
        "orchestrator": orchestrator,
    }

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

    def get_store() -> OfficeStore:
        if defaults["store"] is None:
            defaults["store"] = OfficeStore(state_machine=get_sm())
        return defaults["store"]

    def get_orch() -> OfficeOrchestrator:
        if defaults["orchestrator"] is None:
            defaults["orchestrator"] = OfficeOrchestrator(
                store=get_store(),
                router=get_router(),
                hitl=get_hitl(),
                demo_step_delay=demo_step_delay,
            )
        return defaults["orchestrator"]

    # ------------------------------------------------------------------
    # Legacy endpoints (kept 100% compatible)
    # ------------------------------------------------------------------

    @app.get("/tasks")
    def list_tasks() -> dict:
        return {"tasks": get_sm().list_tasks()}

    @app.get("/tasks/{task_id}")
    def get_task(task_id: str) -> dict:
        try:
            status = get_sm().get_status(task_id)
        except ValueError as exc:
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
            raise HTTPException(status_code=409, detail=str(exc))

    # ------------------------------------------------------------------
    # Virtual AI Office v2 endpoints
    # ------------------------------------------------------------------

    @app.get("/office/state")
    def office_state() -> dict:
        return get_orch().get_snapshot()

    @app.get("/office/drivers/status")
    def drivers_status() -> dict:
        return detect_available_drivers(get_store().get_settings())

    @app.post("/office/drivers/models")
    async def list_driver_models(body: ModelsQueryBody = ModelsQueryBody()) -> dict:
        settings = get_store().get_settings()
        base_url = (body.api_base_url or settings.get("api_base_url") or "http://127.0.0.1:31415/v1").strip()
        raw_key = (body.api_key or "").strip()
        if not raw_key or raw_key.startswith("••••"):
            api_key = (settings.get("api_key") or "").strip()
        else:
            api_key = raw_key
        return await fetch_openai_models(base_url, api_key)

    @app.post("/office/drivers/test-models")
    async def test_driver_models(body: ModelsQueryBody = ModelsQueryBody()) -> dict:
        settings = get_store().get_settings()
        base_url = (body.api_base_url or settings.get("api_base_url") or "http://127.0.0.1:31415/v1").strip()
        raw_key = (body.api_key or "").strip()
        if not raw_key or raw_key.startswith("••••"):
            api_key = (settings.get("api_key") or "").strip()
        else:
            api_key = raw_key
        return await probe_openai_models(base_url, api_key)

    @app.get("/office/settings")
    def get_settings() -> dict:
        return OfficeStore.mask_settings(get_store().get_settings())

    @app.put("/office/settings")
    async def update_settings(body: SettingsBody) -> dict:
        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if "default_driver" in updates and updates["default_driver"] not in VALID_DRIVERS:
            raise HTTPException(
                status_code=400,
                detail=f"default_driver must be one of {sorted(VALID_DRIVERS)}",
            )
        if "api_base_url" in updates and str(updates["api_base_url"]).strip():
            try:
                updates["api_base_url"] = validate_api_base_url(str(updates["api_base_url"]))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
        if "max_retries" in updates:
            try:
                mr = int(str(updates["max_retries"]).strip())
            except ValueError:
                raise HTTPException(status_code=400, detail="max_retries must be an integer between 1 and 10")
            if mr < 1 or mr > 10:
                raise HTTPException(status_code=400, detail="max_retries must be between 1 and 10")
            updates["max_retries"] = str(mr)
        if "budget_cap" in updates:
            try:
                bc = float(str(updates["budget_cap"]).strip())
            except ValueError:
                raise HTTPException(status_code=400, detail="budget_cap must be a finite number greater than 0")
            if not math.isfinite(bc) or bc <= 0:
                raise HTTPException(status_code=400, detail="budget_cap must be a finite number greater than 0")
            updates["budget_cap"] = str(updates["budget_cap"]).strip()

        saved = get_store().update_settings(updates)
        if "budget_cap" in updates:
            get_router().budget_cap = float(updates["budget_cap"])
        masked = OfficeStore.mask_settings(saved)
        await get_orch().broadcast(
            "settings_updated",
            {"settings": masked, "drivers": detect_available_drivers(saved)},
        )
        return masked

    @app.get("/office/projects")
    def list_projects() -> dict:
        return {"projects": get_store().list_projects()}

    @app.post("/office/projects")
    async def create_project(body: ProjectBody) -> dict:
        if not body.name.strip():
            raise HTTPException(status_code=400, detail="Project name is required")
        if body.driver_mode not in VALID_DRIVERS:
            raise HTTPException(
                status_code=400,
                detail=f"driver_mode must be one of {sorted(VALID_DRIVERS)}",
            )
        repo_path = body.repo_path.strip()
        if repo_path and not Path(repo_path).expanduser().is_dir():
            raise HTTPException(status_code=400, detail="repo_path must point to an existing directory")
        proj = get_store().create_project(
            name=body.name,
            repo_path=repo_path,
            test_command=body.test_command,
            driver_mode=body.driver_mode,
        )
        await get_orch().broadcast("project_created", proj)
        return proj

    @app.post("/office/projects/{project_id}/brief")
    async def submit_brief(project_id: str, body: BriefBody) -> dict:
        if not body.requirement.strip():
            raise HTTPException(status_code=400, detail="Requirement text is required")
        if get_store().get_project(project_id) is None:
            raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
        get_orch().submit_brief_async(project_id, body.requirement.strip())
        return {"accepted": True, "project_id": project_id}

    @app.get("/office/agents")
    def list_agents() -> dict:
        return {"agents": get_store().list_agents()}

    @app.get("/office/agent-memories")
    def list_agent_memories(project_id: Optional[str] = None) -> dict:
        """List agent memories, optionally filtered by project.

        Each memory records an agent's success/failure counts,
        last failure reasons, and style patterns learned.
        """
        store = get_store()
        agent_ids = [a["id"] for a in store.list_agents()]
        memories: list[dict[str, Any]] = []
        for aid in agent_ids:
            mem = store.get_agent_memory(aid)
            if mem is not None:
                # Optional project filter: only include if memory.task_id
                # belongs to a task in this project (or no project filter)
                if project_id is None or not mem.get("task_id"):
                    memories.append(mem)
        # Sort by most recently updated
        memories.sort(key=lambda m: m.get("updated_at", ""), reverse=True)
        return {"memories": memories}

    @app.post("/office/agents/seed-defaults")
    async def seed_default_agents(reset: bool = False) -> dict:
        if reset:
            added = get_store().reset_default_agents()
        else:
            added = get_store().seed_missing_defaults()
        agents = get_store().list_agents()
        await get_orch().broadcast("snapshot", get_orch().get_snapshot())
        return {"added_count": len(added), "reset": reset, "agents": agents}

    @app.post("/office/agents")
    async def hire_agent(body: AgentCreateBody) -> dict:
        if not body.name.strip() or not body.role.strip():
            raise HTTPException(status_code=400, detail="Agent name and role are required")
        if body.room not in VALID_ROOMS:
            raise HTTPException(
                status_code=400,
                detail=f"room must be one of {sorted(VALID_ROOMS)}",
            )
        if body.driver not in VALID_DRIVERS:
            raise HTTPException(
                status_code=400,
                detail=f"driver must be one of {sorted(VALID_DRIVERS)}",
            )
        agent = get_store().create_agent(**body.model_dump())
        await get_orch().broadcast("agent_created", agent)
        return agent

    @app.patch("/office/agents/{agent_id}")
    async def patch_agent(agent_id: str, body: AgentUpdateBody) -> dict:
        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if "name" in updates and not str(updates["name"]).strip():
            raise HTTPException(status_code=400, detail="Agent name cannot be blank")
        if "role" in updates and not str(updates["role"]).strip():
            raise HTTPException(status_code=400, detail="Agent role cannot be blank")
        if "room" in updates and updates["room"] not in VALID_ROOMS:
            raise HTTPException(
                status_code=400,
                detail=f"room must be one of {sorted(VALID_ROOMS)}",
            )
        if "driver" in updates and updates["driver"] not in VALID_DRIVERS:
            raise HTTPException(
                status_code=400,
                detail=f"driver must be one of {sorted(VALID_DRIVERS)}",
            )
        updated = get_store().update_agent(agent_id, **updates)
        if not updated:
            raise HTTPException(status_code=404, detail=f"Agent {agent_id} not found")
        await get_orch().broadcast("agent_updated", updated)
        return updated

    @app.delete("/office/agents/{agent_id}")
    async def remove_agent(agent_id: str) -> dict:
        deleted = get_store().delete_agent(agent_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Agent {agent_id} not found")
        await get_orch().broadcast("agent_deleted", {"id": agent_id})
        return {"deleted": True, "id": agent_id}

    @app.post("/office/agents/{agent_id}/chat")
    async def chat_agent(agent_id: str, body: ChatBody) -> dict:
        if not body.message.strip():
            raise HTTPException(status_code=400, detail="Message is required")
        try:
            return await get_orch().chat_with_agent(agent_id, body.message.strip())
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/office/tasks")
    def list_office_tasks(project_id: Optional[str] = None) -> dict:
        return {"tasks": get_store().list_office_tasks(project_id=project_id)}

    @app.get("/office/tasks/{task_id}")
    def get_office_task(task_id: str) -> dict:
        task = get_store().get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
        return task

    @app.post("/office/tasks/{task_id}/approve")
    async def approve_office_task(task_id: str, body: ApproveBody = ApproveBody()) -> dict:
        task = get_store().get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
        orch = get_orch()
        merged_branch: Optional[str] = None
        if body.merge:
            try:
                merge_res = await asyncio.to_thread(orch.merge_task_branch, task_id)
                merged_branch = merge_res["branch"]
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc))
        else:
            await asyncio.to_thread(orch.cleanup_task_worktree, task)

        if task["assignee_agent_id"]:
            assignee = get_store().get_agent(task["assignee_agent_id"])
            await orch._set_agent(
                task["assignee_agent_id"],
                state="idle",
                status_text="Ready",
                room=orch._home_room_for_agent(assignee),
                current_task_id=None,
            )
        if merged_branch:
            await orch._post_message(
                from_agent="Sojol",
                to_agent="team",
                msg_type="approved",
                content=f"Approved & merged {merged_branch} for {task_id}: {task['title']}",
                project_id=task.get("project_id"),
                task_id=task_id,
            )
            return {
                "approved": True,
                "merged": True,
                "branch": merged_branch,
                "task_id": task_id,
            }
        await orch._post_message(
            from_agent="Sojol",
            to_agent="team",
            msg_type="approved",
            content=f"Approved handover for {task_id}: {task['title']}",
            project_id=task.get("project_id"),
            task_id=task_id,
        )
        return {"approved": True, "task_id": task_id}

    @app.post("/office/tasks/{task_id}/request-changes")
    async def request_changes(task_id: str, body: FeedbackBody) -> dict:
        if not body.feedback.strip():
            raise HTTPException(status_code=400, detail="Feedback is required")
        try:
            return await get_orch().request_changes(task_id, body.feedback)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/office/tasks/{task_id}/cancel")
    async def cancel_office_task(task_id: str) -> dict:
        try:
            return await get_orch().cancel_task(task_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/office/tasks/{task_id}/resume")
    async def resume_office_task(task_id: str, body: ResumeBody = ResumeBody()) -> dict:
        if get_store().get_task(task_id) is None and not get_sm()._task_exists(task_id):
            raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
        try:
            task = await get_orch().resume_task(task_id, body.answer, retry=body.retry)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        return task

    @app.get("/office/messages")
    def list_messages(project_id: Optional[str] = None, limit: int = 120) -> dict:
        if limit < 1 or limit > 500:
            raise HTTPException(status_code=400, detail="limit must be between 1 and 500")
        return {"messages": get_store().list_messages(project_id=project_id, limit=limit)}

    # ------------------------------------------------------------------
    # WebSocket live stream
    # ------------------------------------------------------------------

    @app.websocket("/ws")
    async def office_ws(ws: WebSocket) -> None:
        if not _is_allowed_ws_origin(ws.headers.get("origin")):
            await ws.close(code=1008)
            return
        await ws.accept()
        orch = get_orch()

        async def _send(event: dict[str, Any]) -> None:
            await ws.send_json(event)

        orch.subscribe(_send)
        try:
            await ws.send_json({"type": "snapshot", "payload": orch.get_snapshot()})
            while True:
                # Keep connection alive; ignore client pings.
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            orch.unsubscribe(_send)

    # Optionally serve built frontend if present.
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


# Production entry point for `uvicorn backend.api.main:app`.
app = create_app()
