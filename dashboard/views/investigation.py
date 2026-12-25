"""Investigation: a chronological log of agent steps.

The investigation runs on the server. This page only tails its events, so a rerun, a click or a
page change never starts it again. Coming back resumes after the last event already received.
"""

import json
import time
from collections.abc import Callable

import streamlit as st

from dashboard import theme
from dashboard.client import ApiUnavailable, Json, api
from dashboard.components import (
    dot_html,
    esc,
    mode_label,
    mono_html,
    notice_html,
    panel,
    section,
    text,
)
from dashboard.stage import draw, headline, service_map_html
from dashboard.state import act, current_incident, go_to, new_events

_HYPOTHESIS = {
    "open": ("Open", theme.SECONDARY),
    "supported": ("Supported", theme.HEALTHY),
    "rejected": ("Rejected", theme.CRITICAL),
}
_FINISHED = {
    "completed": ("Completed.", theme.HEALTHY),
    "inconclusive": ("Ended without a valid report.", theme.WARNING),
    "failed": ("Failed.", theme.CRITICAL),
    "cancelled": ("Stopped.", theme.SECONDARY),
    "interrupted": ("Interrupted by a server restart.", theme.WARNING),
}
_SHOWN = ("tool_result", "hypothesis", "warning", "report")
_SHOWN_IDS = 6
_PROVIDERS = {"replay": "Replay (scripted)", "ollama": "Ollama", "anthropic": "Anthropic"}


def render() -> None:
    incident = current_incident()
    if incident is None or incident["status"] == "closed":
        with st.container(key="stage"):
            headline(
                "investigation",
                "Nothing to investigate",
                "No active incident",
                "Start an incident on the Overview page first.",
            )
            if st.button("Go to overview"):
                go_to("overview")
        return
    latest = incident["investigations"][0] if incident["investigations"] else None
    running = latest is not None and latest["status"] == "running"
    with st.container(key="stage"):
        situation, controls = st.columns(2, gap="small", vertical_alignment="center")
        with situation:
            alert = incident["alert"]
            headline(
                "investigation",
                alert["title"],
                f"{incident['id']}, raised by {alert['service']}",
            )
            status = st.empty()
        with controls:
            actions = st.container(key="actions", horizontal=True)
    with st.container(key="mapwrap"):
        service_map = st.empty()
    with actions:
        if running:
            if st.button("Stop investigation"):
                path = f"/api/investigations/{incident['investigations'][0]['id']}/stop"
                act(path, {}, "Stopping after the current step")
        else:
            if (
                latest
                and latest["status"] == "completed"
                and st.button(
                    "Review report", type="primary" if incident["status"] == "open" else "secondary"
                )
            ):
                go_to("report")
            if latest is None:
                _start_form(incident, first=True)
    topology = api().get("/api/topology")
    metrics = api().get("/api/metrics", incident_id=incident["id"])

    def show_map(inspected: str | None) -> None:
        draw(service_map, service_map_html(topology, metrics, slim=True, inspected=inspected))

    show_map(None)
    with st.container(key="body"):
        if latest is None:
            status.html('<div class="secondary">Not investigated yet.</div>')
            with panel("empty"):
                text("Each step appears here with the evidence it returned.", secondary=True)
            return
        side = _log(api().get(f"/api/investigations/{latest['id']}"), running, status, show_map)
        if incident["status"] == "open":
            with side, panel("again"):
                section("Run again")
                _start_form(incident, first=False)


def _start_form(incident: Json, first: bool) -> None:
    info = api().get("/api/providers")
    providers = {p["name"]: p for p in info["providers"]}
    names = list(providers)
    with st.container(
        horizontal=True,
        horizontal_alignment="right" if first else "left",
        vertical_alignment="center",
        gap="small",
    ):
        # The choice survives page changes, which remove the widget and its own state.
        remembered = st.session_state.get("mode", info["default"])
        name = st.selectbox(
            "Mode",
            names,
            index=names.index(remembered),
            format_func=lambda n: (
                _PROVIDERS[n] if n == "replay" else f"{_PROVIDERS[n]}, {providers[n]['model']}"
            ),
            label_visibility="collapsed",
            width=210,
        )
        st.session_state["mode"] = name
        ready = providers[name]["ready"]
        misdiagnose = name == "replay" and st.checkbox(
            "Wrong-diagnosis script",
            help="The script blames a harmless deployment, so its fix will not help.",
        )
        clicked = st.button(
            "Start investigation" if first else "Investigate again",
            type="primary" if first or incident["recovery"] == "not_recovered" else "secondary",
            disabled=not ready,
        )
    if not ready:
        st.html(notice_html(providers[name]["detail"], theme.WARNING))
    if clicked:
        body = {"provider": name, "misdiagnose": misdiagnose}
        path = f"/api/incidents/{incident['id']}/investigations"
        if act(path, body):
            st.rerun()


def _status_html(investigation: Json) -> str:
    label, color = _FINISHED[investigation["status"]]
    parts = [mode_label(investigation["is_live"], investigation["model"])]
    result = investigation["result"] or {}
    if result.get("error"):
        parts.insert(0, result["error"])
    if result:
        usage = result["usage"]
        numbers = [
            f"{result['steps']} steps",
            f"{result['tool_calls']} tool calls",
            f"{result['duration_s']:.1f} s",
        ]
        if tokens := usage["input_tokens"] + usage["output_tokens"]:
            numbers.append(f"{tokens:,} tokens")
        if usage["cost_usd"] is not None:
            numbers.append(f"${usage['cost_usd']:.4f}")
        parts.append(", ".join(numbers))
    return f'{dot_html(label, color)}&ensp;<span class="secondary">{esc("  ".join(parts))}</span>'


