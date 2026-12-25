"""Dashboard tests against a real API server on a free port, with replay instead of an LLM."""

import socket
import threading
import time
from collections.abc import Callable, Iterator

import pytest
import uvicorn
from streamlit.testing.v1 import AppTest

from opspilot.api.app import create_app
from opspilot.service import OpsPilotService
from tests.conftest import INJECTION, RELEASE_BUG, run_replay

PAGES = ("overview", "investigation", "report", "evaluation", "audit")
OpenPage = Callable[[str], AppTest]


@pytest.fixture
def open_page(service: OpsPilotService, monkeypatch: pytest.MonkeyPatch) -> Iterator[OpenPage]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(create_app(service), port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    monkeypatch.setenv("OPSPILOT_API_URL", f"http://127.0.0.1:{port}")

    def open_(name: str) -> AppTest:
        script = f"from dashboard.views import {name}\n{name}.render()"
        return AppTest.from_string(script, default_timeout=30)

    yield open_
    server.should_exit = True
    thread.join(5)


def html(app: AppTest) -> str:
    parts = [str(e.proto.body) for e in app.get("html")]
    return " ".join(parts + [str(m.value) for m in app.markdown])


def click(app: AppTest, label: str) -> AppTest:
    return next(b for b in app.button if b.label == label).click().run()


def test_every_page_works_without_data(open_page: OpenPage) -> None:
    for name in PAGES:
        app = open_page(name).run()
        assert not app.exception, name
        assert not app.error, name
    assert "Not yet run" in html(open_page("evaluation").run())
    assert "No report yet" in html(open_page("report").run())


def test_navigation_entry_point_starts(open_page: OpenPage) -> None:
    app = AppTest.from_file("../dashboard/app.py", default_timeout=30).run()
    assert not app.exception
    assert "All systems normal" in html(app)


def test_api_down_shows_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPSPILOT_API_URL", "http://127.0.0.1:9")
    app = AppTest.from_file("../dashboard/app.py", default_timeout=30).run()
    assert not app.exception
    assert "python run.py" in app.error[0].value


def test_break_investigate_approve_recover(open_page: OpenPage, service: OpsPilotService) -> None:
    overview = open_page("overview").run()
    overview.selectbox[0].select(RELEASE_BUG)
    click(overview, "Break the system")
    assert "Checkout failures" in html(overview)
    assert "Investigate" in [b.label for b in overview.button]

    live = click(open_page("investigation").run(), "Start investigation")
    assert not live.exception
    assert "Completed." in html(live)
    assert "Replay" in html(live)
    assert "search_logs" in html(live)
    assert "Supported" in html(live)

    report = open_page("report").run()
    assert "4 of 4" not in html(report)
    assert "3 of 3" in html(report)
    assert "DEP-4417" in html(report)
    click(report, "Approve fix")
    assert not report.exception
    assert "Recovered. All services" in html(report)
    assert "Approve fix" not in [b.label for b in report.button]
    assert "5 of 5" in html(open_page("overview").run())


def test_reruns_and_page_changes_never_repeat_an_action(
    open_page: OpenPage, service: OpsPilotService
) -> None:
    incident_id = service.break_system(RELEASE_BUG, "tester")["id"]
    live = click(open_page("investigation").run(), "Start investigation")
    for _ in range(3):
        live.run()
    assert len(service.incident(incident_id)["investigations"]) == 1

    report = click(open_page("report").run(), "Approve fix")
    for _ in range(3):
        report.run()
    open_page("report").run()
    applied = [e for e in service.store.audit_entries() if e["event"] == "fix_approved_and_applied"]
    assert len(applied) == 1


def test_click_in_a_stale_tab_shows_the_existing_decision(
    open_page: OpenPage, service: OpsPilotService
) -> None:
    _, investigation = run_replay(service)
    tab = open_page("report").run()
    service.reject(investigation["proposal"]["id"], "colleague", "no")
    click(tab, "Approve fix")
    assert "Rejected by colleague" in html(tab)
    assert service.current_incident()["recovery"] == "not_applied"  # type: ignore[index]


def test_wrong_fix_is_shown_as_not_recovered(open_page: OpenPage, service: OpsPilotService) -> None:
    run_replay(service, misdiagnose=True)
    report = click(open_page("report").run(), "Approve fix")
    assert "Not recovered." in html(report)


def test_untrusted_text_is_escaped(open_page: OpenPage, service: OpsPilotService) -> None:
    incident_id = service.break_system(INJECTION, "tester")["id"]
    investigation_id = service.store.create_investigation(incident_id, "replay", "m", False)
    payload = {
        "step": 1,
        "call_id": "c",
        "tool": "search_logs",
        "arguments": {"contains": "<script>alert(1)</script>"},
        "purpose": "<img src=x onerror=alert(1)>",
    }
    result = {
        "step": 1,
        "call_id": "c",
        "tool": "search_logs",
        "ok": True,
        "summary": "<img src=y>",
        "data": {"message": "</pre><script>alert(2)</script>"},
        "citable_ids": ["<img src=z>"],
        "duration_ms": 1,
    }
    service.store.add_event(investigation_id, "tool_call", payload)
    service.store.add_event(investigation_id, "tool_result", result)
    service.store.finish_investigation(investigation_id, "failed", {}, None)
    page = html(open_page("investigation").run())
    assert "<script>" not in page
    assert "<img" not in page
    assert "&lt;img" in page
