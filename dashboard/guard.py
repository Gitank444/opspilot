"""Turns errors into short messages. Used for whole pages and for parts that refresh alone."""

import logging
from collections.abc import Callable
from functools import wraps
from typing import ParamSpec

import streamlit as st

from dashboard.client import ApiError, ApiUnavailable, SessionExpired, forget_session, is_public
from dashboard.state import notify

P = ParamSpec("P")
logger = logging.getLogger(__name__)


def guarded(render: Callable[P, None]) -> Callable[P, None]:
    @wraps(render)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            render(*args, **kwargs)
        except SessionExpired:
            forget_session()
            st.session_state.clear()
            notify("Your demo session expired. This is a new one.")
            st.rerun()
        except ApiUnavailable as exc:
            local = f"{exc} Start everything with: python run.py"
            public = "The demo is not responding. Please try again in a moment."
            _problem(render, public if is_public() else local, retry=True)
        except ApiError as exc:
            _problem(render, str(exc), retry=is_public())
        except Exception:
            if not is_public():
                raise
            logger.exception("Page failed")
            _problem(render, "Something went wrong on this page. Please try again.", retry=True)

    return wrapper


def _problem(render: Callable[..., None], message: str, retry: bool) -> None:
    name = getattr(render, "__name__", "page")
    with st.container(key=f"problem-{name}"):
        st.error(message)
        if retry:
            st.button("Try again", key=f"retry-{name}")
