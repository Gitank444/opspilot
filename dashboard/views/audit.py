"""Audit log: who did what, and when."""

from typing import Any

import pandas as pd
import streamlit as st

from dashboard.client import Json, api
from dashboard.components import Column, panel, table, text
from dashboard.stage import headline

_ALL_INCIDENTS, _ALL_EVENTS = "All incidents", "All events"
_SHOWN = 200
_LIMIT = 1000
_DECISIONS = ("fix_approved_and_applied", "fix_rejected")


def _readable(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}={_readable(v)}" for k, v in value.items() if v not in (None, "", {}))
    return str(value)


def _event_name(event: str) -> str:
    return event.replace("_", " ").capitalize()


def render() -> None:
    entries: list[Json] = api().get("/api/audit", limit=_LIMIT)
    decisions = sum(e["event"] in _DECISIONS for e in entries)
    count = f"Last {_LIMIT:,}" if len(entries) == _LIMIT else f"{len(entries):,}"
    with st.container(key="stage"):
        headline(
            "audit",
            f"{count} recorded actions" if entries else "Nothing recorded yet",
            "Audit log",
            f"Decisions about a fix: {decisions}."
            if entries
            else "Tool calls, approvals and rejections are recorded here.",
        )
    if entries:
        with st.container(key="body"):
            _entries(entries)


def _entries(entries: list[Json]) -> None:
    incidents = list(dict.fromkeys(e["incident_id"] for e in entries if e["incident_id"]))
    events = sorted({e["event"] for e in entries})
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium"):
        incident = st.selectbox("Incident", [_ALL_INCIDENTS, *incidents], width=240)
        event = st.selectbox(
            "Event",
            [_ALL_EVENTS, *events],
            format_func=lambda e: e if e == _ALL_EVENTS else _event_name(e),
            width=240,
        )
        rows = [
            (
                e["created_at"][:19].replace("T", " "),
                e["actor"],
                _event_name(e["event"]),
                e["incident_id"] or "",
                e["investigation_id"] or "",
                _readable(e["detail"]),
            )
            for e in entries
            if incident in (_ALL_INCIDENTS, e["incident_id"]) and event in (_ALL_EVENTS, e["event"])
        ]
        columns = (
            Column("Time (UTC)", "mono"),
            Column("Actor", "fixed"),
            Column("Event", "fixed"),
            Column("Incident", "mono"),
            Column("Investigation", "mono"),
            Column("Details"),
        )
        frame = pd.DataFrame(rows, columns=pd.Index([c.title for c in columns]))
        st.download_button(
            "Download CSV", frame.to_csv(index=False).encode(), "opspilot-audit.csv", "text/csv"
        )
    if not rows:
        text("No entries match these filters.", secondary=True)
        return
    with panel("entries"):
        text(f"Newest first. Showing {min(len(rows), _SHOWN)} of {len(rows)}.", secondary=True)
        table(columns, rows[:_SHOWN])
