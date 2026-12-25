"""Saves and loads evaluation results."""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from opspilot.evaluation.scoring import ScenarioScore, Summary

EVAL_COMMAND = "python -m opspilot.evaluation"


class SystemResult(BaseModel):
    summary: Summary
    scenarios: list[ScenarioScore]


class EvaluationResult(BaseModel):
    provider: str
    model: str
    retrieval: str
    started_at: str
    finished_at: str
    max_steps: int
    total_scenarios: int  # size of the full suite; fewer rows mean a partial run
    systems: dict[str, SystemResult]


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def to_markdown(result: EvaluationResult) -> str:
    lines = [
        "# Evaluation results",
        "",
        f"- Model: `{result.model}` ({result.provider})",
        f"- Retrieval: `{result.retrieval}`",
        f"- Started: {result.started_at}",
        f"- Finished: {result.finished_at}",
        f"- Step limit: {result.max_steps}",
        f"- Suite size: {result.total_scenarios} scenarios, one run each",
        "",
        "| Metric | " + " | ".join(name.capitalize() for name in result.systems) + " |",
        "|---|" + "---:|" * len(result.systems),
    ]
    summaries = [s.summary for s in result.systems.values()]
    rows = [
        ("Scenarios run", [str(s.scenarios) for s in summaries]),
        ("Root-cause accuracy", [_percent(s.root_cause_accuracy) for s in summaries]),
        ("Affected-service accuracy", [_percent(s.service_accuracy) for s in summaries]),
        ("Correct fix proposed", [_percent(s.fix_accuracy) for s in summaries]),
        ("Citation validity", [_percent(s.citation_validity) for s in summaries]),
        ("Completed runs", [_percent(s.completion_rate) for s in summaries]),
        ("Average steps", [f"{s.average_steps:.1f}" for s in summaries]),
        ("Average latency", [f"{s.average_latency_s:.1f} s" for s in summaries]),
        ("Input tokens", [f"{s.input_tokens:,}" for s in summaries]),
        ("Output tokens", [f"{s.output_tokens:,}" for s in summaries]),
        (
            "Cost",
            ["n/a" if s.cost_usd is None else f"${s.cost_usd:.4f}" for s in summaries],
        ),
    ]
    lines += [f"| {name} | {' | '.join(values)} |" for name, values in rows]
    for name, system in result.systems.items():
        lines += [
            "",
            f"## {name.capitalize()}, per scenario",
            "",
            "| Scenario | Expected | Predicted | Root cause | Fix | Citations | Steps | Time |",
            "|---|---|---|---|---|---:|---:|---:|",
        ]
        for s in system.scenarios:
            predicted = (
                f"{s.predicted_category} / {s.predicted_service}"
                if s.predicted_category
                else f"no report ({s.status})"
            )
            lines.append(
                f"| {s.scenario} | {s.expected_category} / {s.expected_service} | {predicted} | "
                f"{'correct' if s.root_cause_correct else 'wrong'} | "
                f"{'correct' if s.fix_correct else 'wrong'} | {s.valid_citations}/{s.citations} | "
                f"{s.steps} | {s.latency_s:.0f} s |"
            )
    return "\n".join(lines) + "\n"


def save(result: EvaluationResult, directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path, markdown_path = directory / "latest.json", directory / "latest.md"
    json_path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(to_markdown(result), encoding="utf-8")
    return json_path, markdown_path


def load_latest(directory: Path) -> dict[str, Any] | None:
    path = directory / "latest.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return EvaluationResult.model_validate(data).model_dump(mode="json")
