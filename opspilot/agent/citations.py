"""Checks a report against the data. The model is never trusted to cite correctly."""

import re

from opspilot.agent.schemas import CitationCheck, IncidentReport, VerifiedReport
from opspilot.simulator.actions import DEPLOYMENT_ACTIONS
from opspilot.simulator.models import IncidentView

_FORMAT = re.compile(r"^(LOG-\d+|DEP-\d{4}|MET-[a-z]+-[a-z0-9_]+-\d{4})$")


def build_citation_index(view: IncidentView) -> dict[str, str]:
    """Map every citable ID to a short excerpt for the report page."""
    index = {
        log.id: f"{log.ts:%H:%M:%S} {log.service} {log.level} {log.message}" for log in view.logs
    }
    index |= {
        p.id: f"{p.ts:%H:%M} {p.service} {p.metric} = {p.value:g}"
        for by_metric in view.metrics.values()
        for points in by_metric.values()
        for p in points
    }
    index |= {
        d.id: f"{d.ts:%H:%M} {d.service} {d.kind} {d.version}: {d.title}" for d in view.deployments
    }
    return index


def check_citation(citation_id: str, index: dict[str, str], seen: set[str]) -> CitationCheck:
    """A citation is valid if it is well formed, exists, and was returned by a tool in this run."""
    if not _FORMAT.match(citation_id):
        reason = "Not a log, metric or deployment ID"
    elif citation_id not in index:
        reason = "ID does not exist in this incident"
    elif citation_id not in seen:
        reason = "ID exists but the agent never retrieved it"
    else:
        return CitationCheck(
            citation_id=citation_id, valid=True, reason="Verified", excerpt=index[citation_id]
        )
    return CitationCheck(citation_id=citation_id, valid=False, reason=reason)


def verify_report(
    report: IncidentReport, view: IncidentView, seen: set[str], seen_runbooks: set[str]
) -> VerifiedReport:
    index = build_citation_index(view)
    fix = report.proposed_fix
    fix_problem = None
    if fix.action in DEPLOYMENT_ACTIONS:
        deployment = next((d for d in view.deployments if d.id == fix.deployment_id), None)
        if deployment is None:
            fix_problem = f"Deployment {fix.deployment_id} does not exist."
        elif deployment.service != fix.service:
            fix_problem = f"{deployment.id} belongs to {deployment.service}, not {fix.service}."
    return VerifiedReport(
        report=report,
        citations=[check_citation(e.citation_id, index, seen) for e in report.evidence],
        runbooks=[
            CitationCheck(
                citation_id=ref,
                valid=ref in seen_runbooks,
                reason="Verified" if ref in seen_runbooks else "Not returned by search_runbooks",
            )
            for ref in report.runbook_refs
        ],
        fix_problem=fix_problem,
    )
