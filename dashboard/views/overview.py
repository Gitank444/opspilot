"""Overview: the current situation, service map, key figures, services and metrics."""

import streamlit as st

from dashboard import theme
from dashboard.charts import METRIC_LABELS, metric_chart, metric_table
from dashboard.client import Json, api
from dashboard.components import Column, dot_html, panel, section, table
from dashboard.guard import guarded
from dashboard.kpis import kpis_html
from dashboard.motion import transition
from dashboard.stage import draw, headline, service_map_html
from dashboard.state import act, current_incident, go_to

_CHART_HEIGHT = 224  # with the line below it, as tall as the services table

_DECKS = {
    "not_applied": "",
    "verifying": " Fix applied, checking the metrics.",
    "not_recovered": " The last fix did not help.",
}


def render() -> None:
    incident = current_incident()
    verifying = incident is not None and incident["recovery"] == "verifying"
    st.fragment(guarded(_page), run_every=1.0 if verifying else None)(verifying)


def _page(was_verifying: bool) -> None:
    incident = current_incident()
    if incident and incident["status"] == "closed":
        incident = None
    if incident and was_verifying and incident["recovery"] != "verifying":
        st.rerun()  # stop polling once the outcome is known
    data = api().get("/api/metrics", incident_id=incident["id"] if incident else None)
    css, previous = transition("incident", incident["id"] if incident else None)
    before = api().get("/api/metrics", incident_id=previous) if css else None
    with st.container(gap=None):
        with st.container(key="stage"):
            situation, actions = st.columns([7, 6], gap="medium", vertical_alignment="center")
            with situation:
                _headline(incident)
            with actions:
                _controls(incident)
        with st.container(key="mapwrap"):
            draw(st, service_map_html(api().get("/api/topology"), data, css=css, before=before))
        with st.container(key="body"):
            draw(st, kpis_html(data, css, before))
            services, metrics = st.columns([5, 7], gap="small")
            with services, panel("services", height="stretch"):
                with st.container(key="head-services", horizontal=True):
                    section("Services")
                _services(data)
            with metrics, panel("metrics", height="stretch"):
                _metrics(data)


def _headline(incident: Json | None) -> None:
    if incident is None:
        headline(
            "overview",
            "All systems normal",
            "Simulated shop, five services",
            "Every service is within its objectives.",
        )
        return
    alert = incident["alert"]
    if incident["recovery"] == "recovered":
        headline(
            "overview",
            "All systems normal",
            f"{incident['id']}, resolved",
            f"{alert['title']}: the fix worked, and every service is within its objectives.",
        )
        return
    headline(
        "overview",
        alert["title"],
        f"{incident['id']}, raised by {alert['service']}",
        alert["description"] + _DECKS[incident["recovery"]],
    )


def _next_step(incident: Json | None) -> tuple[str, str]:
    """Label and page of the main button during an incident."""
    if incident and incident["investigations"]:
        status = incident["investigations"][0]["status"]
        if status == "running":
            return "View investigation", "investigation"
        if status == "completed" and incident["recovery"] == "not_applied":
            return "Review report", "report"
    return "Investigate", "investigation"


def _controls(incident: Json | None) -> None:
    scenarios = {"": "Random incident"} | {
        s["key"]: s["title"] for s in api().get("/api/scenarios")
    }
    runs = incident["investigations"] if incident else []
    busy = bool(runs) and runs[0]["status"] == "running"
    needs_attention = incident is not None and incident["status"] == "open"
    with st.container(key="actions", horizontal=True, vertical_alignment="center", gap="xsmall"):
        key = st.selectbox(
            "Incident to simulate",
            list(scenarios),
            format_func=lambda k: scenarios[k],
            label_visibility="collapsed",
            width=284,
        )
        if st.button(
            "Break the system",
            type="secondary" if needs_attention else "primary",
            disabled=busy,
            help="Stop the running investigation first." if busy else None,
        ) and act("/api/incidents", {"scenario_key": key or None}):
            st.rerun()
        if needs_attention:
            label, target = _next_step(incident)
            if st.button(label, type="primary"):
                go_to(target)


def _services(data: Json) -> None:
    ordered = sorted(data["health"], key=lambda s: theme.SERVICE_STATUS[data["health"][s]].rank)
    rows = []
    for service in ordered:
        status = theme.SERVICE_STATUS[data["health"][service]]
        latest = {m: p[-1]["value"] for m, p in data["series"][service].items()}
        rows.append(
            (
                service,
                dot_html(status.label, status.color),
                f"{latest['latency_p95_ms']:,.0f} ms",
                f"{latest['error_rate_pct']:.1f}%",
                f"{latest['request_rate_rps']:,.0f} req/s",
            )
        )
    table(
        (
            Column("Service", "fixed"),
            Column("Status", "fixed"),
            Column("Latency p95", "number"),
            Column("Errors", "number"),
            Column("Traffic", "number"),
        ),
        rows,
        tall_rows=True,
    )


def _metrics(data: Json) -> None:
    with st.container(
        key="head-metrics", horizontal=True, horizontal_alignment="distribute",
        vertical_alignment="center",
    ):  # fmt: skip
        with st.container(width="content"):
            section("Metrics")
        metric = st.segmented_control(
            "Metric",
            list(METRIC_LABELS),
            default="error_rate_pct",
            format_func=METRIC_LABELS.__getitem__,
            label_visibility="collapsed",
            key="overview_metric",
            width="content",
        )
    metric = metric or "error_rate_pct"
    metric_chart(data, metric, _CHART_HEIGHT)
    with st.expander("Show values"):
        st.dataframe(metric_table(data, metric), height=240)
