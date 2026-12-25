"""Helpers for server state. Session state only holds UI choices and received events."""

from typing import Any

import streamlit as st
from streamlit.navigation.page import StreamlitPage

from dashboard.client import ApiError, Json, api


def operator() -> str:
    """Name recorded in the audit log for actions in this browser session."""
    return str(st.session_state.get("operator_name") or "").strip() or "operator"


def register_pages(pages: dict[str, StreamlitPage]) -> None:
    st.session_state["pages"] = pages


def go_to(name: str) -> None:
    """Open another page of the dashboard."""
    st.switch_page(st.session_state["pages"][name])


def notify(message: str) -> None:
    """Show a message after the next rerun."""
    st.session_state["flash"] = message


def show_notification() -> None:
    if message := st.session_state.pop("flash", None):
        st.toast(message)


def act(path: str, body: Json, success: str = "") -> Any | None:
    """Run a state-changing request once. The backend rejects duplicates with a clear message."""
    try:
        result = api().post(path, {**body, "actor": operator()})
    except ApiError as exc:
        st.error(str(exc))
        return None
    if success:  # only where the page itself does not show the result
        notify(success)
    return result


def current_incident() -> Json | None:
    incident: Json | None = api().get("/api/incidents/current")
    return incident


def new_events(investigation_id: str) -> list[Json]:
    """The event list of one investigation. Older lists are dropped to free memory."""
    cache = st.session_state.get("events")
    if cache is None or cache["id"] != investigation_id:
        cache = {"id": investigation_id, "items": []}
        st.session_state["events"] = cache
    items: list[Json] = cache["items"]
    after = items[-1]["seq"] if items else 0
    items += api().get(f"/api/investigations/{investigation_id}/events", after=after)
    return items
