import json
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

from opspilot.service import OpsPilotService
from tests.conftest import RELEASE_BUG, FakeProvider, calls, run_replay

BOSS = {"actor": "Priya"}


def sse(client: TestClient, investigation_id: str, **kwargs: Any) -> Iterator[dict[str, Any]]:
    url = f"/api/investigations/{investigation_id}/stream"
    with client.stream("GET", url, **kwargs) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("data: "):
                yield json.loads(line.removeprefix("data: "))


def finished_replay(
    client: TestClient, service: OpsPilotService, misdiagnose: bool = False
) -> tuple[str, dict[str, Any]]:
    """The whole flow through HTTP, up to the pending proposal."""
    incident = client.post("/api/incidents", json={"scenario_key": RELEASE_BUG}).json()
    started = client.post(
        f"/api/incidents/{incident['id']}/investigations",
        json={"provider": "replay", "misdiagnose": misdiagnose},
    )
    assert started.status_code == 202
    service.wait(started.json()["id"], 30)
    return incident["id"], client.get(f"/api/investigations/{started.json()['id']}").json()


def test_full_flow_ends_in_recovery(client: TestClient, service: OpsPilotService) -> None:
    incident_id, investigation = finished_replay(client, service)
    before = client.get(f"/api/incidents/{incident_id}").json()
    assert before["recovery"] == "not_applied"
    assert before["health"]["payments"] == "critical"
    points = client.get("/api/metrics", params={"incident_id": incident_id}).json()["series"]
    assert len(points["payments"]["error_rate_pct"]) == 121

    proposal = investigation["proposal"]
    after = client.post(f"/api/proposals/{proposal['id']}/approve", json=BOSS).json()
    assert after["status"] == "resolved"
    assert after["recovery"] == "recovered"
    assert set(after["health"].values()) == {"healthy"}
    points = client.get("/api/metrics", params={"incident_id": incident_id}).json()["series"]
    assert len(points["payments"]["error_rate_pct"]) == 151


def test_wrong_fix_does_not_recover_and_allows_another_try(
    client: TestClient, service: OpsPilotService
) -> None:
    incident_id, investigation = finished_replay(client, service, misdiagnose=True)
    proposal_id = investigation["proposal"]["id"]
    after = client.post(f"/api/proposals/{proposal_id}/approve", json=BOSS).json()
    assert after["status"] == "open"
    assert after["recovery"] == "not_recovered"
    assert after["health"]["payments"] == "critical"

    again = client.post(
        f"/api/incidents/{incident_id}/investigations", json={"provider": "replay"}
    ).json()
    service.wait(again["id"], 30)
    proposal = client.get(f"/api/investigations/{again['id']}").json()["proposal"]
    fixed = client.post(f"/api/proposals/{proposal['id']}/approve", json=BOSS).json()
    assert fixed["recovery"] == "recovered"


def test_fix_runs_once_even_with_parallel_clicks(
    client: TestClient, service: OpsPilotService
) -> None:
    incident_id, investigation = finished_replay(client, service)
    url = f"/api/proposals/{investigation['proposal']['id']}/approve"
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: client.post(url, json=BOSS).status_code, range(8)))
    assert sorted(codes) == [200] + [409] * 7
    applied = [e for e in service.store.audit_entries(incident_id) if "applied" in e["event"]]
    assert len(applied) == 1
    assert applied[0]["actor"] == "Priya"


def test_rejected_fix_cannot_be_approved(client: TestClient, service: OpsPilotService) -> None:
    incident_id, investigation = finished_replay(client, service)
    proposal_id = investigation["proposal"]["id"]
    body = {**BOSS, "note": "Too risky"}
    assert client.post(f"/api/proposals/{proposal_id}/reject", json=body).status_code == 200
    assert client.post(f"/api/proposals/{proposal_id}/approve", json=BOSS).status_code == 409
    assert client.get(f"/api/incidents/{incident_id}").json()["recovery"] == "not_applied"
    [entry] = [e for e in client.get("/api/audit").json() if e["event"] == "fix_rejected"]
    assert entry["detail"]["note"] == "Too risky"


def test_approval_needs_a_name(client: TestClient, service: OpsPilotService) -> None:
    _, investigation = finished_replay(client, service)
    url = f"/api/proposals/{investigation['proposal']['id']}/approve"
    for body in ({}, {"actor": ""}, {"actor": "  "}, {**BOSS, "action": "restart_service"}):
        assert client.post(url, json=body).status_code == 422


