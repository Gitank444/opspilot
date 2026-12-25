"""Proof that the agent cannot reach the labelled answer."""

import ast
import json
from pathlib import Path
from typing import Any

import pytest

import opspilot
from opspilot.agent.tools import Toolbox
from opspilot.rag.retriever import HybridRetriever
from opspilot.service import OpsPilotService
from opspilot.simulator.generator import build_incident
from opspilot.simulator.models import SERVICES, IncidentView
from opspilot.simulator.scenarios import SCENARIOS, ScenarioSpec
from opspilot.vault.ground_truth import GROUND_TRUTH
from tests.conftest import FakeProvider, calls, run_replay

PACKAGE = Path(opspilot.__file__).parent
ANSWER_MODULES = ("opspilot.vault", "opspilot.simulator.scenarios", "opspilot.providers.replay")
# Everything that runs while a live model investigates.
AGENT_ENTRY_POINTS = (
    "opspilot.agent.loop",
    "opspilot.agent.tools",
    "opspilot.agent.citations",
    "opspilot.rag.retriever",
    "opspilot.providers.ollama",
    "opspilot.providers.anthropic_provider",
)
ALL = pytest.mark.parametrize("spec", SCENARIOS, ids=lambda s: s.key)


def _source(module: str) -> Path | None:
    path = PACKAGE.parent.joinpath(*module.split("."))
    return next((p for p in (path.with_suffix(".py"), path / "__init__.py") if p.exists()), None)


def _reachable_modules(entry: str) -> set[str]:
    """Follow imports through the source, including imports inside functions."""
    seen: set[str] = set()
    queue = [entry]
    while queue:
        module = queue.pop()
        path = _source(module)
        if module in seen or path is None or not module.startswith("opspilot"):
            continue
        seen.add(module)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                queue += [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                queue += [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
    return seen


@pytest.mark.parametrize("entry", AGENT_ENTRY_POINTS)
def test_agent_code_cannot_import_the_answers(entry: str) -> None:
    reachable = _reachable_modules(entry)
    assert entry in reachable
    leaks = {m for m in reachable if m.startswith(ANSWER_MODULES)}
    assert not leaks


def test_import_walker_would_notice_a_leak() -> None:
    assert "opspilot.vault.ground_truth" in _reachable_modules("opspilot.evaluation.scoring")


def test_view_has_only_observable_fields() -> None:
    assert set(IncidentView.model_fields) == {
        "alert",
        "window_start",
        "now",
        "logs",
        "metrics",
        "deployments",
    }


def _everything_tools_can_return(view: IncidentView, retriever: HybridRetriever) -> str:
    toolbox = Toolbox(view, retriever)
    outputs: list[Any] = [
        toolbox.run("get_dependencies", {}),
        toolbox.run("list_deployments", {}),
        *(toolbox.run("get_diff", {"deployment_id": d.id}) for d in view.deployments),
        *(
            toolbox.run("search_logs", {"service": s, "level": level, "limit": 20})
            for s in SERVICES
            for level in ("INFO", "WARN", "ERROR")
        ),
        *(toolbox.run("query_metrics", {"service": s}) for s in SERVICES),
        *(toolbox.run("query_metrics", {"service": s, "metric": "cpu_pct"}) for s in SERVICES),
        toolbox.run("get_diff", {"deployment_id": "DEP-0000"}),  # error messages count too
        toolbox.run("no_such_tool", {}),
    ]
    return json.dumps([[o.summary, o.data] for o in outputs]) + view.model_dump_json()


@ALL
def test_nothing_the_agent_sees_contains_the_answer(
    spec: ScenarioSpec, retriever: HybridRetriever
) -> None:
    truth = GROUND_TRUTH[spec.key]
    visible = _everything_tools_can_return(build_incident(spec.key), retriever).lower()
    for secret in (spec.key, truth.category, truth.category.replace("_", " "), truth.summary):
        assert secret.lower() not in visible
    for marker in ("ground_truth", "scenario", "red herring", "decoy", "fix_correct"):
        assert marker not in visible


def test_keys_and_titles_do_not_hint_at_the_fault() -> None:
    words = {w for t in GROUND_TRUTH.values() for w in t.category.split("_") if len(w) > 3}
    words -= {"slow"}  # a symptom that any alert may mention
    for spec in SCENARIOS:
        public = f"{spec.key} {spec.alert_title}".lower()
        assert not {w for w in words if w in public}, public


def test_messages_sent_to_the_model_do_not_contain_the_key(
    service: OpsPilotService, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider(calls(("list_deployments", {})), calls(("get_dependencies", {})))
    monkeypatch.setattr(service, "_build_provider", lambda *_: provider)
    _, investigation = run_replay(service)
    sent = json.dumps([[m.model_dump(mode="json") for m in r] for r in provider.requests])
    assert "drill-" not in sent
    assert "INC-" not in sent
    assert investigation["status"] == "inconclusive"


def test_public_api_does_not_reveal_the_answer(service: OpsPilotService) -> None:
    incident_id, _ = run_replay(service)
    public = json.dumps([service.incident(incident_id), service.metrics(incident_id)])
    assert "drill-" not in public
    assert "correct" not in public
