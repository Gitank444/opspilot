"""Evaluation: measured results only. Nothing is shown until a live model has been evaluated."""

import streamlit as st

from dashboard import theme
from dashboard.charts import rate_comparison
from dashboard.client import Json, api
from dashboard.components import Column, Html, dot_html, esc, panel, section, table, text
from dashboard.stage import headline

_RATES = {
    "root_cause_accuracy": "Root cause correct",
    "service_accuracy": "Service correct",
    "fix_accuracy": "Fix correct",
    "citation_validity": "Citations valid",
}


def render() -> None:
    data = api().get("/api/evaluation")
    if data["status"] == "not_run":
        with st.container(key="stage"):
            headline(
                "evaluation",
                "Not yet run",
                "Evaluation",
                "Configure a live model in .env and run the command below. Replay is scripted, "
                "so it is never evaluated.",
            )
        with st.container(key="body"):
            st.code(data["command"], "powershell", width=480)
        return
    results = data["results"]
    systems: Json = dict(sorted(results["systems"].items()))  # agent before baseline
    with st.container(key="stage"):
        _headline(results, systems)
    with st.container(key="body"):
        left, right = st.columns(2, gap="small")
        with left, panel("accuracy", height="stretch"):
            section("Accuracy")
            rate_comparison(
                list(_RATES.values()),
                {n: [s["summary"][key] for key in _RATES] for n, s in systems.items()},
            )
        with right, panel("summary", height="stretch"):
            section("Summary")
            _summary(systems)
        with panel("scenarios"):
            section("Scenarios")
            _scenarios(systems)
        text(f"To run again: {data['command']}", secondary=True)


def _headline(results: Json, systems: Json) -> None:
    name, system = next(iter(systems.items()))
    rows = system["scenarios"]
    correct = sum(r["root_cause_correct"] for r in rows)
    deck = "A root cause is correct only if failure type and service are both right."
    if "baseline" in systems and name != "baseline":
        other = systems["baseline"]["scenarios"]
        found = sum(r["root_cause_correct"] for r in other)
        deck = f"The single-prompt baseline found {found} of {len(other)}. {deck}"
    headline(
        "evaluation",
        f"{name.capitalize()} found {correct} of {len(rows)} root causes",
        f"{results['model']} ({results['provider']}), one run per scenario, "
        f"{results['finished_at'][:10]}",
        deck,
    )


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def _summary(systems: Json) -> None:
    summaries = [s["summary"] for s in systems.values()]
    rows: list[list[str]] = [
        [label, *(_percent(s[key]) for s in summaries)] for key, label in _RATES.items()
    ]
    rows += [
        ["Runs with a report", *(_percent(s["completion_rate"]) for s in summaries)],
        ["Average steps", *(f"{s['average_steps']:.1f}" for s in summaries)],
        ["Average time", *(f"{s['average_latency_s']:.0f} s" for s in summaries)],
        ["Input tokens", *(f"{s['input_tokens']:,}" for s in summaries)],
        ["Output tokens", *(f"{s['output_tokens']:,}" for s in summaries)],
        [
            "Cost",
            *("n/a" if s["cost_usd"] is None else f"${s['cost_usd']:.4f}" for s in summaries),
        ],
    ]
    table([Column("Metric"), *(Column(n.capitalize(), "number") for n in systems)], rows)


def _diagnosis(category: str | None, service: str | None) -> str:
    return f"{category.replace('_', ' ')}, {service}" if category else "no report"


def _scenarios(systems: Json) -> None:
    columns = [Column("Scenario", "mono"), Column("Expected")]
    for name in systems:
        title = name.capitalize()
        columns += [
            Column(title),
            Column("Fix", "fixed"),
            Column("Steps", "number"),
            Column("Time", "number"),
        ]
    merged: dict[str, list[object]] = {}
    for system in systems.values():
        for r in system["scenarios"]:
            expected = _diagnosis(r["expected_category"], r["expected_service"])
            row = merged.setdefault(r["scenario"], [r["scenario"], expected])
            color = theme.HEALTHY if r["root_cause_correct"] else theme.CRITICAL
            verdict = "Correct" if r["root_cause_correct"] else "Wrong"
            predicted = _diagnosis(r["predicted_category"], r["predicted_service"])
            row += [
                Html(
                    f'{dot_html(verdict, color)}<div class="small secondary">{esc(predicted)}</div>'
                ),
                "Correct" if r["fix_correct"] else "Wrong",
                r["steps"],
                f"{r['latency_s']:.0f} s",
            ]
    table(columns, [row for row in merged.values() if len(row) == len(columns)])
