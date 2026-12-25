"""The six read-only investigation tools.

Tools only see an `IncidentView`. Inputs are validated with Pydantic, outputs are plain JSON, and
every ID that is returned is remembered so citations can be checked later.
"""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from opspilot.agent.safety import neutralise
from opspilot.rag.retriever import HybridRetriever
from opspilot.simulator.models import (
    IncidentView,
    LogEntry,
    LogLevel,
    MetricName,
    MetricPoint,
    ServiceName,
)
from opspilot.simulator.topology import BASELINES, TOPOLOGY, UNITS, dependents_of


class ToolError(Exception):
    """An expected failure whose message is safe to show to the model."""


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchLogsInput(ToolInput):
    service: ServiceName | None = Field(default=None, description="Limit to one service.")
    level: LogLevel | None = Field(default=None, description="Limit to one level.")
    contains: str | None = Field(
        default=None, max_length=100, description="Case-insensitive text to look for."
    )
    last_minutes: int = Field(default=120, ge=1, le=120, description="How far back to search.")
    limit: int = Field(default=10, ge=1, le=20, description="Maximum number of log groups.")


class QueryMetricsInput(ToolInput):
    service: ServiceName
    metric: MetricName | None = Field(
        default=None, description="One metric. Leave out to get a summary of all metrics."
    )


class GetDependenciesInput(ToolInput):
    service: ServiceName | None = Field(default=None, description="Leave out for the whole map.")


class ListDeploymentsInput(ToolInput):
    service: ServiceName | None = Field(default=None, description="Limit to one service.")


class GetDiffInput(ToolInput):
    deployment_id: str = Field(pattern=r"^DEP-\d{4}$", description="For example DEP-1234.")


class SearchRunbooksInput(ToolInput):
    query: str = Field(min_length=3, max_length=200, description="Symptoms or error text.")


class ToolResult(NamedTuple):
    ok: bool
    summary: str  # one line for the human timeline
    data: dict[str, Any]  # sent to the model
    ids: frozenset[str] = frozenset()  # citable IDs contained in `data`
    withheld: int = 0  # number of texts neutralised as possible prompt injection


class ToolSpec(NamedTuple):
    name: str
    description: str
    input_model: type[ToolInput]


_VARIABLE = re.compile(r"ord_[0-9a-f]+|\b[0-9a-f]{8}\b|\d{1,3}(?:\.\d{1,3}){3}|\d+")


def group_logs(entries: list[LogEntry]) -> list[list[LogEntry]]:
    """Group messages that differ only in numbers and IDs, most severe and frequent first."""
    groups: dict[tuple[str, str, str], list[LogEntry]] = {}
    for entry in entries:
        pattern = _VARIABLE.sub("#", entry.message)
        groups.setdefault((entry.service, entry.level, pattern), []).append(entry)
    severity = {"ERROR": 0, "WARN": 1, "INFO": 2}
    return sorted(groups.values(), key=lambda g: (severity[g[0].level], -len(g)))


def summarise_metric(points: tuple[MetricPoint, ...]) -> dict[str, Any]:
    """Baseline, start of the change, peak and latest value, each with a citable ID."""
    first = points[0]
    baseline = BASELINES[first.service][first.metric]
    tolerance = max(baseline * 0.35, 1.5)
    peak = max(points, key=lambda p: abs(p.value - baseline))
    latest = points[-1]
    changed = abs(latest.value - baseline) > tolerance
    summary: dict[str, Any] = {
        "metric": first.metric,
        "unit": UNITS[first.metric],
        "normal": baseline,
        "latest": {"id": latest.id, "value": latest.value},
        "status": ("above normal" if latest.value > baseline else "below normal")
        if changed
        else "normal",
    }
    if changed:
        # The start is the first point after the last normal one.
        start = latest
        for point in reversed(points):
            if abs(point.value - baseline) <= tolerance:
                break
            start = point
        summary["change_started"] = {
            "id": start.id,
            "time": f"{start.ts:%H:%M}",
            "value": start.value,
        }
        summary["peak"] = {"id": peak.id, "time": f"{peak.ts:%H:%M}", "value": peak.value}
    return summary


