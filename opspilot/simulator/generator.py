"""Turns a scenario spec into deterministic logs, metrics and deployments."""

import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from opspilot.simulator.models import (
    METRICS,
    SERVICES,
    Alert,
    Deployment,
    IncidentView,
    LogEntry,
    LogLevel,
    MetricName,
    MetricPoint,
    ServiceName,
)
from opspilot.simulator.scenarios import SCENARIOS_BY_KEY, Effect, LogRule, ScenarioSpec
from opspilot.simulator.topology import BASELINES, TOPOLOGY

WINDOW_MINUTES = 120
RECOVERY_MINUTES = 30
_EPOCH = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
_PERCENT: frozenset[MetricName] = frozenset({"error_rate_pct", "cpu_pct", "memory_pct"})

_BACKGROUND: dict[ServiceName, tuple[str, ...]] = {
    "gateway": ("GET /products 200 {ms} ms client={ip}", "GET /health 200 trace={trace}"),
    "auth": ("login ok user={n}", "token refreshed user={n}"),
    "orders": ("order created order={order}", "cart updated cart={order}"),
    "payments": ("payment captured order={order}", "settlement batch {n} queued"),
    "inventory": ("reservation ok sku={n}", "stock level read sku={n} in {ms} ms"),
}

_HEALTHY = ScenarioSpec(
    key="healthy",
    seed=7,
    alert_title="No active alert",
    alert_service="gateway",
    alert_description="All services are within their objectives.",
    onset=0,
    effects=(),
    logs=(),
    deployments=(),
)


def _fill(template: str, rng: random.Random) -> str:
    return template.format(
        order=f"ord_{rng.randrange(16**6):06x}",
        trace=f"{rng.randrange(16**8):08x}",
        ip=f"203.0.113.{rng.randrange(1, 255)}",
        n=rng.randrange(1000, 9999),
        ms=rng.randrange(2400, 7200)
        if any(word in template for word in ("slow", "held", "statement"))
        else rng.randrange(180, 1900),
        pct=rng.randrange(88, 98),
    )


def _clamp(metric: MetricName, service: ServiceName, value: float) -> float:
    value = max(0.0, value)
    if metric in _PERCENT:
        value = min(100.0, value)
    if metric == "db_connections":
        return float(round(min(value, TOPOLOGY[service].db_pool_size)))
    return round(value, 2)


def _noisy(base: float, rng: random.Random, spread: float = 0.05) -> float:
    return base * (1 + rng.gauss(0, spread))


def _value_at(base: float, effect: Effect | None, onset: int, minutes_ago: int) -> float:
    """Expected metric value; steps settle within two minutes, ramps climb until "now"."""
    if effect is None or minutes_ago > onset:
        return base
    elapsed = onset - minutes_ago
    progress = min(1.0, (elapsed + 1) / 3) if effect.shape == "step" else elapsed / max(onset, 1)
    return base + (effect.peak - base) * progress


def _metric_id(service: ServiceName, metric: MetricName, ts: datetime) -> str:
    return f"MET-{service}-{metric}-{ts:%H%M}"


def _metrics(
    spec: ScenarioSpec, now: datetime
) -> dict[ServiceName, dict[MetricName, tuple[MetricPoint, ...]]]:
    effects = {(e.service, e.metric): e for e in spec.effects}
    result: dict[ServiceName, dict[MetricName, tuple[MetricPoint, ...]]] = {}
    for service in SERVICES:
        result[service] = {}
        for metric in METRICS:
            rng = random.Random(f"{spec.seed}:{service}:{metric}")
            points = []
            for ago in range(WINDOW_MINUTES, -1, -1):
                ts = now - timedelta(minutes=ago)
                expected = _value_at(
                    BASELINES[service][metric], effects.get((service, metric)), spec.onset, ago
                )
                points.append(
                    MetricPoint(
                        id=_metric_id(service, metric, ts),
                        ts=ts,
                        service=service,
                        metric=metric,
                        value=_clamp(metric, service, _noisy(expected, rng)),
                    )
                )
            result[service][metric] = tuple(points)
    return result


def _log_rows(
    spec: ScenarioSpec, now: datetime
) -> Iterator[tuple[datetime, ServiceName, LogLevel, str]]:
    rules = list(spec.logs)
    for service, templates in _BACKGROUND.items():
        rules += [LogRule(service, "INFO", t, 0.8, WINDOW_MINUTES) for t in templates]
    for index, rule in enumerate(rules):
        rng = random.Random(f"{spec.seed}:log:{index}")
        span = (rule.start - rule.end) * 60
        for _ in range(max(2, round(rule.per_minute * (rule.start - rule.end)))):
            ts = now - timedelta(seconds=rule.end * 60 + rng.uniform(0, span))
            yield ts.replace(microsecond=0), rule.service, rule.level, _fill(rule.message, rng)


def _build(spec: ScenarioSpec) -> IncidentView:
    rng = random.Random(f"{spec.seed}:layout")
    now = _EPOCH + timedelta(days=rng.randrange(60), minutes=rng.randrange(8 * 60))
    first_id = rng.randrange(10_000, 80_000)
    rows = sorted(_log_rows(spec, now))
    return IncidentView(
        alert=Alert(
            title=spec.alert_title,
            service=spec.alert_service,
            description=spec.alert_description,
            fired_at=now - timedelta(minutes=max(spec.onset // 3, 0)),
        ),
        window_start=now - timedelta(minutes=WINDOW_MINUTES),
        now=now,
        logs=tuple(
            LogEntry(id=f"LOG-{first_id + i}", ts=ts, service=service, level=level, message=msg)
            for i, (ts, service, level, msg) in enumerate(rows)
        ),
        metrics=_metrics(spec, now),
        deployments=tuple(
            Deployment(
                id=d.id,
                ts=now - timedelta(minutes=d.minutes_ago),
                service=d.service,
                kind=d.kind,
                title=d.title,
                author=d.author,
                version=d.version,
                diff=d.diff,
            )
            for d in sorted(spec.deployments, key=lambda d: d.minutes_ago)
        ),
    )


@lru_cache(maxsize=32)
def build_incident(key: str) -> IncidentView:
    """Build the observable data for a scenario. Same key, same bytes, every time."""
    return _build(SCENARIOS_BY_KEY[key])


@lru_cache(maxsize=1)
def build_healthy() -> IncidentView:
    return _build(_HEALTHY)


def build_aftermath(
    key: str, fixed: bool
) -> dict[ServiceName, dict[MetricName, tuple[MetricPoint, ...]]]:
    """Metrics for the 30 minutes after a fix: decaying to baseline, or still broken."""
    spec = SCENARIOS_BY_KEY[key]
    view = build_incident(key)
    effects = {(e.service, e.metric): e for e in spec.effects}
    result: dict[ServiceName, dict[MetricName, tuple[MetricPoint, ...]]] = {}
    for service in SERVICES:
        result[service] = {}
        for metric in METRICS:
            rng = random.Random(f"{spec.seed}:after:{fixed}:{service}:{metric}")
            base = BASELINES[service][metric]
            effect = effects.get((service, metric))
            peak = effect.peak if effect else base
            points = []
            for minute in range(1, RECOVERY_MINUTES + 1):
                ts = view.now + timedelta(minutes=minute)
                expected = base + (peak - base) * 0.62**minute if fixed else peak
                points.append(
                    MetricPoint(
                        id=_metric_id(service, metric, ts),
                        ts=ts,
                        service=service,
                        metric=metric,
                        value=_clamp(metric, service, _noisy(expected, rng)),
                    )
                )
            result[service][metric] = tuple(points)
    return result
