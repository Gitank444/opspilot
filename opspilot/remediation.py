"""Simulated effect of a fix. The outcome is measured from metrics, not just asserted."""

from datetime import datetime
from typing import Literal

from opspilot.simulator.generator import RECOVERY_MINUTES, build_aftermath, build_incident
from opspilot.simulator.models import SERVICES, MetricName, MetricPoint, ServiceName
from opspilot.simulator.topology import health_status
from opspilot.vault.ground_truth import fix_is_correct

__all__ = ["RecoveryStatus", "fix_is_correct", "measured_health", "recovery_status", "timeline"]

RecoveryStatus = Literal["not_applied", "verifying", "recovered", "not_recovered"]
Series = dict[ServiceName, dict[MetricName, list[MetricPoint]]]


def revealed_minutes(applied_at: datetime | None, now: datetime, reveal_s: float) -> int:
    """How many of the 30 simulated minutes after the fix are visible at wall-clock `now`."""
    if applied_at is None:
        return 0
    if reveal_s <= 0:
        return RECOVERY_MINUTES
    elapsed = (now - applied_at).total_seconds()
    return max(0, min(RECOVERY_MINUTES, int(elapsed / reveal_s * RECOVERY_MINUTES)))


def timeline(key: str, fix_correct: bool | None, minutes: int) -> Series:
    """Metrics before the fix plus the visible part of the time after it."""
    before = build_incident(key).metrics
    after = build_aftermath(key, fix_correct) if fix_correct is not None and minutes else None
    return {
        service: {
            metric: [*points, *(after[service][metric][:minutes] if after else ())]
            for metric, points in by_metric.items()
        }
        for service, by_metric in before.items()
    }


def measured_health(series: Series) -> dict[ServiceName, str]:
    """Health from the average of the last five minutes."""

    def recent(service: ServiceName, metric: MetricName) -> float:
        values = [p.value for p in series[service][metric][-5:]]
        return sum(values) / len(values)

    return {
        s: health_status(s, recent(s, "latency_p95_ms"), recent(s, "error_rate_pct"))
        for s in SERVICES
    }


def recovery_status(series: Series, applied: bool, minutes: int) -> RecoveryStatus:
    if not applied:
        return "not_applied"
    if minutes < RECOVERY_MINUTES:
        return "verifying"
    healthy = all(state == "healthy" for state in measured_health(series).values())
    return "recovered" if healthy else "not_recovered"
