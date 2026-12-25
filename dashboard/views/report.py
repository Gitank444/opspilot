"""Report: the incident document and the approval of the proposed fix."""

import streamlit as st

from dashboard import theme
from dashboard.charts import metric_chart
from dashboard.client import Json, api
from dashboard.components import (
    Column,
    Html,
    clock,
    dot_html,
    esc,
    facts,
    mode_label,
    mono_html,
    notice,
    notice_html,
    section,
    table,
    text,
)
from dashboard.guard import guarded
from dashboard.motion import first_visit, transition
from dashboard.stage import draw, headline, service_map_html
from dashboard.state import act, current_incident, go_to, operator

_DECISIONS = {
    "approved": ("Approved and applied", theme.HEALTHY),
    "rejected": ("Rejected", theme.CRITICAL),
    "expired": ("Replaced by a newer investigation or incident", theme.SECONDARY),
}


_RECOVERY = {
    "not_applied": ("No fix applied yet.", theme.STAGE_SECONDARY),
    "verifying": ("Fix applied. Checking 30 simulated minutes.", theme.STAGE_WARNING),
    "recovered": ("Recovered. All services are within their objectives.", theme.STAGE_HEALTHY),
    "not_recovered": (
        "Not recovered. The metrics did not improve, so investigate again.",
        theme.STAGE_CRITICAL,
    ),
}


def render() -> None:
    incident = current_incident()
    finished = [i for i in (incident or {}).get("investigations", []) if i["status"] == "completed"]
    if incident is None or not finished:
        with st.container(key="stage"):
            headline(
                "report",
                "No report yet",
                incident["id"] if incident else "No active incident",
                "A report is written at the end of an investigation.",
            )
            if st.button("Go to investigation"):
                go_to("investigation")
        return
    chosen = finished[0]["id"]
    if len(finished) > 1:
        labels = {i["id"]: f"{i['id']}, {i['model']}, {clock(i['created_at'])}" for i in finished}
        chosen = st.session_state.get("report_choice", chosen)
        if chosen not in labels:
            chosen = finished[0]["id"]
    investigation = api().get(f"/api/investigations/{chosen}")
    verified = investigation["result"]["verified"]
    verifying = incident["recovery"] == "verifying"
    interval = 1.0 if verifying else None
    st.fragment(guarded(_stage), run_every=interval)(incident["id"], verified["report"], verifying)
    # The reveal plays the first time a report is opened.
    reveal = "reveal" if first_visit(chosen) else "shown"
    with st.container(key="body"):
        if len(finished) > 1:
            st.selectbox(
                "Investigation",
                list(labels),
                format_func=labels.__getitem__,
                key="report_choice",
                width=420,
            )
        document, decision = st.columns([8, 4], gap="large")
        with document:
            _document(investigation, verified, reveal)
        with decision, st.container(key=f"{reveal}-fix"):
            with st.container(key="approval"):
                _approval(investigation, verified)
            if incident["recovery"] != "not_applied":
                st.fragment(guarded(_recovery_chart), run_every=interval)(incident["id"])


def _stage(incident_id: str, report: Json, was_verifying: bool) -> None:
    incident = api().get(f"/api/incidents/{incident_id}")
    if was_verifying and incident["recovery"] != "verifying":
        st.rerun()  # stop polling once the outcome is known
    with st.container(key="stage"):
        left, right = st.columns([5, 7], gap="large", vertical_alignment="center")
        with left:
            cause = report["category"].replace("_", " ").capitalize()
            headline(
                "report",
                f"{cause} in {report['affected_service']}",
                f"{incident['id']}, {incident['alert']['title']}",
                split=True,
            )
            # Stays pinned until the page is left, so the map does not jump away at the end.
            changed, _ = transition("recovery", incident["recovery"])
            live = "fix-live" if changed or incident["recovery"] == "verifying" else ""
            st.html(f'<div class="{live}">{notice_html(*_RECOVERY[incident["recovery"]])}</div>')
        with right:
            metrics = api().get("/api/metrics", incident_id=incident_id)
            draw(st, service_map_html(api().get("/api/topology"), metrics, compact=True))


