"""Structured types the agent produces."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from opspilot.simulator.actions import FixAction
from opspilot.simulator.models import ServiceName

RootCauseCategory = Literal[
    "bad_deployment",
    "memory_leak",
    "db_connection_exhaustion",
    "slow_query",
    "expired_credential",
    "dependency_timeout",
    "bad_configuration",
    "traffic_surge",
]
HypothesisStatus = Literal["open", "supported", "rejected"]

CATEGORY_GUIDE = """\
Choose the most specific category that explains the failure mechanism:
- memory_leak: memory grows without bound, even if a deployment introduced it
- db_connection_exhaustion: the connection pool is used up, even if a deployment introduced it
- slow_query: a database query became slow, for example through a missing index
- expired_credential: an API key, certificate or token is no longer valid
- dependency_timeout: an external provider is slow or unavailable
- bad_configuration: a changed configuration value is wrong
- traffic_surge: more traffic than the service can handle
- bad_deployment: a code change has a logic bug and none of the categories above fits"""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceItem(_Strict):
    citation_id: str = Field(
        description="Exact ID copied from a tool result: LOG-..., MET-... or DEP-..."
    )
    claim: str = Field(min_length=3, max_length=400, description="What this item shows.")


class TimelineItem(_Strict):
    time: str = Field(max_length=40, description="Time of the event, HH:MM.")
    event: str = Field(min_length=3, max_length=300)


class RejectedHypothesis(_Strict):
    hypothesis: str = Field(
        min_length=1, max_length=300, description="The statement, or its ID such as H2."
    )
    reason: str = Field(min_length=3, max_length=400)


class ProposedFix(FixAction):
    rationale: str = Field(min_length=3, max_length=500, description="Why this fixes the cause.")


class IncidentReport(_Strict):
    """The final result of an investigation."""

    root_cause: str = Field(
        min_length=10, max_length=800, description="The cause, in 1-3 sentences."
    )
    category: RootCauseCategory = Field(description="Failure mechanism.")
    affected_service: ServiceName = Field(
        description="The service where the fault originates, not the services that only report it."
    )
    confidence: float = Field(ge=0, le=1, description="Between 0 and 1.")
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=10)
    timeline: list[TimelineItem] = Field(default_factory=list, max_length=12)
    rejected_hypotheses: list[RejectedHypothesis] = Field(default_factory=list, max_length=8)
    runbook_refs: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Runbook citations such as RB-001#diagnosis.",
    )
    proposed_fix: ProposedFix

    @field_validator("confidence", mode="before")
    @classmethod
    def _accept_percent(cls, value: object) -> object:
        """Small models often write 85 instead of 0.85."""
        if isinstance(value, int | float) and 10 < value <= 100:
            return value / 100
        return value


class HypothesisUpdate(_Strict):
    hypothesis_id: str = Field(pattern=r"^H\d{1,2}$", description="H1, H2, H3 ...")
    statement: str = Field(
        default="", max_length=300, description="Needed when the hypothesis is new."
    )
    status: HypothesisStatus
    reason: str = Field(default="", max_length=400, description="Evidence for this status.")


class CitationCheck(BaseModel):
    citation_id: str
    valid: bool
    reason: str
    excerpt: str = ""


class VerifiedReport(BaseModel):
    """A report together with the result of checking it in code."""

    report: IncidentReport
    citations: list[CitationCheck]
    runbooks: list[CitationCheck] = []
    fix_problem: str | None = None

    @property
    def valid_citations(self) -> int:
        return sum(c.valid for c in self.citations)

    @property
    def citation_validity(self) -> float:
        return self.valid_citations / len(self.citations) if self.citations else 0.0
