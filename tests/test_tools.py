import time
from typing import Any

import pytest

from opspilot.agent.tools import SearchLogsInput, Toolbox, ToolResult
from opspilot.simulator.models import SERVICES


def test_logs_are_filtered_and_grouped(toolbox: Toolbox) -> None:
    result = toolbox.run("search_logs", {"service": "payments", "level": "ERROR"})
    [group] = result.data["groups"]
    assert "TypeError" in group["message"]
    assert group["count"] == result.data["total_lines"] > 50
    assert group["id"] in toolbox.seen_ids


def test_errors_are_listed_before_warnings(toolbox: Toolbox) -> None:
    levels = [g["level"] for g in toolbox.run("search_logs", {"limit": 20}).data["groups"]]
    assert levels == sorted(levels, key=["ERROR", "WARN", "INFO"].index)


def test_metrics_report_when_a_change_started(toolbox: Toolbox) -> None:
    data = toolbox.run("query_metrics", {"service": "payments", "metric": "error_rate_pct"}).data
    [metric] = data["metrics"]
    assert metric["status"] == "above normal"
    assert metric["normal"] == 0.5
    assert metric["change_started"]["time"] == "09:31"  # 37 minutes before 10:08
    assert len(data["series_every_10_min"]) == 13


def test_healthy_metrics_are_normal(toolbox: Toolbox) -> None:
    data = toolbox.run("query_metrics", {"service": "auth"}).data
    assert {m["status"] for m in data["metrics"]} == {"normal"}


def test_dependencies_and_deployments(toolbox: Toolbox) -> None:
    services = toolbox.run("get_dependencies", {}).data["services"]
    assert [s["service"] for s in services] == list(SERVICES)
    [orders] = toolbox.run("get_dependencies", {"service": "orders"}).data["services"]
    assert orders["calls"] == ["payments", "inventory"]
    assert orders["called_by"] == ["gateway"]
    deployments = toolbox.run("list_deployments", {"service": "payments"}).data["deployments"]
    assert [d["id"] for d in deployments] == ["DEP-4417"]
    assert '["value"]' in toolbox.run("get_diff", {"deployment_id": "DEP-4417"}).data["diff"]


def test_runbook_search_cites_sources(toolbox: Toolbox) -> None:
    data = toolbox.run("search_runbooks", {"query": "connection pool limit"}).data
    assert data["results"][0]["citation"].startswith("RB-003#")
    assert data["results"][0]["citation"] in toolbox.seen_runbooks


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("search_logs", {"service": "billing"}),
        ("search_logs", {"limit": 5000}),
        ("search_logs", {"contains": "x" * 101}),
        ("search_logs", {"sql": "DROP TABLE logs"}),
        ("query_metrics", {}),
        ("query_metrics", {"service": "auth", "metric": "disk"}),
        ("get_diff", {"deployment_id": "../../.env"}),
        ("get_diff", {"deployment_id": "DEP-9999"}),
        ("search_runbooks", {"query": ""}),
        ("delete_everything", {}),
    ],
)
def test_bad_input_becomes_an_error_result(
    toolbox: Toolbox, name: str, arguments: dict[str, Any]
) -> None:
    result = toolbox.run(name, arguments)
    assert not result.ok
    assert result.data["error"]
    assert not toolbox.seen_ids


def _replace_handler(toolbox: Toolbox, handler: Any) -> None:
    spec, _ = toolbox._handlers["search_logs"]
    toolbox._handlers["search_logs"] = (spec, handler)


def test_slow_tool_times_out(toolbox: Toolbox) -> None:
    def slow(_: SearchLogsInput) -> ToolResult:
        time.sleep(0.5)
        return ToolResult(True, "late", {})

    toolbox._timeout_s = 0.05
    _replace_handler(toolbox, slow)
    started = time.perf_counter()
    result = toolbox.run("search_logs", {})
    assert not result.ok
    assert "timed out" in result.summary
    assert time.perf_counter() - started < 0.4


def test_crashing_tool_does_not_leak_details(toolbox: Toolbox) -> None:
    def crash(_: SearchLogsInput) -> ToolResult:
        raise RuntimeError("password=hunter2")

    _replace_handler(toolbox, crash)
    result = toolbox.run("search_logs", {})
    assert not result.ok
    assert "hunter2" not in result.summary


def test_no_tool_can_change_anything(toolbox: Toolbox) -> None:
    assert {s.name for s in toolbox.specs} == {
        "search_logs",
        "query_metrics",
        "get_dependencies",
        "list_deployments",
        "get_diff",
        "search_runbooks",
    }