class Toolbox:
    def __init__(
        self, view: IncidentView, retriever: HybridRetriever, timeout_s: float = 10.0
    ) -> None:
        self._view = view
        self._retriever = retriever
        self._timeout_s = timeout_s
        self.seen_ids: set[str] = set()
        self.seen_runbooks: set[str] = set()
        self.examined_services: set[ServiceName] = set()
        self.read_diffs: set[str] = set()
        self._handlers: dict[str, tuple[ToolSpec, Callable[[Any], ToolResult]]] = {
            spec.name: (spec, handler)
            for spec, handler in (
                (
                    ToolSpec(
                        "search_logs",
                        "Search logs of the last two hours. Similar messages are grouped, with a "
                        "count, first and last time, and a citable log ID per group.",
                        SearchLogsInput,
                    ),
                    self._search_logs,
                ),
                (
                    ToolSpec(
                        "query_metrics",
                        "Compare the metrics of a service with their normal values. Returns "
                        "citable metric IDs. With one metric it also returns the series over time.",
                        QueryMetricsInput,
                    ),
                    self._query_metrics,
                ),
                (
                    ToolSpec(
                        "get_dependencies",
                        "Show which services and external providers call each other.",
                        GetDependenciesInput,
                    ),
                    self._get_dependencies,
                ),
                (
                    ToolSpec(
                        "list_deployments",
                        "List recent code, config and migration deployments, newest first.",
                        ListDeploymentsInput,
                    ),
                    self._list_deployments,
                ),
                (
                    ToolSpec("get_diff", "Show the changes made by one deployment.", GetDiffInput),
                    self._get_diff,
                ),
                (
                    ToolSpec(
                        "search_runbooks",
                        "Search the operations runbooks for diagnosis and remediation advice.",
                        SearchRunbooksInput,
                    ),
                    self._search_runbooks,
                ),
            )
        }

    @property
    def specs(self) -> list[ToolSpec]:
        return [spec for spec, _ in self._handlers.values()]

    def run(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Validate and run a tool. Every failure becomes a result the model can react to."""
        if name not in self._handlers:
            return _failure(f"Unknown tool '{name}'. Available: {', '.join(self._handlers)}.")
        spec, handler = self._handlers[name]
        try:
            parsed = spec.input_model.model_validate(arguments)
        except ValidationError as exc:
            return _failure(f"Invalid input for {name}: {format_validation_error(exc)}")
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"tool-{name}")
        try:
            result = pool.submit(handler, parsed).result(timeout=self._timeout_s)
        except FutureTimeoutError:
            return _failure(f"{name} timed out after {self._timeout_s:g} s.")
        except ToolError as exc:
            return _failure(str(exc))
        except Exception as exc:  # a broken tool must not end the investigation
            return _failure(f"{name} failed: {type(exc).__name__}.")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        self.seen_ids |= result.ids
        return result

    # --- handlers -------------------------------------------------------------------------

    def _search_logs(self, args: SearchLogsInput) -> ToolResult:
        matches = [
            entry
            for entry in self._view.logs
            if (args.service is None or entry.service == args.service)
            and (args.level is None or entry.level == args.level)
            and (args.contains is None or args.contains.lower() in entry.message.lower())
            and (self._view.now - entry.ts).total_seconds() <= args.last_minutes * 60
        ]
        if args.service:
            self.examined_services.add(args.service)
        elif args.level != "INFO" and args.contains is None:
            self.examined_services |= set(TOPOLOGY)  # an unfiltered search covers everyone
        groups = group_logs(matches)
        rows: list[dict[str, Any]] = []
        withheld = 0
        for group in groups[: args.limit]:
            sample = group[0]
            message, flagged = neutralise(sample.message)
            withheld += flagged
            rows.append(
                {
                    "id": sample.id,
                    "service": sample.service,
                    "level": sample.level,
                    "count": len(group),
                    "first": f"{group[0].ts:%H:%M}",
                    "last": f"{group[-1].ts:%H:%M}",
                    "message": message,
                }
            )
        scope = f"{args.service or 'all services'}, {args.level or 'all levels'}"
        return ToolResult(
            True,
            f"{len(matches)} log lines in {len(groups)} groups ({scope})",
            {"total_lines": len(matches), "total_groups": len(groups), "groups": rows},
            frozenset(row["id"] for row in rows),
            withheld,
        )

    def _query_metrics(self, args: QueryMetricsInput) -> ToolResult:
        self.examined_services.add(args.service)
        series = self._view.metrics[args.service]
        names = [args.metric] if args.metric else list(series)
        summaries = [summarise_metric(series[name]) for name in names]
        data: dict[str, Any] = {
            "service": args.service,
            "db_pool_size": TOPOLOGY[args.service].db_pool_size,
            "metrics": summaries,
        }
        if args.metric:
            data["series_every_10_min"] = [
                f"{p.ts:%H:%M}={p.value:g}" for p in series[args.metric][::10]
            ]
        ids = {
            s[k]["id"] for s in summaries for k in ("latest", "change_started", "peak") if k in s
        }
        abnormal = [f"{s['metric']} {s['status']}" for s in summaries if s["status"] != "normal"]
        text = ", ".join(abnormal) or "all normal"
        return ToolResult(True, f"{args.service} metrics: {text}", data, frozenset(ids))

    def _get_dependencies(self, args: GetDependenciesInput) -> ToolResult:
        names: list[ServiceName] = [args.service] if args.service else list(TOPOLOGY)
        services = [
            {
                "service": name,
                "description": TOPOLOGY[name].description,
                "calls": list(TOPOLOGY[name].depends_on),
                "called_by": dependents_of(name),
                "external_providers_and_databases": list(TOPOLOGY[name].external),
            }
            for name in names
        ]
        return ToolResult(
            True, f"Dependencies of {args.service or 'all services'}", {"services": services}
        )

    def _list_deployments(self, args: ListDeploymentsInput) -> ToolResult:
        rows: list[dict[str, Any]] = []
        withheld = 0
        for d in self._view.deployments:
            if args.service and d.service != args.service:
                continue
            title, flagged = neutralise(d.title)
            withheld += flagged
            age = int((self._view.now - d.ts).total_seconds() // 60)
            rows.append(
                {
                    "id": d.id,
                    "time": f"{d.ts:%H:%M}",
                    "minutes_ago": age,
                    "service": d.service,
                    "kind": d.kind,
                    "title": title,
                    "version": d.version,
                }
            )
        scope = args.service or "all services"
        return ToolResult(
            True,
            f"{len(rows)} recent deployments ({scope})",
            {"deployments": rows},
            frozenset(str(row["id"]) for row in rows),
            withheld,
        )

    def _get_diff(self, args: GetDiffInput) -> ToolResult:
        for d in self._view.deployments:
            if d.id == args.deployment_id:
                self.read_diffs.add(d.id)
                diff, flagged = neutralise(d.diff)
                return ToolResult(
                    True,
                    f"Diff of {d.id}: {d.title}",
                    {"id": d.id, "service": d.service, "kind": d.kind, "diff": diff},
                    frozenset({d.id}),
                    int(flagged),
                )
        raise ToolError(f"No deployment {args.deployment_id}. Use list_deployments first.")

    def _search_runbooks(self, args: SearchRunbooksInput) -> ToolResult:
        hits = self._retriever.search(args.query)
        self.seen_runbooks |= {h.chunk.citation for h in hits}
        rows = [
            {"citation": h.chunk.citation, "title": h.chunk.title, "text": h.chunk.text}
            for h in hits
        ]
        return ToolResult(
            True,
            f"Runbooks: {', '.join(h.chunk.citation for h in hits)}",
            {"retrieval": self._retriever.backend, "results": rows},
        )


def _failure(message: str) -> ToolResult:
    return ToolResult(False, message, {"error": message})


def format_validation_error(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in exc.errors()[:5]
    )
