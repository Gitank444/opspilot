"""The public demo: private sessions, replay only, limits, one embedded server."""

import filecmp
import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from opspilot import embedded
from opspilot.api.app import create_app
from opspilot.api.limits import MAX_BODY_BYTES
from opspilot.config import ROOT, Settings, public_settings
from opspilot.providers.base import ProviderError
from opspilot.providers.factory import build_live_provider
from opspilot.rag.retriever import HybridRetriever
from opspilot.sessions import SessionError, SessionManager
from tests.conftest import RELEASE_BUG, FakeProvider, calls
from tests.test_dashboard import click, html

BOSS = {"actor": "Priya"}
Headers = dict[str, str]


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def demo_settings() -> Settings:
    settings = public_settings()
    settings.replay_delay_s = settings.recovery_reveal_s = 0
    settings.max_sessions = 3
    settings.max_investigations = 2
    return settings


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def sessions(
    demo_settings: Settings, retriever: HybridRetriever, clock: Clock
) -> Iterator[SessionManager]:
    manager = SessionManager(demo_settings, lambda: retriever, clock)
    yield manager
    manager.shutdown()


@pytest.fixture
def demo(sessions: SessionManager) -> Iterator[TestClient]:
    app = create_app(sessions=sessions)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def visitor(demo: TestClient) -> Headers:
    response = demo.post("/api/sessions")
    assert response.status_code == 201
    return {"X-OpsPilot-Session": response.json()["session_id"]}


def break_system(demo: TestClient, who: Headers) -> str:
    body = {"scenario_key": RELEASE_BUG}
    return str(demo.post("/api/incidents", json=body, headers=who).json()["id"])


def investigate(demo: TestClient, sessions: SessionManager, who: Headers) -> dict[str, Any]:
    incident = break_system(demo, who)
    url = f"/api/incidents/{incident}/investigations"
    started = demo.post(url, json={"provider": "replay"}, headers=who).json()
    sessions.get(who["X-OpsPilot-Session"]).wait(started["id"], 30)
    row: dict[str, Any] = demo.get(f"/api/investigations/{started['id']}", headers=who).json()
    return row


def block(monkeypatch: pytest.MonkeyPatch, service: Any) -> threading.Event:
    """Make the next investigation of this session wait until the returned event is set."""
    release = threading.Event()

    def wait(_: object) -> Any:
        release.wait(20)
        return calls(("get_dependencies", {}))

    provider = FakeProvider(wait, is_live=False)
    monkeypatch.setattr(service, "_build_provider", lambda *_: provider)
    return release


# --- isolation ----------------------------------------------------------------------------


def test_every_visitor_route_needs_a_valid_session(demo: TestClient) -> None:
    public = {"/api/health", "/api/providers", "/api/topology", "/api/scenarios"}
    public |= {"/api/evaluation", "/api/sessions"}
    bodies = {"investigations": {"provider": "replay"}, "approve": BOSS, "reject": BOSS}
    checked = 0
    for path, methods in demo.get("/openapi.json").json()["paths"].items():
        if path in public:
            continue
        url = path.replace("{", "").replace("}", "")
        for method in methods:
            body = bodies.get(path.rsplit("/", 1)[-1], {}) if method == "post" else None
            for headers in ({}, {"X-OpsPilot-Session": "guessed"}):
                response = demo.request(method, url, json=body, headers=headers)
                assert response.status_code == 401, (method, path)
            checked += 1
    assert checked == 12


def test_visitors_cannot_see_change_or_approve_each_others_data(
    demo: TestClient, sessions: SessionManager
) -> None:
    alice, bob = visitor(demo), visitor(demo)
    owned = investigate(demo, sessions, alice)
    incident, run, proposal = owned["incident_id"], owned["id"], owned["proposal"]["id"]

    assert demo.get("/api/incidents/current", headers=bob).json() is None
    assert demo.get("/api/audit", headers=bob).json() == []
    assert demo.get("/api/audit", params={"incident_id": incident}, headers=bob).json() == []
    for path in (
        f"incidents/{incident}",
        f"metrics?incident_id={incident}",
        f"investigations/{run}",
        f"investigations/{run}/events",
        f"investigations/{run}/stream",
    ):
        assert demo.get(f"/api/{path}", headers=bob).status_code == 404, path
        assert demo.get(f"/api/{path}", headers=alice).status_code == 200, path
    for path, body in (
        (f"incidents/{incident}/investigations", {"provider": "replay"}),
        (f"investigations/{run}/stop", {}),
        (f"proposals/{proposal}/approve", BOSS),
        (f"proposals/{proposal}/reject", BOSS),
    ):
        assert demo.post(f"/api/{path}", json=body, headers=bob).status_code == 404, path

    # Bob breaking his own system must not close Alice's incident or expire her proposal.
    break_system(demo, bob)
    fixed = demo.post(f"/api/proposals/{proposal}/approve", json=BOSS, headers=alice).json()
    assert fixed["recovery"] == "recovered"
    assert demo.get("/api/incidents/current", headers=bob).json()["status"] == "open"


