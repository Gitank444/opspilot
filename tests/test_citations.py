import pytest

from opspilot.agent.citations import build_citation_index, check_citation, verify_report
from opspilot.agent.schemas import IncidentReport
from opspilot.simulator.generator import build_incident
from tests.conftest import RELEASE_BUG, make_report

VIEW = build_incident(RELEASE_BUG)
INDEX = build_citation_index(VIEW)
LOG = VIEW.logs[0].id
METRIC = VIEW.metrics["orders"]["cpu_pct"][0].id


def test_logs_metrics_and_deployments_are_citable() -> None:
    for citation in (LOG, METRIC, "DEP-4417"):
        check = check_citation(citation, INDEX, {citation})
        assert check.valid
        assert check.excerpt


@pytest.mark.parametrize(
    ("citation", "reason"),
    [
        ("LOG-1", "does not exist"),
        ("DEP-0001", "does not exist"),
        ("MET-orders-cpu_pct-0000", "does not exist"),
        ("the logs", "Not a log"),
        ("RB-001#diagnosis", "Not a log"),
        (f"{LOG} ", "Not a log"),
        (LOG, "never retrieved"),
    ],
)
def test_invalid_citations_are_explained(citation: str, reason: str) -> None:
    check = check_citation(citation, INDEX, set())
    assert not check.valid
    assert reason in check.reason


def test_fix_must_target_a_real_deployment_of_that_service() -> None:
    fix = make_report()["proposed_fix"]
    good = verify_report(
        IncidentReport.model_validate(make_report()), VIEW, {"DEP-4417", "DEP-4423"}, set()
    )
    assert good.fix_problem is None
    for change in ({"deployment_id": "DEP-1111"}, {"service": "auth"}):
        report = IncidentReport.model_validate(make_report(proposed_fix=fix | change))
        assert verify_report(report, VIEW, set(), set()).fix_problem


def test_confidence_in_percent_is_understood() -> None:
    assert IncidentReport.model_validate(make_report(confidence=85)).confidence == 0.85


def test_runbook_references_are_checked() -> None:
    refs = ["RB-001#diagnosis", "RB-099#magic"]
    report = IncidentReport.model_validate(make_report(runbook_refs=refs))
    verified = verify_report(report, VIEW, set(), {"RB-001#diagnosis"})
    assert [r.valid for r in verified.runbooks] == [True, False]
