"""Use cases behind the API: break the system, investigate, decide on a fix."""

import logging
import secrets
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from opspilot.agent.loop import AgentResult, EventType, InvestigationAgent
from opspilot.agent.tools import Toolbox
from opspilot.config import ProviderName, Settings
from opspilot.providers.base import ModelProvider, ProviderError
from opspilot.providers.factory import build_live_provider, provider_status
from opspilot.providers.replay import ReplayProvider
from opspilot.providers.replay_scripts import SCRIPTS
from opspilot.rag.retriever import HybridRetriever, get_retriever
from opspilot.remediation import (
    Series,
    fix_is_correct,
    measured_health,
    recovery_status,
    revealed_minutes,
    timeline,
)
from opspilot.simulator.actions import FixAction
from opspilot.simulator.generator import build_healthy, build_incident
from opspilot.simulator.scenarios import SCENARIOS, SCENARIOS_BY_KEY
from opspilot.store import ConflictError, Row, Store

logger = logging.getLogger(__name__)
LiveProviderFactory = Callable[[Settings, ProviderName], ModelProvider]
AGENT = "agent"


class NotFoundError(Exception):
    """The requested object does not exist."""


class BusyError(Exception):
    """A limit of the public demo has been reached. The message is safe to show."""


class ForbiddenError(Exception):
    """This is switched off here, whatever the client asks for."""


