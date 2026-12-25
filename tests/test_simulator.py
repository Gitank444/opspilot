import pytest

from opspilot.simulator.actions import FixAction
from opspilot.simulator.generator import build_aftermath, build_healthy, build_incident
from opspilot.simulator.models import SERVICES
from opspilot.simulator.scenarios import SCENARIOS, ScenarioSpec
from opspilot.simulator.topology import BASELINES, health_status
from opspilot.vault.ground_truth import GROUND_TRUTH, fix_is_correct

ALL = pytest.mark.parametrize("spec", SCENARIOS, ids=lambda s: s.key)


def test_suite_covers_enough_ground() -> None:
    assert len(SCENARIOS) == 12
    assert {s.key for s in SCENARIOS} == set(GROUND_TRUTH)
    assert len({t.category for t in GROUND_TRUTH.values()}) >= 6
    assert {t.service for t in GROUND_TRUTH.values()} == set(SERVICES)


@ALL
def test_generation_is_reproducible(spec: ScenarioSpec) -> None:
    first = build_incident(spec.key)
    build_incident.cache_clear()
    assert build_incident(spec.key) == first


@ALL
def test_ids_are_unique_and_logs_are_ordered(spec: ScenarioSpec) -> None:
    view = build_incident(spec.key)
    ids = [log.id for log in view.logs]
    assert len(ids) == len(set(ids)) > 900
    assert [log.ts for log in view.logs] == sorted(log.ts for log in view.logs)
    assert all(view.window_start <= log.ts <= view.now for log in view.logs)


@ALL
def test_every_scenario_has_red_herrings(spec: ScenarioSpec) -> None:
    truth = GROUND_TRUTH[spec.key]
    assert any(d.id != truth.deployment_id for d in spec.deployments), "no harmless deployment"
    affected = {e.service for e in spec.effects}
    assert any(r.level == "WARN" and r.service not in affected for r in spec.logs) or any(
        r.level == "WARN" and r.start == 120 for r in spec.logs
    ), "no unrelated warning"


@ALL
def test_only_the_right_fix_recovers_the_system(spec: ScenarioSpec) -> None:
    def all_healthy(fixed: bool) -> bool:
        after = build_aftermath(spec.key, fixed)
        return all(
            health_status(
                s, after[s]["latency_p95_ms"][-1].value, after[s]["error_rate_pct"][-1].value
            )
            == "healthy"
            for s in SERVICES
        )

    assert all_healthy(True)
    assert not all_healthy(False)


def test_healthy_system_stays_at_its_baseline() -> None:
    view = build_healthy()
    for service in SERVICES:
        latest = view.metrics[service]["latency_p95_ms"][-1].value
        assert latest == pytest.approx(BASELINES[service]["latency_p95_ms"], rel=0.3)
    assert not view.deployments


def test_fix_check_needs_action_service_and_deployment() -> None:
    def fix(action: str, service: str, deployment: str | None = None) -> FixAction:
        return FixAction.model_validate(
            {"action": action, "service": service, "deployment_id": deployment}
        )

    key = "drill-3a7c"
    assert fix_is_correct(key, fix("rollback_deployment", "payments", "DEP-4417"))
    assert not fix_is_correct(key, fix("rollback_deployment", "payments", "DEP-4423"))
    assert not fix_is_correct(key, fix("rollback_deployment", "gateway", "DEP-4417"))
    assert not fix_is_correct(key, fix("restart_service", "payments"))


def test_restart_does_not_cure_a_memory_leak() -> None:
    assert not fix_is_correct("drill-91de", FixAction(action="restart_service", service="orders"))
