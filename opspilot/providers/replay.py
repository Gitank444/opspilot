"""Plays back a scripted investigation through the real agent loop."""

import time
from collections.abc import Iterator
from typing import Any

from opspilot.agent.schemas import IncidentReport
from opspilot.providers.base import Message, ModelResponse, ToolCall, ToolDefinition
from opspilot.providers.replay_scripts import ReplayScript
from opspilot.simulator.actions import DEPLOYMENT_ACTIONS


class ReplayProvider:
    name = "replay"
    is_live = False

    def __init__(self, script: ReplayScript, misdiagnose: bool = False, delay_s: float = 0) -> None:
        self.model = "scripted misdiagnosis" if misdiagnose else "scripted"
        self._script = script
        self._misdiagnose = misdiagnose
        self._delay_s = delay_s
        self._turn = 0

    def complete(
        self,
        system: str,
        messages: list[Message],
        tools: list[ToolDefinition],
        force_tool: str | None = None,
    ) -> ModelResponse:
        time.sleep(self._delay_s)
        results = [output for m in messages for output in m.tool_outputs]
        turns = self._turns(_Observed([r.data for r in results]))
        calls = turns[min(self._turn, len(turns) - 1)]
        self._turn += 1
        return ModelResponse(
            tool_calls=[
                ToolCall(id=f"replay_{self._turn}_{i}", name=name, arguments=arguments)
                for i, (name, arguments) in enumerate(calls)
            ]
        )

    def _turns(self, seen: "_Observed") -> list[list[tuple[str, dict[str, Any]]]]:
        s = self._script
        inspect = [
            ("get_diff", {"deployment_id": s.decoy, "purpose": f"Check whether {s.decoy} matters"})
        ]
        if s.culprit:
            inspect.append(
                (
                    "get_diff",
                    {
                        "deployment_id": s.culprit,
                        "purpose": f"Compare {s.culprit} with the errors",
                    },
                )
            )
        rejected, supported = ("H2", "H1") if self._misdiagnose else ("H1", "H2")
        cause = f"The fault starts in {s.service}: {s.category.replace('_', ' ')}."
        return [
            [
                ("get_dependencies", {"purpose": "See which services depend on each other"}),
                ("search_logs", {"level": "ERROR", "purpose": "Find errors in all services"}),
            ],
            [
                _hypothesis("H1", s.wrong_hypothesis, "open"),
                _hypothesis("H2", cause, "open"),
                (
                    "query_metrics",
                    {"service": s.service, "purpose": f"Check the health of {s.service}"},
                ),
                ("search_logs", {"level": "WARN", "purpose": "Check warnings as well"}),
            ],
            [
                (
                    "search_logs",
                    {
                        "service": s.service,
                        "contains": s.log_text,
                        "purpose": f"Look closer at the {s.service} messages",
                    },
                ),
                (
                    "query_metrics",
                    {
                        "service": s.service,
                        "metric": s.metric,
                        "purpose": "Find out when the change began",
                    },
                ),
            ],
            [("list_deployments", {"purpose": "Look for changes shortly before the start"})],
            inspect,
            [
                (
                    "search_runbooks",
                    {"query": s.runbook_query, "purpose": "Find the recommended remediation"},
                )
            ],
            [
                _hypothesis(rejected, *self._statement(rejected, cause), "rejected"),
                _hypothesis(supported, *self._statement(supported, cause), "supported"),
            ],
            [("submit_report", self._report(seen))],
        ]

    def _statement(self, hypothesis_id: str, cause: str) -> tuple[str, str]:
        s = self._script
        if hypothesis_id == "H1":
            return s.wrong_hypothesis, (
                "Scripted mistake for the demo." if self._misdiagnose else s.wrong_reason
            )
        return cause, "Scripted mistake for the demo." if self._misdiagnose else s.log_claim

    def _report(self, seen: "_Observed") -> dict[str, Any]:
        s = self._script
        log = seen.log(s.log_text)
        metric = seen.metric(s.service, s.metric)
        start = metric.get("change_started", metric.get("latest", {}))
        evidence = [
            {"citation_id": log.get("id", "missing"), "claim": s.log_claim},
            {"citation_id": start.get("id", "missing"), "claim": s.metric_claim},
        ]
        timeline = [
            {"time": log.get("first", "?"), "event": f"First matching log: {s.log_claim}"},
            {"time": start.get("time", "?"), "event": f"{s.metric} of {s.service} turns abnormal"},
        ]
        if s.culprit:
            evidence.append({"citation_id": s.culprit, "claim": s.culprit_claim})
            timeline.append(
                {"time": seen.deployment_time(s.culprit), "event": f"{s.culprit} is deployed"}
            )
        timeline.sort(key=lambda item: str(item["time"]))
        fix: dict[str, Any] = {"action": s.fix, "service": s.service, "rationale": s.rationale}
        if s.fix in DEPLOYMENT_ACTIONS:
            fix["deployment_id"] = s.culprit
        report: dict[str, Any] = {
            "root_cause": s.root_cause,
            "category": s.category,
            "affected_service": s.service,
            "confidence": 0.93,
            "evidence": evidence,
            "timeline": timeline,
            "rejected_hypotheses": [
                {"hypothesis": s.wrong_hypothesis, "reason": s.wrong_reason},
                {"hypothesis": f"{s.decoy} caused the incident.", "reason": s.decoy_reason},
            ],
            "runbook_refs": seen.runbooks()[:2],
            "proposed_fix": fix,
        }
        if self._misdiagnose:
            report |= {
                "root_cause": f"Scripted wrong diagnosis: {s.decoy} is blamed for the incident "
                "because it was deployed recently.",
                "category": "bad_deployment",
                "affected_service": s.decoy_service,
                "confidence": 0.41,
                "evidence": [
                    {"citation_id": s.decoy, "claim": "It was deployed recently."},
                    evidence[1],
                ],
                "rejected_hypotheses": [
                    {
                        "hypothesis": f"The fault starts in {s.service}.",
                        "reason": "Scripted mistake for the demo.",
                    }
                ],
                "proposed_fix": {
                    "action": "rollback_deployment",
                    "service": s.decoy_service,
                    "deployment_id": s.decoy,
                    "rationale": "Undo the most recent change (deliberately wrong for the demo).",
                },
            }
        IncidentReport.model_validate(report)
        return report


class _Observed:
    """Looks up IDs in earlier tool results, the same data a live model would see."""

    def __init__(self, results: list[dict[str, Any]]) -> None:
        self._results = results

    def _rows(self, key: str) -> Iterator[dict[str, Any]]:
        for result in self._results:
            yield from result.get(key, [])

    def log(self, text: str) -> dict[str, Any]:
        return next((g for g in self._rows("groups") if text in g["message"]), {})

    def metric(self, service: str, metric: str) -> dict[str, Any]:
        for result in self._results:
            if result.get("service") == service:
                for row in result.get("metrics", []):
                    if row["metric"] == metric:
                        found: dict[str, Any] = row
                        return found
        return {}

    def deployment_time(self, deployment_id: str) -> str:
        return next(
            (str(d["time"]) for d in self._rows("deployments") if d["id"] == deployment_id), "?"
        )

    def runbooks(self) -> list[str]:
        return [str(row["citation"]) for row in self._rows("results")]


def _hypothesis(
    hypothesis_id: str, statement: str, reason_or_status: str, status: str | None = None
) -> tuple[str, dict[str, Any]]:
    return "update_hypothesis", {
        "hypothesis_id": hypothesis_id,
        "statement": statement,
        "status": status or reason_or_status,
        "reason": reason_or_status if status else "",
    }
