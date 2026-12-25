"""Scores investigations against the labelled answers."""

from statistics import mean

from pydantic import BaseModel

from opspilot.agent.loop import AgentResult
from opspilot.vault.ground_truth import GROUND_TRUTH, fix_is_correct


class ScenarioScore(BaseModel):
    scenario: str
    status: str
    root_cause_correct: bool
    service_correct: bool
    fix_correct: bool
    citations: int
    valid_citations: int
    steps: int
    tool_calls: int
    latency_s: float
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    predicted_category: str | None = None
    predicted_service: str | None = None
    expected_category: str
    expected_service: str
    error: str | None = None


class Summary(BaseModel):
    scenarios: int
    root_cause_accuracy: float
    service_accuracy: float
    fix_accuracy: float
    citation_validity: float | None  # None when no report contained a citation
    completion_rate: float
    average_steps: float
    average_latency_s: float
    input_tokens: int
    output_tokens: int
    cost_usd: float | None


def score(key: str, result: AgentResult) -> ScenarioScore:
    """The root cause counts only if both the failure mechanism and the origin are right.

    Runs without a report count as wrong, they are never dropped.
    """
    truth = GROUND_TRUTH[key]
    verified = result.verified
    report = verified.report if verified else None
    service_correct = report is not None and report.affected_service == truth.service
    return ScenarioScore(
        scenario=key,
        status=result.status,
        service_correct=service_correct,
        root_cause_correct=service_correct
        and report is not None
        and report.category == truth.category,
        fix_correct=verified is not None
        and verified.fix_problem is None
        and fix_is_correct(key, verified.report.proposed_fix),
        citations=len(verified.citations) if verified else 0,
        valid_citations=verified.valid_citations if verified else 0,
        steps=result.steps,
        tool_calls=result.tool_calls,
        latency_s=result.duration_s,
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
        cost_usd=result.usage.cost_usd,
        predicted_category=report.category if report else None,
        predicted_service=report.affected_service if report else None,
        expected_category=truth.category,
        expected_service=truth.service,
        error=result.error,
    )


def summarise(scores: list[ScenarioScore]) -> Summary:
    citations = sum(s.citations for s in scores)
    costs = [s.cost_usd for s in scores if s.cost_usd is not None]
    return Summary(
        scenarios=len(scores),
        root_cause_accuracy=mean(s.root_cause_correct for s in scores),
        service_accuracy=mean(s.service_correct for s in scores),
        fix_accuracy=mean(s.fix_correct for s in scores),
        citation_validity=sum(s.valid_citations for s in scores) / citations if citations else None,
        completion_rate=mean(s.status == "completed" for s in scores),
        average_steps=round(mean(s.steps for s in scores), 2),
        average_latency_s=round(mean(s.latency_s for s in scores), 2),
        input_tokens=sum(s.input_tokens for s in scores),
        output_tokens=sum(s.output_tokens for s in scores),
        cost_usd=round(sum(costs), 4) if costs else None,
    )