class OpsPilotService:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        live_provider: LiveProviderFactory = build_live_provider,
        retriever: Callable[[], HybridRetriever] = get_retriever,
        slots: threading.BoundedSemaphore | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self._live_provider = live_provider
        self._retriever = retriever
        self._slots = slots  # shared by all sessions of the public demo
        self._stop_flags: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}

    # --- incidents ------------------------------------------------------------------------

    def break_system(self, scenario_key: str | None, actor: str) -> Row:
        key = scenario_key or secrets.choice(SCENARIOS).key
        if key not in SCENARIOS_BY_KEY:
            raise NotFoundError("Unknown scenario.")
        incident_id = self.store.create_incident(key)
        self.store.audit(
            actor, "incident_started", {"alert": SCENARIOS_BY_KEY[key].alert_title}, incident_id
        )
        return self.incident(incident_id)

    def incident(self, incident_id: str) -> Row:
        return self._describe(self._incident_row(incident_id))

    def current_incident(self) -> Row | None:
        row = self.store.latest_incident()
        return self._describe(row) if row else None

    def _incident_row(self, incident_id: str) -> Row:
        row = self.store.incident(incident_id)
        if row is None:
            raise NotFoundError("Unknown incident.")
        return row

    def _series(self, row: Row) -> tuple[Series, int]:
        applied = row["fix_applied_at"]
        applied_at = datetime.fromisoformat(applied) if applied else None
        minutes = revealed_minutes(applied_at, datetime.now(UTC), self.settings.recovery_reveal_s)
        correct = None if row["fix_correct"] is None else bool(row["fix_correct"])
        return timeline(row["scenario_key"], correct, minutes), minutes

    def _describe(self, row: Row) -> Row:
        """Public view of an incident. Never includes the scenario key or whether a fix is right."""
        view = build_incident(row["scenario_key"])
        series, minutes = self._series(row)
        return {
            "id": row["id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "alert": view.alert.model_dump(mode="json"),
            "simulated_now": view.now.isoformat(),
            "health": measured_health(series),
            "recovery": recovery_status(series, row["fix_applied_at"] is not None, minutes),
            "investigations": self.store.investigations(row["id"]),
        }

    def metrics(self, incident_id: str | None) -> Row:
        if incident_id is None:
            view = build_healthy()
            series: Series = {
                service: {metric: list(points) for metric, points in by_metric.items()}
                for service, by_metric in view.metrics.items()
            }
        else:
            row = self._incident_row(incident_id)
            view = build_incident(row["scenario_key"])
            series, _ = self._series(row)
        return {
            "fix_time": view.now.isoformat(),
            "alert_time": view.alert.fired_at.isoformat() if incident_id else None,
            "health": measured_health(series),
            "series": {
                service: {
                    metric: [{"ts": p.ts.isoformat(), "value": p.value} for p in points]
                    for metric, points in by_metric.items()
                }
                for service, by_metric in series.items()
            },
        }

    # --- investigations -------------------------------------------------------------------

    def start_investigation(
        self, incident_id: str, provider_name: ProviderName, misdiagnose: bool, actor: str
    ) -> Row:
        row = self._incident_row(incident_id)
        provider = self._build_provider(provider_name, row["scenario_key"], misdiagnose)
        if self._slots and not self._slots.acquire(blocking=False):
            raise BusyError("Too many investigations are running. Please try again in a minute.")
        try:
            return self._launch(row, provider, actor)
        except BaseException:
            self._release_slot()
            raise

    def _launch(self, row: Row, provider: ModelProvider, actor: str) -> Row:
        incident_id = row["id"]
        investigation_id = self.store.create_investigation(
            incident_id, provider.name, provider.model, provider.is_live
        )
        self.store.audit(
            actor,
            "investigation_started",
            {"provider": provider.name, "model": provider.model, "live": provider.is_live},
            incident_id,
            investigation_id,
        )
        stop = threading.Event()
        started = self.investigation(investigation_id)
        thread = threading.Thread(
            target=self._investigate_and_release,
            args=(incident_id, investigation_id, row["scenario_key"], provider, stop),
            name=investigation_id,
            daemon=True,
        )
        self._stop_flags[investigation_id] = stop
        self._threads[investigation_id] = thread
        thread.start()
        return started

    def _investigate_and_release(
        self,
        incident_id: str,
        investigation_id: str,
        scenario_key: str,
        provider: ModelProvider,
        stop: threading.Event,
    ) -> None:
        try:
            self._investigate(incident_id, investigation_id, scenario_key, provider, stop)
        finally:
            self._release_slot()

    def _release_slot(self) -> None:
        if self._slots:
            self._slots.release()

    @property
    def running(self) -> bool:
        return any(thread.is_alive() for thread in list(self._threads.values()))

    def stop_all(self) -> None:
        for flag in list(self._stop_flags.values()):
            flag.set()

    def _build_provider(
        self, name: ProviderName, scenario_key: str, misdiagnose: bool
    ) -> ModelProvider:
        if name != "replay" and self.settings.public_demo:
            raise ForbiddenError("Live models are switched off in the public demo.")
        if name == "replay":
            return ReplayProvider(SCRIPTS[scenario_key], misdiagnose, self.settings.replay_delay_s)
        if misdiagnose:
            raise ConflictError("The wrong-diagnosis demo is only available in replay mode.")
        status = provider_status(self.settings, name)
        if not status.ready:
            raise ConflictError(status.detail)
        try:
            return self._live_provider(self.settings, name)
        except ProviderError as exc:
            raise ConflictError(str(exc)) from exc

    def _investigate(
        self,
        incident_id: str,
        investigation_id: str,
        scenario_key: str,
        provider: ModelProvider,
        stop: threading.Event,
    ) -> None:
        def emit(event_type: EventType, payload: dict[str, Any]) -> None:
            self.store.add_event(investigation_id, event_type, payload)
            if event_type == "tool_call":
                detail = {k: payload[k] for k in ("tool", "arguments", "purpose")}
            elif event_type == "tool_result":
                detail = {k: payload[k] for k in ("tool", "ok", "summary", "duration_ms")}
            elif event_type == "warning":
                detail = {"message": payload["message"]}
            else:
                return
            self.store.audit(AGENT, event_type, detail, incident_id, investigation_id)

        limit = self.settings.max_investigation_s if self.settings.public_demo else None
        deadline = time.monotonic() + limit if limit else float("inf")

        def should_stop() -> bool:
            return stop.is_set() or time.monotonic() > deadline

        try:
            # The agent gets the observable data only: no key, no spec, no store.
            view = build_incident(scenario_key)
            toolbox = Toolbox(view, self._retriever(), self.settings.tool_timeout_s)
            result = InvestigationAgent(
                provider, toolbox, view, emit, self.settings.max_steps, should_stop
            ).run()
        except Exception as exc:
            logger.exception("Investigation %s crashed", investigation_id)
            result = AgentResult(status="failed", error=f"Internal error: {type(exc).__name__}")
        if result.status == "cancelled" and not stop.is_set():
            result.error = f"The demo allows {limit:.0f} s per investigation."
        action = None
        if result.verified and result.verified.fix_problem is None:
            fix = result.verified.report.proposed_fix
            action = fix.model_dump(include={"action", "service", "deployment_id"})
        self.store.finish_investigation(
            investigation_id, result.status, result.model_dump(mode="json"), action
        )
        detail = {"status": result.status, "error": result.error, "proposed_fix": action}
        self.store.audit(AGENT, "investigation_finished", detail, incident_id, investigation_id)

    def wait(self, investigation_id: str, timeout_s: float) -> None:
        """Block until a background investigation has ended (used by tests)."""
        self._threads[investigation_id].join(timeout_s)

    def stop_investigation(self, investigation_id: str, actor: str) -> None:
        row = self.investigation(investigation_id)
        flag = self._stop_flags.get(investigation_id)
        if row["status"] != "running" or flag is None:
            raise ConflictError("This investigation is not running.")
        flag.set()
        self.store.audit(
            actor, "investigation_stop_requested", {}, row["incident_id"], investigation_id
        )

    def investigation(self, investigation_id: str) -> Row:
        row = self.store.investigation(investigation_id)
        if row is None:
            raise NotFoundError("Unknown investigation.")
        row["is_live"] = bool(row["is_live"])
        row["proposal"] = self.store.proposal_for(investigation_id)
        return row

    # --- approval -------------------------------------------------------------------------

    def _proposal(self, proposal_id: str) -> Row:
        row = self.store.proposal(proposal_id)
        if row is None:
            raise NotFoundError("Unknown proposal.")
        return row

    def approve(self, proposal_id: str, actor: str, note: str) -> Row:
        """The only place in the code base where a fix is applied."""
        proposal = self._proposal(proposal_id)
        incident = self._incident_row(proposal["incident_id"])
        fix = FixAction.model_validate(proposal["action"])
        correct = fix_is_correct(incident["scenario_key"], fix)
        self.store.approve_and_apply(proposal_id, actor, note, correct)
        self.store.audit(
            actor,
            "fix_approved_and_applied",
            {"fix": fix.describe(), "note": note},
            incident["id"],
            proposal["investigation_id"],
        )
        return self.incident(incident["id"])

    def reject(self, proposal_id: str, actor: str, note: str) -> Row:
        proposal = self._proposal(proposal_id)
        self.store.reject(proposal_id, actor, note)
        fix = FixAction.model_validate(proposal["action"])
        self.store.audit(
            actor,
            "fix_rejected",
            {"fix": fix.describe(), "note": note},
            proposal["incident_id"],
            proposal["investigation_id"],
        )
        return self.incident(proposal["incident_id"])
