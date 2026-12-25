"""Decides on the server when something may animate.

Streamlit reruns the script all the time. CSS starts an animation when an element appears or its
animation name changes, so the markup must stay identical while the state is unchanged.
"""

from typing import Any

import streamlit as st

_VISIT = "motion_visit"
_PAGE = "motion_page"


def enter_page(page: str) -> None:
    """Call once per run. A new visit starts when the page differs from the previous run."""
    if st.session_state.get(_PAGE) != page:
        st.session_state[_PAGE] = page
        st.session_state[_VISIT] = st.session_state.get(_VISIT, 0) + 1


def _visit() -> int:
    return int(st.session_state.get(_VISIT, 0))


def transition(slot: str, state: Any) -> tuple[str, Any]:
    """CSS class and previous state for content that changes while the page is open.

    The class is empty on a fresh visit. It alternates between "a" and "b" with every change, which
    restarts the animation, and stays the same on reruns without a change.
    """
    memory = st.session_state.setdefault("motion_slots", {})
    known = memory.get(slot)
    if known is None or known["visit"] != _visit():
        known = {"visit": _visit(), "state": state, "previous": None, "class": ""}
    elif known["state"] != state:
        flipped = "b" if known["class"] == "a" else "a"
        known = {"visit": _visit(), "state": state, "previous": known["state"], "class": flipped}
    memory[slot] = known
    return known["class"], known["previous"]


def first_visit(item: str) -> bool:
    """True during the first visit in which `item` is shown, including reruns of that visit."""
    seen: dict[str, int] = st.session_state.setdefault("motion_seen", {})
    return seen.setdefault(item, _visit()) == _visit()
