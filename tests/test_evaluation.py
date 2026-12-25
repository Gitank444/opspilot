import sys

import pytest
from fastapi.testclient import TestClient

from opspilot.agent.loop import AgentResult
from opspilot.config import Settings
from opspilot.evaluation import __main__ as cli
from opspilot.evaluation.report import load_latest, save
from opspilot.evaluation.runner import evaluate
from opspilot.evaluation.scoring import score, summarise
from opspilot.providers.base import ProviderError
from opspilot.rag.retriever import HybridRetriever
from tests.conftest import GROUNDWORK, RELEASE_BUG, FakeProvider, calls, make_report

RIGHT = calls(("submit_report", make_report()))


def test_agent_and_baseline_are_measured(
    retriever: HybridRetriever, settings: Settings, client: TestClient
) -> None:
    assert client.get("/api/evaluation").json() == {
        "status": "not_run",
        "command": "python -m opspilot.evaluation",
    }
    wrong = calls(("submit_report", make_report(affected_service="gateway")))
    provider = FakeProvider(wrong, GROUNDWORK, RIGHT)
    result = evaluate(provider, retriever, settings, [RELEASE_BUG])
    baseline, agent = result.systems["baseline"].summary, result.systems["agent"].summary
    assert (baseline.root_cause_accuracy, baseline.service_accuracy) == (0, 0)
    assert (agent.root_cause_accuracy, agent.service_accuracy, agent.fix_accuracy) == (1, 1, 1)
    assert agent.citation_validity == 1
    assert agent.average_steps == 2
    assert agent.input_tokens == 200
    assert agent.cost_usd is None

    _, markdown = save(result, settings.results_dir)
    text = markdown.read_text(encoding="utf-8")
    assert "| Root-cause accuracy | 0% | 100% |" in text
    assert "| Cost | n/a | n/a |" in text
    assert load_latest(settings.results_dir) == result.model_dump(mode="json")
    assert client.get("/api/evaluation").json()["status"] == "available"


def test_replay_is_refused(
    retriever: HybridRetriever, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="never be evaluated"):
        evaluate(FakeProvider(RIGHT, is_live=False), retriever, settings, [RELEASE_BUG])
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["evaluation"])
    assert cli.main() == 2
    assert not settings.results_dir.exists()


def test_failed_runs_count_as_wrong(retriever: HybridRetriever, settings: Settings) -> None:
    provider = FakeProvider(ProviderError("down"))
    result = evaluate(provider, retriever, settings, [RELEASE_BUG])
    for system in result.systems.values():
        assert system.summary.root_cause_accuracy == 0
        assert system.summary.completion_rate == 0
        assert system.summary.citation_validity is None
        assert system.scenarios[0].error == "down"


def test_right_service_with_wrong_category_is_not_a_root_cause_hit(
    retriever: HybridRetriever, settings: Settings
) -> None:
    provider = FakeProvider(calls(("submit_report", make_report(category="slow_query"))))
    result = evaluate(provider, retriever, settings, [RELEASE_BUG], ("baseline",))
    row = result.systems["baseline"].scenarios[0]
    assert row.service_correct
    assert not row.root_cause_correct


def test_baseline_may_repair_its_format_once(
    retriever: HybridRetriever, settings: Settings
) -> None:
    broken = calls(("submit_report", make_report(confidence=7)))
    provider = FakeProvider(broken, RIGHT)
    system = evaluate(provider, retriever, settings, [RELEASE_BUG], ("baseline",)).systems
    assert system["baseline"].scenarios[0].root_cause_correct
    assert system["baseline"].scenarios[0].steps == 2
    provider = FakeProvider(broken)
    system = evaluate(provider, retriever, settings, [RELEASE_BUG], ("baseline",)).systems
    assert "confidence" in (system["baseline"].scenarios[0].error or "")
    assert len(provider.requests) == 2


def test_summary_averages() -> None:
    rows = [
        score(RELEASE_BUG, AgentResult(status="failed", steps=steps, duration_s=steps))
        for steps in (2, 4)
    ]
    summary = summarise(rows)
    assert summary.average_steps == 3
    assert summary.average_latency_s == 3
