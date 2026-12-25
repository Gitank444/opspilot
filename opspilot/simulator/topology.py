"""Static description of the simulated e-commerce system."""

from typing import NamedTuple

from opspilot.simulator.models import MetricName, ServiceName


class ServiceInfo(NamedTuple):
    description: str
    depends_on: tuple[ServiceName, ...]
    external: tuple[str, ...]
    db_pool_size: int


TOPOLOGY: dict[ServiceName, ServiceInfo] = {
    "gateway": ServiceInfo("Public entry point and rate limiting", ("auth", "orders"), (), 0),
    "auth": ServiceInfo("Login and token signing", (), ("auth-db",), 30),
    "orders": ServiceInfo(
        "Cart, checkout and order history", ("payments", "inventory"), ("orders-db",), 50
    ),
    "payments": ServiceInfo(
        "Card authorisation and capture", (), ("payments-db", "acquirer-eu"), 40
    ),
    "inventory": ServiceInfo("Stock levels and reservations", (), ("inventory-db",), 40),
}

BASELINES: dict[ServiceName, dict[MetricName, float]] = {
    "gateway": {
        "latency_p95_ms": 210,
        "error_rate_pct": 0.4,
        "cpu_pct": 34,
        "memory_pct": 41,
        "db_connections": 0,
        "request_rate_rps": 420,
    },
    "auth": {
        "latency_p95_ms": 85,
        "error_rate_pct": 0.2,
        "cpu_pct": 28,
        "memory_pct": 38,
        "db_connections": 8,
        "request_rate_rps": 140,
    },
    "orders": {
        "latency_p95_ms": 160,
        "error_rate_pct": 0.3,
        "cpu_pct": 39,
        "memory_pct": 47,
        "db_connections": 17,
        "request_rate_rps": 230,
    },
    "payments": {
        "latency_p95_ms": 240,
        "error_rate_pct": 0.5,
        "cpu_pct": 26,
        "memory_pct": 43,
        "db_connections": 12,
        "request_rate_rps": 75,
    },
    "inventory": {
        "latency_p95_ms": 95,
        "error_rate_pct": 0.2,
        "cpu_pct": 31,
        "memory_pct": 40,
        "db_connections": 14,
        "request_rate_rps": 190,
    },
}

UNITS: dict[MetricName, str] = {
    "latency_p95_ms": "ms",
    "error_rate_pct": "%",
    "cpu_pct": "%",
    "memory_pct": "%",
    "db_connections": "connections",
    "request_rate_rps": "req/s",
}


def dependents_of(service: ServiceName) -> list[ServiceName]:
    return [name for name, info in TOPOLOGY.items() if service in info.depends_on]


def health_status(service: ServiceName, latency_ms: float, error_rate_pct: float) -> str:
    """Service-level objective check used for both the service map and fix verification."""
    baseline = BASELINES[service]["latency_p95_ms"]
    if error_rate_pct >= 5 or latency_ms >= baseline * 4:
        return "critical"
    if error_rate_pct >= 2 or latency_ms >= baseline * 2:
        return "degraded"
    return "healthy"
