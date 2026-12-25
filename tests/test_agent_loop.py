from typing import Any

import pytest

from opspilot.agent.loop import AgentResult, InvestigationAgent
from opspilot.agent.tools import Toolbox
from opspilot.providers.base import ModelResponse, ProviderError
from opspilot.providers.replay import ReplayProvider
from opspilot.providers.replay_scripts import SCRIPTS
from opspilot.rag.retriever import HybridRetriever
from opspilot.simulator.generator import build_incident
from opspilot.vault.ground_truth import GROUND_TRUTH, fix_is_correct
from tests.conftest import GROUNDWORK, RELEASE_BUG, FakeProvider, calls, make_report

Events = list[tuple[str, dict[str, Any]]]


def investigate(
    provider: FakeProvider, toolbox: Toolbox, max_steps: int = 8, **kwargs: Any
) -> tuple[AgentResult, Events]:
    events: Events = []
    agent = InvestigationAgent(
        provider,
        toolbox,
        build_incident(RELEASE_BUG),
        lambda kind, payload: events.append((kind, payload)),
        max_steps=max_steps,
        retry_wait_s=0,
        **kwargs,
    )
    return agent.run(), events


def warnings(events: Events) -> list[str]:
    return [p["message"] for kind, p in events if kind == "warning"]


def submit(**overrides: Any) -> ModelResponse:
    return calls(("submit_report", make_report(**overrides)))


def test_complete_investigation(toolbox: Toolbox) -> None:
    hypothesis = calls(
        (
            "update_hypothesis",
            {"hypothesis_id": "H1", "statement": "Bad release", "status": "supported"},
        )
    )
    result, events = investigate(FakeProvider(GROUNDWORK, hypothesis, submit()), toolbox)
    assert result.status == "completed"
    assert result.steps == 3
    assert result.tool_calls == 3
    assert result.usage.input_tokens == 300
    assert result.verified
    assert result.verified.citation_validity == 1
    assert [k for k, _ in events if k != "step"] == [
        *["tool_call", "tool_result"] * 3,
        "hypothesis",
        "report",
    ]


def test_tool_output_is_marked_as_untrusted(toolbox: Toolbox) -> None:
    provider = FakeProvider(GROUNDWORK, submit())
    investigate(provider, toolbox)
    outputs = provider.requests[1][-1].tool_outputs
    assert all(o.content.startswith("<untrusted_data>") for o in outputs)


def test_step_limit_ends_without_inventing_a_report(toolbox: Toolbox) -> None:
    provider = FakeProvider(calls(("get_dependencies", {})))
    result, _ = investigate(provider, toolbox, max_steps=5)
    assert result.status == "inconclusive"
    assert result.verified is None
    assert result.steps == len(provider.requests) == 5
    assert provider.forced == [None, None, None, "submit_report", "submit_report"]


def test_text_without_tool_call_is_corrected(toolbox: Toolbox) -> None:
    provider = FakeProvider(ModelResponse(text="I think it is DNS."), GROUNDWORK, submit())
    result, events = investigate(provider, toolbox)
    assert result.status == "completed"
    assert result.malformed_outputs == 1
    assert "without a valid tool call" in warnings(events)[0]


def test_endless_text_fails(toolbox: Toolbox) -> None:
    result, _ = investigate(FakeProvider(ModelResponse(text="hmm")), toolbox)
    assert result.status == "failed"
    assert result.steps == 3


def test_invalid_report_is_returned_to_the_model(toolbox: Toolbox) -> None:
    provider = FakeProvider(GROUNDWORK, submit(confidence=7), submit())
    result, events = investigate(provider, toolbox)
    assert result.status == "completed"
    assert "confidence" in warnings(events)[0]
    assert provider.requests[2][-1].tool_outputs[0].is_error


def test_invented_citation_gets_a_chance_and_is_then_flagged(toolbox: Toolbox) -> None:
    evidence = [
        {"citation_id": "LOG-999999", "claim": "Invented."},
        {"citation_id": "DEP-4417", "claim": "Real."},
    ]
    provider = FakeProvider(GROUNDWORK, submit(evidence=evidence))
    result, events = investigate(provider, toolbox)
    assert len([w for w in warnings(events) if "LOG-999999" in w]) == 2
    assert result.verified
    assert [c.valid for c in result.verified.citations] == [False, True]


