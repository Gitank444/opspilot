"""HTTP client for the OpsPilot API. The dashboard has no other access to the backend."""

import contextlib
import json
import os
from collections.abc import Iterator
from typing import Any

import httpx
import streamlit as st

DEFAULT_URL = "http://127.0.0.1:8000"
Json = dict[str, Any]


class ApiError(Exception):
    """The API refused a request. The message is safe to show."""


class ApiUnavailable(ApiError):
    """The API cannot be reached."""


class SessionExpired(Exception):
    """The demo session of this visitor is gone. Not an ApiError, so no page swallows it."""


class ApiClient:
    """`session_id` identifies the visitor in the public demo. Locally there is none."""

    def __init__(self, base_url: str, session_id: str | None = None) -> None:
        self.base_url = base_url
        self._public: bool | None = None
        self._http = httpx.Client(
            base_url=base_url,
            timeout=httpx.Timeout(20.0, connect=3.0),
            headers={"X-OpsPilot-Session": session_id} if session_id else None,
        )

    @property
    def public_demo(self) -> bool:
        if self._public is None:
            self._public = bool(self.get("/api/health").get("public_demo"))
        return self._public

    def close_session(self) -> None:
        with contextlib.suppress(httpx.HTTPError):
            self._http.delete("/api/sessions", timeout=3.0)
        self._http.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiUnavailable(f"No answer from the OpsPilot API at {self.base_url}.") from exc
        if response.is_error:
            raise _error(response)
        return response.json()

    def get(self, path: str, **params: Any) -> Any:
        return self._request("GET", path, params={k: v for k, v in params.items() if v is not None})

    def post(self, path: str, body: Json) -> Any:
        return self._request("POST", path, json=body)

    def stream(self, investigation_id: str, after: int) -> Iterator[Json | None]:
        """Yield events as they arrive, and None for every heartbeat. Ends with the run."""
        url = f"/api/investigations/{investigation_id}/stream"
        try:
            with self._http.stream(
                "GET", url, params={"after": after}, timeout=httpx.Timeout(15.0, connect=3.0)
            ) as response:
                if response.is_error:
                    response.read()
                    raise _error(response)
                event_type = ""
                for line in response.iter_lines():
                    if line.startswith(":"):
                        yield None
                    elif line.startswith("event: "):
                        event_type = line.removeprefix("event: ")
                    elif line.startswith("data: "):
                        if event_type == "done":
                            return
                        event: Json = json.loads(line.removeprefix("data: "))
                        yield event
        except httpx.HTTPError as exc:
            raise ApiUnavailable("The live connection was interrupted.") from exc


def _error(response: httpx.Response) -> Exception:
    message = _error_message(response)
    return SessionExpired(message) if response.status_code == 401 else ApiError(message)


def _error_message(response: httpx.Response) -> str:
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"The API answered with HTTP {response.status_code}."
    if isinstance(detail, list):  # FastAPI validation errors
        return "; ".join(str(item.get("msg", item)) for item in detail)
    return str(detail)


@st.cache_resource(show_spinner=False)
def _client(base_url: str) -> ApiClient:
    return ApiClient(base_url)


@st.cache_resource(show_spinner=False, scope="session", on_release=ApiClient.close_session)
def _visitor(base_url: str) -> ApiClient:
    """One per browser session. Streamlit releases it when the visitor leaves."""
    return ApiClient(base_url, _client(base_url).post("/api/sessions", {})["session_id"])


def _base_url() -> str:
    return os.environ.get("OPSPILOT_API_URL", DEFAULT_URL)


def api() -> ApiClient:
    shared = _client(_base_url())
    return _visitor(_base_url()) if shared.public_demo else shared


def is_public() -> bool:
    try:
        return _client(_base_url()).public_demo
    except ApiError:
        return False


def forget_session() -> None:
    _visitor.clear()
