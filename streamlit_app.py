"""Public demo entry point: streamlit run streamlit_app.py

Always runs in public demo mode: scripted replay only, one private session per visitor.
For local use with Ollama or the Anthropic API, start `python run.py` instead.
"""

import logging
import os

import streamlit as st

# Before numpy loads: its thread pool reserves hundreds of MB and brings nothing at this size.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from dashboard.app import main
from opspilot.embedded import ensure_backend


def start() -> None:
    try:
        os.environ["OPSPILOT_API_URL"] = ensure_backend()
    except Exception:
        logging.getLogger(__name__).exception("The API could not be started")
        st.error("The demo could not start. Please reload the page in a minute.")
        return
    main()


start()