def test_hasty_report_is_sent_back(toolbox: Toolbox) -> None:
    hasty = submit(affected_service="gateway", rejected_hypotheses=[])
    provider = FakeProvider(calls(("get_dependencies", {})), hasty, GROUNDWORK, submit())
    result, events = investigate(provider, toolbox)
    [message] = warnings(events)
    assert "auth, gateway, orders" in message
    assert "Read the diff of DEP-4417" in message
    assert "alternative explanation" in message
    assert result.verified
    assert result.verified.report.affected_service == "payments"


def test_hypothesis_ids_are_resolved_for_the_reader(toolbox: Toolbox) -> None:
    def update(**fields: str) -> tuple[str, dict[str, Any]]:
        return "update_hypothesis", {"hypothesis_id": "H2", **fields}

    turn = calls(
        update(status="open"),  # new, but has no statement
        update(statement="gateway is broken", status="open"),
        update(status="rejected", reason="it only relays"),
    )
    report = submit(rejected_hypotheses=[{"hypothesis": "H2", "reason": "it only relays"}])
    result, events = investigate(FakeProvider(turn, GROUNDWORK, report), toolbox)
    statements = [p["statement"] for kind, p in events if kind == "hypothesis"]
    assert statements == ["gateway is broken"] * 2
    assert result.verified
    assert result.verified.report.rejected_hypotheses[0].hypothesis == "gateway is broken"


def test_repeated_call_is_not_run_twice(toolbox: Toolbox) -> None:
    again = calls(("get_dependencies", {"purpose": "different words"}))
    _, events = investigate(FakeProvider(again, again, GROUNDWORK, submit()), toolbox)
    results = [p for kind, p in events if kind == "tool_result"]
    assert [r["ok"] for r in results[:2]] == [True, False]


def test_too_many_calls_in_one_step(toolbox: Toolbox) -> None:
    burst = calls(*[("get_diff", {"deployment_id": f"DEP-000{i}"}) for i in range(9)])
    provider = FakeProvider(burst, GROUNDWORK, submit())
    result, _ = investigate(provider, toolbox)
    assert len(provider.requests[1][-1].tool_outputs) == 9  # every call gets an answer
    assert result.tool_calls == 6 + 3


def test_temporary_model_error_is_retried(toolbox: Toolbox) -> None:
    provider = FakeProvider(ProviderError("busy", retryable=True), GROUNDWORK, submit())
    result, events = investigate(provider, toolbox)
    assert result.status == "completed"
    assert "Retrying" in warnings(events)[0]


@pytest.mark.parametrize(("retryable", "attempts"), [(True, 3), (False, 1)])
def test_permanent_model_error_fails(toolbox: Toolbox, retryable: bool, attempts: int) -> None:
    provider = FakeProvider(ProviderError("no model", retryable))
    result, _ = investigate(provider, toolbox)
    assert result.status == "failed"
    assert result.error == "no model"
    assert len(provider.requests) == attempts


def test_can_be_stopped(toolbox: Toolbox) -> None:
    provider = FakeProvider(GROUNDWORK)
    result, _ = investigate(provider, toolbox, should_stop=lambda: len(provider.requests) >= 2)
    assert result.status == "cancelled"
    assert result.steps == 2


@pytest.mark.parametrize("key", SCRIPTS)
def test_replay_scripts_match_the_scenarios(key: str, retriever: HybridRetriever) -> None:
    for misdiagnose in (False, True):
        view = build_incident(key)
        provider = ReplayProvider(SCRIPTS[key], misdiagnose)
        result = InvestigationAgent(provider, Toolbox(view, retriever), view).run()
        assert result.status == "completed"
        assert result.verified
        assert result.verified.citation_validity == 1
        assert all(r.valid for r in result.verified.runbooks)
        assert fix_is_correct(key, result.verified.report.proposed_fix) is not misdiagnose
        if not misdiagnose:
            assert result.verified.report.category == GROUND_TRUTH[key].category