def test_old_proposal_expires_with_a_new_incident(
    client: TestClient, service: OpsPilotService
) -> None:
    _, investigation = finished_replay(client, service)
    client.post("/api/incidents", json={})
    url = f"/api/proposals/{investigation['proposal']['id']}/approve"
    assert client.post(url, json=BOSS).status_code == 409


def test_stream_delivers_everything_and_resumes(
    client: TestClient, service: OpsPilotService
) -> None:
    _, investigation = finished_replay(client, service)
    *events, done = sse(client, investigation["id"])
    assert done == {"status": "completed"}
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["type"] == "report"
    by_query = list(sse(client, investigation["id"], params={"after": 5}))
    by_header = list(sse(client, investigation["id"], headers={"Last-Event-ID": "5"}))
    assert by_query == by_header == [*events[5:], done]


def test_only_one_investigation_runs_and_it_can_be_stopped(
    client: TestClient, service: OpsPilotService, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()

    def wait_for_release(_: object) -> Any:
        release.wait(20)
        return calls(("get_dependencies", {}))

    provider = FakeProvider(wait_for_release)
    monkeypatch.setattr(service, "_build_provider", lambda *_: provider)
    incident_id = client.post("/api/incidents", json={}).json()["id"]
    url = f"/api/incidents/{incident_id}/investigations"
    first = client.post(url, json={"provider": "ollama"}).json()
    assert client.post(url, json={"provider": "ollama"}).status_code == 409
    assert client.post("/api/incidents", json={}).status_code == 409
    assert client.post(f"/api/investigations/{first['id']}/stop", json={}).status_code == 202
    release.set()
    service.wait(first["id"], 10)
    row = client.get(f"/api/investigations/{first['id']}").json()
    assert row["status"] == "cancelled"
    assert row["proposal"] is None
    assert client.post(f"/api/investigations/{first['id']}/stop", json={}).status_code == 409


def test_live_provider_must_be_ready(client: TestClient) -> None:
    incident_id = client.post("/api/incidents", json={}).json()["id"]
    url = f"/api/incidents/{incident_id}/investigations"
    refused = client.post(url, json={"provider": "anthropic"})
    assert refused.status_code == 409
    assert "ANTHROPIC_API_KEY" in refused.json()["detail"]
    assert client.post(url, json={"provider": "gpt"}).status_code == 422


def test_scenario_list_shows_symptoms_only(client: TestClient) -> None:
    scenarios = client.get("/api/scenarios").json()
    assert len(scenarios) == 12
    assert all(set(s) == {"key", "title"} for s in scenarios)


def test_unknown_objects(client: TestClient) -> None:
    for path in ("incidents/x", "investigations/x", "investigations/x/stream"):
        assert client.get(f"/api/{path}").status_code == 404
    assert client.post("/api/incidents", json={"scenario_key": "x"}).status_code == 404
    assert client.post("/api/proposals/x/approve", json=BOSS).status_code == 404
    assert client.get("/api/incidents/current").json() is None


def test_audit_log_contains_tool_calls_and_decisions(
    client: TestClient, service: OpsPilotService
) -> None:
    _, investigation = finished_replay(client, service)
    client.post(f"/api/proposals/{investigation['proposal']['id']}/approve", json=BOSS)
    entries = client.get("/api/audit").json()
    events = [e["event"] for e in reversed(entries)]
    assert events[:2] == ["incident_started", "investigation_started"]
    assert events[-2:] == ["investigation_finished", "fix_approved_and_applied"]
    assert events.count("tool_call") == events.count("tool_result") == 10


def test_interrupted_run_is_marked_after_a_restart(service: OpsPilotService) -> None:
    incident_id = service.break_system(None, "tester")["id"]
    investigation_id = service.store.create_investigation(incident_id, "ollama", "m", True)
    assert service.store.interrupt_running() == 1
    assert service.investigation(investigation_id)["status"] == "interrupted"


def test_crash_in_the_agent_is_reported(
    service: OpsPilotService, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider(RuntimeError("secret detail"))
    monkeypatch.setattr(service, "_build_provider", lambda *_: provider)
    _, investigation = run_replay(service)
    assert investigation["status"] == "failed"
    assert investigation["result"]["error"] == "Internal error: RuntimeError"


def test_recovery_is_revealed_over_time(service: OpsPilotService) -> None:
    service.settings.recovery_reveal_s = 1000
    incident_id, investigation = run_replay(service)
    after = service.approve(investigation["proposal"]["id"], "tester", "")
    assert after["recovery"] == "verifying"
    assert after["health"]["payments"] == "critical"
    service.settings.recovery_reveal_s = 0
    assert service.incident(incident_id)["recovery"] == "recovered"
