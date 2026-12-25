"""Runs the agent and the baseline over the scenarios."""

from collections.abc import Callable
from datetime import UTC, datetime

from opspilot.agent.loop import AgentResult, InvestigationAgent
from opspilot.agent.tools import Toolbox
from opspilot.config import Settings
from opspilot.evaluation.baseline import run_baseline
from opspilot.evaluation.report import EvaluationResult, SystemResult
from opspilot.evaluation.scoring import ScenarioScore, score, summarise
from opspilot.providers.base import ModelProvider
from opspilot.rag.retriever import HybridRetriever
from opspilot.simulator.generator import build_incident
from opspilot.simulator.scenarios import SCENARIOS

SYSTEMS = ("baseline", "agent")
Progress = Callable[[str, ScenarioScore], None]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def evaluate(
    provider: ModelProvider,
    retriever: HybridRetriever,
    settings: Settings,
    keys: list[str],
    systems: tuple[str, ...] = SYSTEMS,
    progress: Progress = lambda _system, _score: None,
    checkpoint: Callable[[EvaluationResult], None] = lambda _result: None,
) -> EvaluationResult:
    if not provider.is_live:
        raise ValueError("Replay is scripted and must never be evaluated.")
    started = _now()
    scores: dict[str, list[ScenarioScore]] = {}

    def snapshot() -> EvaluationResult:
        return EvaluationResult(
            provider=provider.name,
            model=provider.model,
            retrieval=retriever.backend,
            started_at=started,
            finished_at=_now(),
            max_steps=settings.max_steps,
            total_scenarios=len(SCENARIOS),
            systems={
                name: SystemResult(summary=summarise(rows), scenarios=rows)
                for name, rows in scores.items()
            },
        )

    for system in systems:
        scores[system] = []
        for key in keys:
            view = build_incident(key)
            toolbox = Toolbox(view, retriever, settings.tool_timeout_s)
            result: AgentResult
            if system == "baseline":
                result = run_baseline(provider, toolbox, view)
            else:
                result = InvestigationAgent(
                    provider, toolbox, view, max_steps=settings.max_steps
                ).run()
            row = score(key, result)
            scores[system].append(row)
            progress(system, row)
            checkpoint(snapshot())
    return snapshot()
