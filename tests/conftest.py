from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from opspilot.agent.tools import Toolbox
from opspilot.api.app import create_app
from opspilot.config import Settings
from opspilot.providers.base import Message, ModelResponse, ToolCall, ToolDefinition, Usage
from opspilot.rag.embeddings import LsaEmbedder
from opspilot.rag.retriever import HybridRetriever
from opspilot.service import OpsPilotService
from opspilot.simulator.generator import build_incident
from opspilot.store import Store

# The payments release bug. DEP-4417 is the cause, DEP-4423 is harmless.
RELEASE_BUG = "drill-3a7c"
INJECTION = "drill-1b95"

Turn = ModelResponse | Exception | Callable[[list[Message]], ModelResponse]


def calls(*items: tuple[str, dict[str, Any]]) -> ModelResponse:
    return ModelResponse(
        tool_calls=[
            ToolCall(id=f"c{i}", name=name, arguments=arguments)
            for i, (name, arguments) in enumerate(items)
        ],
        usage=Usage(input_tokens=100, output_tokens=10),
    )


def make_report(**overrides: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "root_cause": "Release DEP-4417 broke amount parsing in payments.",
        "category": "bad_deployment",
        "affected_service": "payments",
        "confidence": 0.9,
        "evidence": [
            {"citation_id": "DEP-4417", "claim": "The diff changes the failing line."},
            {"citation_id": "DEP-4423", "claim": "The other release only changes caching."},
        ],
        "rejected_hypotheses": [{"hypothesis": "gateway is broken", "reason": "only relays"}],
        "proposed_fix": {
            "action": "rollback_deployment",
            "service": "payments",
            "deployment_id": "DEP-4417",
            "rationale": "Restores the old parsing.",
        },
    }
    return report | overrides


# Enough investigation to pass the quality gate for `make_report()`.
GROUNDWORK = calls(
    ("search_logs", {"level": "ERROR"}),
    ("list_deployments", {}),
    ("get_diff", {"deployment_id": "DEP-4417"}),
)


class FakeProvider:
    """A mocked LLM that plays a list of turns and records what it was sent."""

    name = "fake"
    model = "fake-model"

    def __init__(self, *turns: Turn, is_live: bool = True) -> None:
        self.is_live = is_live
        self._turns = list(turns)
        self.requests: list[list[Message]] = []
        self.forced: list[str | None] = []

    def complete(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolDefinition],
        force_tool: str | None = None,
    ) -> ModelResponse:
        self.requests.append([m.model_copy(deep=True) for m in messages])
        self.forced.append(force_tool)
        turn = self._turns.pop(0) if len(self._turns) > 1 else self._turns[0]
        if isinstance(turn, Exception):
            raise turn
        return turn(messages) if callable(turn) else turn


@pytest.fixture(scope="session")
def retriever() -> HybridRetriever:
    return HybridRetriever(LsaEmbedder())


@pytest.fixture
def toolbox(retriever: HybridRetriever) -> Toolbox:
    return Toolbox(build_incident(RELEASE_BUG), retriever)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        provider="replay",
        anthropic_api_key=None,
        embeddings="lsa",
        replay_delay_s=0,
        recovery_reveal_s=0,
        data_dir=tmp_path / "data",
        results_dir=tmp_path / "results",
    )


@pytest.fixture
def service(settings: Settings, retriever: HybridRetriever) -> OpsPilotService:
    store = Store(settings.data_dir / "test.db")
    return OpsPilotService(settings, store, retriever=lambda: retriever)


@pytest.fixture
def client(service: OpsPilotService) -> Iterator[TestClient]:
    with TestClient(create_app(service)) as test_client:
        yield test_client


def run_replay(
    service: OpsPilotService, key: str = RELEASE_BUG, misdiagnose: bool = False
) -> tuple[str, dict[str, Any]]:
    """Break the system, replay an investigation and return the incident ID and the result."""
    incident_id = service.break_system(key, "tester")["id"]
    investigation = service.start_investigation(incident_id, "replay", misdiagnose, "tester")
    service.wait(investigation["id"], 30)
    return incident_id, service.investigation(investigation["id"])
