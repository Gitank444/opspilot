"""Entrance animations follow state changes, never Streamlit reruns."""

from typing import Any

import streamlit as st
from pytest import MonkeyPatch

from dashboard import motion
from dashboard.kpis import order
from dashboard.stage import dependency_depth, service_map_html, travel_time
from opspilot.service import OpsPilotService
from opspilot.simulator.topology import TOPOLOGY
from tests.conftest import RELEASE_BUG

GRAPH: dict[str, Any] = {
    str(n): {"depends_on": i.depends_on, "external": i.external} for n, i in TOPOLOGY.items()
}


def test_transition_plays_once_per_change(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(st, "session_state", {})
    motion.enter_page("overview")
    assert motion.transition("headline", "normal") == ("", None)
    assert motion.transition("headline", "normal") == ("", None)
    assert motion.transition("headline", "broken") == ("a", "normal")
    motion.enter_page("overview")  # a rerun of the same page
    assert motion.transition("headline", "broken") == ("a", "normal")
    assert motion.transition("headline", "normal") == ("b", "broken")
    motion.enter_page("report")
    motion.enter_page("overview")
    assert motion.transition("headline", "normal") == ("", None)


def test_reveal_plays_on_the_first_visit_only(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(st, "session_state", {})
    motion.enter_page("report")
    assert motion.first_visit("inv-1")
    assert motion.first_visit("inv-1")
    motion.enter_page("overview")
    motion.enter_page("report")
    assert not motion.first_visit("inv-1")
    assert motion.first_visit("inv-2")


def test_failure_starts_at_the_bottom_of_the_dependency_graph() -> None:
    depths = {name: dependency_depth(GRAPH, name) for name in GRAPH}
    assert depths == {"payments": 0, "inventory": 0, "auth": 0, "orders": 1, "gateway": 2}


def test_dots_follow_the_request_rate_and_slow_down_on_failure() -> None:
    assert travel_time(400, 200, False) < travel_time(100, 200, False)
    assert travel_time(400, 200, True) > travel_time(400, 200, False)


def test_map_marks_only_the_affected_path(service: OpsPilotService) -> None:
    incident = service.break_system(RELEASE_BUG, "tester")
    data = service.metrics(incident["id"])
    page = service_map_html(GRAPH, data, inspected="orders")
    affected = sum(state != "healthy" for state in data["health"].values())
    assert 0 < affected < 5
    assert page.count('class="box"') == 2 * 6
    assert page.count("edge failing") == 2 * affected  # one connector leads to each
    assert page.count("inspected") == 2
    assert page == service_map_html(GRAPH, data, inspected="orders")
    assert "\n" not in page  # a blank line would end the HTML block in markdown


def test_worst_metric_leads(service: OpsPilotService) -> None:
    assert order(service.metrics(None))[0] == "error_rate_pct"
    incident = service.break_system(RELEASE_BUG, "tester")
    assert order(service.metrics(incident["id"]))[0] == "error_rate_pct"
