"""Streamlit entry point: streamlit run dashboard/app.py"""

import sys
from pathlib import Path

import streamlit as st
from streamlit.navigation.page import StreamlitPage

# `streamlit run` puts this folder on the path instead of the project root.
ROOT = str(Path(__file__).resolve().parent.parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from dashboard import theme  # noqa: E402
from dashboard.client import ApiError, SessionExpired, api, is_public  # noqa: E402
from dashboard.components import text  # noqa: E402
from dashboard.guard import guarded  # noqa: E402
from dashboard.motion import enter_page  # noqa: E402
from dashboard.state import operator, register_pages, show_notification  # noqa: E402
from dashboard.views import audit, evaluation, investigation, overview, report  # noqa: E402

FAVICON = str(Path(__file__).parent / "favicon.svg")
MODES = {"replay": "Replay (scripted)", "ollama": "Ollama", "anthropic": "Anthropic"}

DEMO_NOTE = (
    "<strong>Public demo, replay only.</strong> Investigations play back a script. No AI model "
    "runs. Your session is separate from other visitors and is deleted when it ends."
)


def main() -> None:
    st.set_page_config(page_title="OpsPilot", page_icon=FAVICON, layout="wide")
    st.html(theme.STYLESHEET)
    pages = {
        "overview": st.Page(overview.render, title="Overview", url_path="overview", default=True),
        "investigation": st.Page(
            investigation.render, title="Investigation", url_path="investigation"
        ),
        "report": st.Page(report.render, title="Report", url_path="report"),
        "evaluation": st.Page(evaluation.render, title="Evaluation", url_path="evaluation"),
        "audit": st.Page(audit.render, title="Audit log", url_path="audit"),
    }
    register_pages(pages)
    page = st.navigation(list(pages.values()), position="hidden")
    name = next(key for key, item in pages.items() if item.title == page.title)
    enter_page(name)
    _masthead(pages, name)
    if is_public():
        st.html(f'<div class="demo-note">{DEMO_NOTE}</div>')
    show_notification()
    with st.container(key=f"page-{name}", gap=None):
        guarded(page.run)()


def _masthead(pages: dict[str, StreamlitPage], current: str) -> None:
    with st.container(key="masthead", horizontal=True, vertical_alignment="center", gap="medium"):
        st.html('<div class="wordmark">OpsPilot</div>', width="content")
        for name, item in pages.items():
            state = "active" if name == current else name
            with st.container(key=f"nav-{state}", width="content"):
                st.page_link(item)
        st.space("stretch")
        with st.popover(f"Operator: {operator()}"):
            st.text_input(
                "Operator", key="operator_name", placeholder="operator", max_chars=60,
                help="Recorded in the audit log.",
            )  # fmt: skip
            text(f"Mode: {_mode()}", secondary=True)


def _mode() -> str:
    try:
        chosen = st.session_state.get("mode") or api().get("/api/providers")["default"]
    except (ApiError, SessionExpired):
        return "unknown, no connection"
    return MODES[chosen]


if __name__ == "__main__":
    main()
