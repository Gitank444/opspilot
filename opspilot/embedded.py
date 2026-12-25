"""Runs the API inside the Streamlit process, for hosts that start a single command."""

import logging
import socket
import threading
import time

import httpx
import uvicorn

from opspilot.api.app import create_app
from opspilot.config import public_settings

HOST = "127.0.0.1"
THREAD_NAME = "opspilot-api"
START_TIMEOUT_S = 60.0
_lock = threading.Lock()
logger = logging.getLogger(__name__)


class BackendError(Exception):
    """The API did not start."""


class BackendThread(threading.Thread):
    def __init__(self) -> None:
        super().__init__(name=THREAD_NAME, daemon=True)
        # Binding here lets the system pick a free port, and nobody can take it in between.
        self._socket = socket.create_server((HOST, 0))
        self.url = f"http://{HOST}:{self._socket.getsockname()[1]}"
        app = create_app(settings=public_settings())
        self.server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))

    def run(self) -> None:
        try:
            self.server.run(sockets=[self._socket])
        finally:
            self._socket.close()

    def wait_until_healthy(self) -> None:
        deadline = time.monotonic() + START_TIMEOUT_S
        while self.is_alive() and time.monotonic() < deadline:
            try:
                if httpx.get(f"{self.url}/api/health", timeout=2.0).is_success:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        self.server.should_exit = True
        raise BackendError("The API did not become healthy.")


def ensure_backend() -> str:
    """URL of the one API server of this process. Starts it on the first call only.

    The running thread itself is the record. Streamlit re-imports modules after a code update,
    which would reset a module variable and leave the old server running.
    """
    with _lock:
        for thread in threading.enumerate():
            if thread.name != THREAD_NAME:
                continue
            if isinstance(thread, BackendThread) and not thread.server.should_exit:
                return thread.url
            server = getattr(thread, "server", None)  # from before a code update
            if server is not None:
                server.should_exit = True
        thread = BackendThread()
        thread.start()
        thread.wait_until_healthy()
        logger.info("API started")
        return thread.url