def _log(
    investigation: Json,
    running: bool,
    status: st.delta_generator.DeltaGenerator,
    show_map: Callable[[str | None], None],
) -> st.delta_generator.DeltaGenerator:
    """Render the steps and return the side column. A running investigation is followed live."""
    left, right = st.columns([9, 4], gap="small")
    with left:
        log = st.container(key="split", gap=None)
        log.html(
            '<div class="split-head"><div class="label">Steps</div>'
            '<div class="label">Evidence</div></div>'
        )
    with right, panel("hypotheses"):
        section("Hypotheses")
        hypotheses = st.empty()
    events = new_events(investigation["id"])
    for index in range(len(events)):
        _entry(log, events, index)
    _hypotheses(events, hypotheses)
    if not running:
        status.html(_status_html(investigation))
        return right
    started = time.monotonic()
    mode = esc(mode_label(investigation["is_live"], investigation["model"]))

    def show_progress() -> None:
        seconds = f"{time.monotonic() - started:.0f} s"
        status.html(
            f'{dot_html("Running", theme.ACCENT)}&ensp;<span class="secondary">{mode} '
            f"Following for {seconds}</span>"
        )

    show_progress()
    last_call = next((e for e in reversed(events) if e["type"] == "tool_call"), None)
    if last_call:
        show_map(last_call["payload"]["arguments"].get("service"))
    try:
        for update in api().stream(investigation["id"], events[-1]["seq"] if events else 0):
            # Every pass touches the page, which lets Streamlit react to clicks right away.
            show_progress()
            if update is not None:
                events.append(update)
                if update["type"] == "tool_call":
                    show_map(update["payload"]["arguments"].get("service"))
                _entry(log, events, len(events) - 1, enter=True)
                _hypotheses(events, hypotheses)
    except ApiUnavailable:
        status.html(
            dot_html("Connection lost. The investigation continues on the server.", theme.WARNING)
        )
        st.button("Reconnect")
        return right
    st.rerun()
    return right


def _entry(
    log: st.delta_generator.DeltaGenerator, events: list[Json], index: int, enter: bool = False
) -> None:
    """One step of the log. The evidence a tool returned is connected to its step."""
    event = events[index]
    data = event["payload"]
    ids: list[str] = []
    proof = ""
    match event["type"]:
        case "tool_result":
            call: Json = next(
                (
                    e["payload"]
                    for e in reversed(events[:index])
                    if e["type"] == "tool_call" and e["payload"]["call_id"] == data["call_id"]
                ),
                {"arguments": {}, "purpose": ""},
            )
            arguments = ", ".join(f"{k}={v}" for k, v in call["arguments"].items())
            ids = data["citable_ids"]
            outcome = esc(data["summary"])
            if not data["ok"]:
                outcome = dot_html(data["summary"], theme.WARNING)
            body = (
                f'<div class="what">{esc(call["purpose"] or data["tool"])}</div>'
                f'<div class="mono secondary">{esc(data["tool"])}({esc(arguments)})</div>'
                f"<div>{outcome}</div>"
            )
            raw = json.dumps(data["data"], indent=2, ensure_ascii=False)
            proof = f"<details><summary>Show output</summary><pre>{esc(raw)}</pre></details>"
        case "hypothesis":
            label, color = _HYPOTHESIS[data["status"]]
            body = (
                f"<div>{mono_html(data['hypothesis_id'])}&ensp;{dot_html(label, color)}</div>"
                f'<div class="what">{esc(data["statement"])}</div>'
            )
            proof = f'<div class="secondary">{esc(data["reason"])}</div>'
        case "warning":
            body = notice_html(data["message"], theme.WARNING)
        case "report":
            valid = sum(c["valid"] for c in data["citations"])
            body = '<div class="what">Report submitted</div>'
            proof = f"<div>{valid} of {len(data['citations'])} citations verified</div>"
        case _:
            return
    previous = next((e for e in reversed(events[:index]) if e["type"] in _SHOWN), None)
    same_step = previous is not None and previous["payload"]["step"] == data["step"]
    number = "" if same_step else esc(data["step"])
    evidence = proof
    if ids:
        listed = "".join(f"<div>{esc(i)}</div>" for i in ids[:_SHOWN_IDS])
        more = f'<div class="secondary">and {len(ids) - _SHOWN_IDS} more</div>'
        evidence = (
            f'<div class="link"></div><div class="ids mono">{listed}'
            f"{more if len(ids) > _SHOWN_IDS else ''}</div>{proof}"
        )
    log.html(
        f'<div class="entry{" enter" if enter else ""}"><div class="action">'
        f'<div class="step">{number}</div><div>{body}</div></div>'
        f'<div class="evidence">{evidence}</div></div>'
    )


def _hypotheses(events: list[Json], target: st.delta_generator.DeltaGenerator) -> None:
    updates = [e["payload"] for e in events if e["type"] == "hypothesis"]
    latest = {data["hypothesis_id"]: data for data in updates}
    if not latest:
        target.html('<div class="secondary">None recorded yet.</div>')
        return
    target.html(
        "".join(
            f'<div class="hypothesis {data["status"]}">{mono_html(key)}&ensp;'
            f"{dot_html(*_HYPOTHESIS[data['status']])}"
            f'<div class="statement">{esc(data["statement"])}</div></div>'
            for key, data in latest.items()
        )
    )