def _recovery_chart(incident_id: str) -> None:
    section("Error rate after the fix")
    metric_chart(api().get("/api/metrics", incident_id=incident_id), "error_rate_pct", 260)


def _document(investigation: Json, verified: Json, reveal: str) -> None:
    with st.container(key=f"{reveal}-cause", gap="medium"):
        _cause(investigation, verified)
    with st.container(key=f"{reveal}-evidence", gap="small"):
        _evidence(verified)


def _cause(investigation: Json, verified: Json) -> None:
    report = verified["report"]
    checks = verified["citations"]
    section("Root cause")
    st.html(f'<p class="prose">{esc(report["root_cause"])}</p>')
    facts(
        (
            ("Origin", report["affected_service"]),
            ("Failure type", report["category"].replace("_", " ").capitalize()),
            ("Confidence", f"{report['confidence']:.0%}, stated by the model"),
            ("Citations", f"{sum(c['valid'] for c in checks)} of {len(checks)} verified"),
            ("Source", mode_label(investigation["is_live"], investigation["model"])),
        )
    )


def _evidence(verified: Json) -> None:
    report, checks = verified["report"], verified["citations"]
    section("Evidence")
    rows = []
    for item, check in zip(report["evidence"], checks, strict=True):
        detail = check["excerpt"] if check["valid"] else check["reason"]
        claim = Html(f'{esc(item["claim"])}<div class="mono secondary">{esc(detail)}</div>')
        mark = (
            dot_html("Verified", theme.HEALTHY)
            if check["valid"]
            else dot_html("Invalid", theme.CRITICAL)
        )
        rows.append((item["citation_id"], claim, mark))
    table((Column("ID", "mono"), Column("Finding"), Column("Citation", "fixed")), rows)
    if report["timeline"]:
        section("Timeline")
        table(
            (Column("Time", "mono"), Column("Event")),
            [(i["time"], i["event"]) for i in report["timeline"]],
        )
    section("Ruled out")
    if report["rejected_hypotheses"]:
        table(
            (Column("Explanation"), Column("Why not")),
            [(i["hypothesis"], i["reason"]) for i in report["rejected_hypotheses"]],
        )
    else:
        text("No alternatives were ruled out.", secondary=True)
    if verified["runbooks"]:
        section("Runbooks")
        table(
            (Column("Section", "mono"), Column("Citation")),
            [
                (
                    r["citation_id"],
                    dot_html(r["reason"], theme.HEALTHY if r["valid"] else theme.CRITICAL),
                )
                for r in verified["runbooks"]
            ],
        )


def _approval(investigation: Json, verified: Json) -> None:
    section("Proposed fix")
    proposal = investigation["proposal"]
    if proposal is None:
        notice(f"This fix cannot be run. {verified['fix_problem'] or ''}", theme.CRITICAL)
        return
    action = proposal["action"]
    items: list[tuple[str, object]] = [
        ("Action", action["action"].replace("_", " ").capitalize()),
        ("Service", action["service"]),
    ]
    if action["deployment_id"]:
        items.append(("Deployment", mono_html(action["deployment_id"])))
    st.html(f'<p class="fix">{esc(items[0][1])}</p>')
    facts(items[1:])
    text(verified["report"]["proposed_fix"]["rationale"])
    if proposal["status"] != "pending":
        label, color = _DECISIONS[proposal["status"]]
        by = f" by {proposal['decided_by']}" if proposal["decided_by"] else ""
        notice(f"{label}{by}", color)
        if proposal["note"]:
            text(f"Note: {proposal['note']}", secondary=True)
        return
    if not all(c["valid"] for c in verified["citations"]):
        notice("Some citations are invalid. Check the evidence first.", theme.WARNING)
    note = st.text_input("Note (optional)", max_chars=500, key="decision_note")
    decision = None
    with st.container(horizontal=True):
        if st.button("Approve fix", type="primary"):
            decision = "approve"
        if st.button("Reject fix"):
            decision = "reject"
    text(f"Nothing has changed yet. Your decision is logged as {operator()}.", secondary=True)
    if decision and act(f"/api/proposals/{proposal['id']}/{decision}", {"note": note}):
        st.rerun()
