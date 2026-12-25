"""HTTP API. The dashboard and any other client talk to OpsPilot only through these routes."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from opspilot import __version__
from opspilot.api.limits import BodyLimit
from opspilot.config import ProviderName, Settings, get_settings
from opspilot.evaluation.report import EVAL_COMMAND, load_latest
from opspilot.providers.factory import ProviderStatus, provider_status
from opspilot.service import BusyError, ForbiddenError, NotFoundError, OpsPilotService
from opspilot.sessions import SessionError, SessionManager
from opspilot.simulator.scenarios import SCENARIOS
from opspilot.simulator.topology import TOPOLOGY
from opspilot.store import ConflictError, Store

POLL_INTERVAL_S = 0.15
# Short, so a waiting dashboard page can react to clicks between two agent steps.
HEARTBEAT_S = 1.0
SWEEP_INTERVAL_S = 30.0
SessionHeader = Annotated[str | None, Header(max_length=100)]
Actor = Annotated[str, Field(min_length=1, max_length=60, pattern=r"\S")]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BreakRequest(_Body):
    scenario_key: str | None = Field(default=None, max_length=60)
    actor: Actor = "operator"


class InvestigateRequest(_Body):
    provider: ProviderName
    misdiagnose: bool = False
    actor: Actor = "operator"


class ActorRequest(_Body):
    actor: Actor = "operator"


class DecisionRequest(_Body):
    actor: Actor
    note: str = Field(default="", max_length=500)


def _service(request: Request, x_opspilot_session: SessionHeader = None) -> OpsPilotService:
    """The backend of the caller. In the public demo that is their own session, or nothing."""
    sessions: SessionManager | None = request.app.state.sessions
    if sessions is not None:
        return sessions.get(x_opspilot_session)
    service: OpsPilotService = request.app.state.service
    return service


Service = Annotated[OpsPilotService, Depends(_service)]
_STATUS_CODES: dict[type[Exception], int] = {
    SessionError: 401,
    ForbiddenError: 403,
    NotFoundError: 404,
    ConflictError: 409,
    BusyError: 429,
}


async def _known_error(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, _STATUS_CODES[type(exc)])


async def _unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
    # The server log has the traceback.
    return JSONResponse({"detail": "Something went wrong. Please try again."}, 500)


def create_app(
    service: OpsPilotService | None = None,
    sessions: SessionManager | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Local mode has one service. The public demo has one per visitor session."""
    if service is None and sessions is None:
        settings = settings or get_settings()
        if settings.public_demo:
            sessions = SessionManager(settings)
        else:
            service = OpsPilotService(settings, Store(settings.data_dir / "opspilot.db"))
    owner = service if sessions is None else sessions
    assert owner is not None  # noqa: S101 - narrows the type
    config = owner.settings

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if service is not None:
            service.store.interrupt_running()
        if sessions is None:
            yield
            return
        sweeper = asyncio.create_task(_sweep(sessions))
        yield
        sweeper.cancel()
        sessions.shutdown()

    app = FastAPI(title="OpsPilot", version=__version__, lifespan=lifespan)
    app.state.service, app.state.sessions = service, sessions
    app.add_middleware(BodyLimit)
    for error in _STATUS_CODES:
        app.add_exception_handler(error, _known_error)
    app.add_exception_handler(Exception, _unexpected_error)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "public_demo": config.public_demo}

    @app.post("/api/sessions", status_code=201)
    def open_session() -> dict[str, str]:
        if sessions is None:
            raise NotFoundError("Sessions exist only in the public demo.")
        return {"session_id": sessions.create()}

    @app.delete("/api/sessions", status_code=204)
    def close_session(x_opspilot_session: SessionHeader = None) -> None:
        if sessions is not None and x_opspilot_session:
            sessions.close(x_opspilot_session)

    @app.get("/api/providers")
    def providers() -> dict[str, Any]:
        names: tuple[ProviderName, ...] = ("replay", "ollama", "anthropic")
        if config.public_demo:
            names = ("replay",)
        statuses: list[ProviderStatus] = [provider_status(config, n) for n in names]
        return {"default": config.provider, "providers": statuses}

    @app.get("/api/topology")
    def topology() -> dict[str, Any]:
        return {name: info._asdict() for name, info in TOPOLOGY.items()}

    @app.get("/api/scenarios")
    def scenarios() -> list[dict[str, str]]:
        """Only the symptom is public. Fault types would give the answer away."""
        return [{"key": s.key, "title": s.alert_title} for s in SCENARIOS]

    @app.post("/api/incidents", status_code=201)
    def break_system(svc: Service, body: BreakRequest) -> dict[str, Any]:
        return svc.break_system(body.scenario_key, body.actor)

    @app.get("/api/incidents/current")
    def current_incident(svc: Service) -> dict[str, Any] | None:
        return svc.current_incident()

    @app.get("/api/incidents/{incident_id}")
    def incident(svc: Service, incident_id: str) -> dict[str, Any]:
        return svc.incident(incident_id)

    @app.get("/api/metrics")
    def metrics(svc: Service, incident_id: str | None = None) -> dict[str, Any]:
        return svc.metrics(incident_id)

    @app.post("/api/incidents/{incident_id}/investigations", status_code=202)
    def investigate(svc: Service, incident_id: str, body: InvestigateRequest) -> dict[str, Any]:
        return svc.start_investigation(incident_id, body.provider, body.misdiagnose, body.actor)

    @app.get("/api/investigations/{investigation_id}")
    def investigation(svc: Service, investigation_id: str) -> dict[str, Any]:
        return svc.investigation(investigation_id)

    @app.get("/api/investigations/{investigation_id}/events")
    def events(
        svc: Service, investigation_id: str, after: Annotated[int, Query(ge=0)] = 0
    ) -> list[Any]:
        svc.investigation(investigation_id)
        return svc.store.events(investigation_id, after)

    @app.get("/api/investigations/{investigation_id}/stream")
    async def stream(
        svc: Service,
        investigation_id: str,
        request: Request,
        after: Annotated[int, Query(ge=0)] = 0,
        last_event_id: Annotated[str | None, Header()] = None,
    ) -> StreamingResponse:
        """Server-Sent Events. Reconnecting with the last seen ID resumes without loss."""
        svc.investigation(investigation_id)
        if last_event_id is not None:
            if not last_event_id.isdecimal():
                raise HTTPException(400, "Last-Event-ID must be a number.")
            after = int(last_event_id)
        return StreamingResponse(
            _event_stream(svc, request, investigation_id, after),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/investigations/{investigation_id}/stop", status_code=202)
    def stop(svc: Service, investigation_id: str, body: ActorRequest) -> dict[str, str]:
        svc.stop_investigation(investigation_id, body.actor)
        return {"status": "stopping"}

    @app.post("/api/proposals/{proposal_id}/approve")
    def approve(svc: Service, proposal_id: str, body: DecisionRequest) -> dict[str, Any]:
        return svc.approve(proposal_id, body.actor, body.note)

    @app.post("/api/proposals/{proposal_id}/reject")
    def reject(svc: Service, proposal_id: str, body: DecisionRequest) -> dict[str, Any]:
        return svc.reject(proposal_id, body.actor, body.note)

    @app.get("/api/audit")
    def audit(
        svc: Service,
        incident_id: str | None = None,
        limit: Annotated[int, Query(ge=1, le=2000)] = 500,
    ) -> list[Any]:
        return svc.store.audit_entries(incident_id, limit)

    @app.get("/api/evaluation")
    def evaluation() -> dict[str, Any]:
        latest = load_latest(config.results_dir)
        if latest is None:
            return {"status": "not_run", "command": EVAL_COMMAND}
        return {"status": "available", "command": EVAL_COMMAND, "results": latest}

    return app


async def _sweep(sessions: SessionManager) -> None:
    while True:
        await asyncio.sleep(SWEEP_INTERVAL_S)
        await asyncio.to_thread(sessions.sweep)


async def _event_stream(
    svc: OpsPilotService, request: Request, investigation_id: str, after: int
) -> AsyncIterator[str]:
    idle = 0.0
    while not await request.is_disconnected():
        # Read the status first: events written before the final status are never missed.
        row = await asyncio.to_thread(svc.investigation, investigation_id)
        events = await asyncio.to_thread(svc.store.events, investigation_id, after)
        for event in events:
            after = event["seq"]
            yield f"id: {after}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"
        if row["status"] != "running":
            yield f"event: done\ndata: {json.dumps({'status': row['status']})}\n\n"
            return
        idle = 0.0 if events else idle + POLL_INTERVAL_S
        if idle >= HEARTBEAT_S:
            idle = 0.0
            yield ": keep-alive\n\n"
        await asyncio.sleep(POLL_INTERVAL_S)