def test_two_visitors_investigate_at_the_same_time(
    demo: TestClient, sessions: SessionManager
) -> None:
    results: dict[str, dict[str, Any]] = {}
    people = {"alice": visitor(demo), "bob": visitor(demo)}

    def run(name: str) -> None:
        results[name] = investigate(demo, sessions, people[name])

    threads = [threading.Thread(target=run, args=(name,)) for name in people]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    for name, who in people.items():
        assert results[name]["status"] == "completed"
        audit = demo.get("/api/audit", headers=who).json()
        assert {e["incident_id"] for e in audit} == {results[name]["incident_id"]}


# --- session lifetime ---------------------------------------------------------------------


def test_session_ids_are_long_random_and_not_stored(sessions: SessionManager) -> None:
    first, second = sessions.create(), sessions.create()
    assert first != second
    assert len(first) >= 43  # 32 random bytes
    assert first not in repr(sessions._sessions)


def test_idle_and_old_sessions_expire_and_their_data_is_deleted(
    sessions: SessionManager, clock: Clock
) -> None:
    idle, active = sessions.create(), sessions.create()
    folder = Path(sessions._temporary.name)
    assert len(list(folder.iterdir())) == 2
    clock.now = sessions.settings.session_idle_s - 1
    sessions.get(active)
    clock.now += 2
    with pytest.raises(SessionError):
        sessions.get(idle)
    sessions.sweep()
    assert sessions.active == len(list(folder.iterdir())) == 1
    while clock.now < sessions.settings.session_max_age_s:
        sessions.get(active)
        clock.now += 1000
    with pytest.raises(SessionError):
        sessions.get(active)


