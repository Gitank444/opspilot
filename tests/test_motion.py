"""Entrance animations follow state changes, never Streamlit reruns."""

from itertools import pairwise
from typing import Any

import streamlit as st
from pytest import MonkeyPatch

from dashboard import motion
from dashboard.kpis import kpis_html
from dashboard.stage import SLIM, WIDE, dependency_depth, service_map_html, travel_time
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


def test_nodes_are_equal_evenly_spaced_and_fill_the_drawing() -> None:
    for layout in (WIDE, SLIM):
        columns = sorted({x for x, _ in layout.nodes.values()})
        gaps = {round(b - a, 3) for a, b in pairwise(columns)}
        assert len(columns) == 4
        assert len(gaps) == 1
        assert columns[-1] + 66 == layout.size[0]
        rows = [y for _, y in layout.nodes.values()]
        assert (min(rows) - 30, max(rows) + 30) == (0, layout.size[1])
    assert WIDE.size[1] + 2 * 32 + 2 <= 280  # padding and border of the panel


def test_key_figures_are_equal_cards_and_only_bad_values_are_red(
    service: OpsPilotService,
) -> None:
    healthy = kpis_html(service.metrics(None))
    assert healthy.count('<div class="kpi">') == 4
    assert "bad" not in healthy
    incident = service.break_system(RELEASE_BUG, "tester")
    broken = kpis_html(service.metrics(incident["id"]))
    assert broken.count('<div class="kpi">') == 2
    assert broken.count('class="kpi bad"') == 2  # error rate and healthy services
    assert broken.index("Gateway error rate") < broken.index("Healthy services")