def test_closing_a_session_stops_its_investigation(
    demo: TestClient, sessions: SessionManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    who = visitor(demo)
    service = sessions.get(who["X-OpsPilot-Session"])
    release = block(monkeypatch, service)
    incident = break_system(demo, who)
    url = f"/api/incidents/{incident}/investigations"
    run = demo.post(url, json={"provider": "replay"}, headers=who).json()["id"]
    assert demo.delete("/api/sessions", headers=who).status_code == 204
    assert demo.get("/api/incidents/current", headers=who).status_code == 401
    folder = Path(sessions._temporary.name)
    assert len(list(folder.iterdir())) == 1  # still in use by the running thread
    release.set()
    service.wait(run, 10)
    assert service.investigation(run)["status"] == "cancelled"
    sessions.sweep()
    assert list(folder.iterdir()) == []


# --- replay only --------------------------------------------------------------------------


def test_public_mode_ignores_keys_and_live_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-value")
    monkeypatch.setenv("OPSPILOT_PROVIDER", "anthropic")
    monkeypatch.setenv("OPSPILOT_EMBEDDINGS", "ollama")
    settings = public_settings()
    assert settings.anthropic_api_key is None
    assert (settings.provider, settings.embeddings) == ("replay", "lsa")


def test_public_mode_cannot_call_a_live_model(
    demo: TestClient, sessions: SessionManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    who = visitor(demo)
    service = sessions.get(who["X-OpsPilot-Session"])

    def never(*_: object) -> Any:
        raise AssertionError("a live provider was built")

    monkeypatch.setattr(service, "_live_provider", never)
    incident = break_system(demo, who)
    for name in ("ollama", "anthropic"):
        url = f"/api/incidents/{incident}/investigations"
        assert demo.post(url, json={"provider": name}, headers=who).status_code == 403
        with pytest.raises(ProviderError):
            build_live_provider(sessions.settings, name)
    offered = demo.get("/api/providers").json()
    assert [p["name"] for p in offered["providers"]] == ["replay"]


# --- limits -------------------------------------------------------------------------------


def test_session_limit_frees_up_when_someone_leaves(demo: TestClient) -> None:
    people = [visitor(demo) for _ in range(3)]
    full = demo.post("/api/sessions")
    assert full.status_code == 429
    assert "demo is full" in full.json()["detail"]
    demo.delete("/api/sessions", headers=people[0])
    visitor(demo)


def test_concurrent_investigation_limit(
    demo: TestClient, sessions: SessionManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    people = [visitor(demo) for _ in range(3)]
    services = [sessions.get(who["X-OpsPilot-Session"]) for who in people]
    releases = [block(monkeypatch, service) for service in services]
    urls = [f"/api/incidents/{break_system(demo, who)}/investigations" for who in people]
    body = {"provider": "replay"}
    first = demo.post(urls[0], json=body, headers=people[0])
    assert first.status_code == 202
    # A refused duplicate must not use up a slot.
    assert demo.post(urls[0], json=body, headers=people[0]).status_code == 409
    second = demo.post(urls[1], json=body, headers=people[1])
    assert second.status_code == 202
    assert demo.post(urls[2], json=body, headers=people[2]).status_code == 429
    services[0].stop_all()
    releases[0].set()
    services[0].wait(first.json()["id"], 10)
    third = demo.post(urls[2], json=body, headers=people[2])
    assert third.status_code == 202
    for index, run in ((1, second), (2, third)):
        services[index].stop_all()
        releases[index].set()
        services[index].wait(run.json()["id"], 10)


def test_investigation_time_limit(demo: TestClient, sessions: SessionManager) -> None:
    sessions.settings.max_investigation_s = 0.05
    sessions.settings.replay_delay_s = 0.1
    run = investigate(demo, sessions, visitor(demo))
    assert run["status"] == "cancelled"
    assert "The demo allows" in run["result"]["error"]
    assert run["proposal"] is None


def test_input_limits(demo: TestClient) -> None:
    who = visitor(demo)
    long = "x" * (MAX_BODY_BYTES + 1)
    assert demo.post("/api/incidents", json={"actor": long}, headers=who).status_code == 413
    chunks = iter([b"{}"])
    assert demo.post("/api/incidents", content=chunks, headers=who).status_code == 413
    for body in ({"actor": "x" * 61}, {"scenario_key": "x" * 61}):
        assert demo.post("/api/incidents", json=body, headers=who).status_code == 422
    note = {"actor": "x", "note": "x" * 501}
    assert demo.post("/api/proposals/x/approve", json=note, headers=who).status_code == 422


def test_unexpected_errors_reveal_nothing(
    demo: TestClient, sessions: SessionManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    who = visitor(demo)

    def crash() -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(sessions.get(who["X-OpsPilot-Session"]), "current_incident", crash)
    response = demo.get("/api/incidents/current", headers=who)
    assert response.status_code == 500
    assert response.json() == {"detail": "Something went wrong. Please try again."}


# --- the real entry point -----------------------------------------------------------------


def api_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == embedded.THREAD_NAME]


@pytest.fixture
def quick_backend(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("OPSPILOT_API_URL", "")  # restored afterwards
    monkeypatch.setenv("OPSPILOT_REPLAY_DELAY_S", "0")
    monkeypatch.setenv("OPSPILOT_RECOVERY_REVEAL_S", "0")
    yield
    for thread in api_threads():
        assert isinstance(thread, embedded.BackendThread)
        thread.server.should_exit = True
        thread.join(10)


def open_app() -> AppTest:
    return AppTest.from_file("../streamlit_app.py", default_timeout=60)


def test_only_one_server_with_parallel_starts_and_reruns(quick_backend: None) -> None:
    urls: list[str] = []
    starts = [
        threading.Thread(target=lambda: urls.append(embedded.ensure_backend())) for _ in range(8)
    ]
    for start in starts:
        start.start()
    for start in starts:
        start.join(60)
    assert len(urls) == 8
    assert len(set(urls)) == len(api_threads()) == 1
    assert httpx.get(f"{urls[0]}/api/health").json()["public_demo"] is True
    app = open_app().run()
    for _ in range(3):
        app.run()
    assert not app.exception
    assert not app.error
    assert embedded.ensure_backend() == urls[0]
    assert len(api_threads()) == 1


def test_server_from_before_a_code_update_is_replaced(
    quick_backend: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_url = embedded.ensure_backend()
    [old] = api_threads()
    reloaded = type("BackendThread", (embedded.BackendThread,), {})
    monkeypatch.setattr(embedded, "BackendThread", reloaded)
    assert embedded.ensure_backend() != old_url
    old.join(10)
    assert len(api_threads()) == 1


def test_expired_session_gets_a_new_one_with_a_message(quick_backend: None) -> None:
    app = open_app().run()
    app.selectbox[0].select(RELEASE_BUG)
    click(app, "Break the system")
    assert any(b.label == "Investigate" for b in app.button)
    [thread] = api_threads()
    assert isinstance(thread, embedded.BackendThread)
    manager = thread.server.config.app.state.sessions  # type: ignore[union-attr]
    manager._sessions.clear()
    app.run()
    assert not app.exception
    assert not app.error
    assert "expired" in app.toast[0].value
    assert not any(b.label == "Investigate" for b in app.button)


def test_public_page_is_labelled_and_never_shows_a_traceback(
    quick_backend: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = open_app().run()
    assert "Public demo, replay only" in html(app)

    def crash(*_: object) -> str:
        raise RuntimeError("secret detail")

    monkeypatch.setattr("dashboard.views.overview.kpis_html", crash)
    app.run()
    assert not app.exception
    assert "Something went wrong" in app.error[0].value
    assert "secret" not in json.dumps([e.value for e in app.error])


def test_start_failure_is_a_short_message(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> str:
        raise embedded.BackendError("secret detail")

    monkeypatch.setattr(embedded, "ensure_backend", fail)
    app = open_app().run()
    assert not app.exception
    assert "could not start" in app.error[0].value


def test_fonts_are_served_from_both_entry_points() -> None:
    names = [p.name for p in (ROOT / "dashboard" / "static" / "fonts").iterdir()]
    folders = (ROOT / "dashboard" / "static" / "fonts", ROOT / "static" / "fonts")
    match, mismatch, errors = filecmp.cmpfiles(*folders, names, shallow=False)
    assert (len(match), mismatch, errors) == (len(names), [], [])


def test_backend_starts_quickly_after_the_first_time(quick_backend: None) -> None:
    embedded.ensure_backend()
    started = time.perf_counter()
    embedded.ensure_backend()
    assert time.perf_counter() - started < 0.1
