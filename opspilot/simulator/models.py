"""Public data types produced by the simulator.

Nothing in this module may describe the injected fault. `IncidentView` is the only object
handed to the agent, so everything reachable from it must be safe for the agent to see.
"""

from datetime import datetime
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

ServiceName = Literal["gateway", "auth", "orders", "payments", "inventory"]
MetricName = Literal[
    "latency_p95_ms",
    "error_rate_pct",
    "cpu_pct",
    "memory_pct",
    "db_connections",
    "request_rate_rps",
]
LogLevel = Literal["INFO", "WARN", "ERROR"]
DeploymentKind = Literal["code", "config", "migration"]

SERVICES: tuple[ServiceName, ...] = get_args(ServiceName)
METRICS: tuple[MetricName, ...] = get_args(MetricName)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class LogEntry(_Frozen):
    id: str
    ts: datetime
    service: ServiceName
    level: LogLevel
    message: str


class MetricPoint(_Frozen):
    id: str
    ts: datetime
    service: ServiceName
    metric: MetricName
    value: float


class Deployment(_Frozen):
    id: str
    ts: datetime
    service: ServiceName
    kind: DeploymentKind
    title: str
    author: str
    version: str
    diff: str


class Alert(_Frozen):
    title: str
    service: ServiceName
    description: str
    fired_at: datetime


class IncidentView(_Frozen):
    """Everything an on-call engineer could observe, and nothing else."""

    alert: Alert
    window_start: datetime
    now: datetime
    logs: tuple[LogEntry, ...]
    metrics: dict[ServiceName, dict[MetricName, tuple[MetricPoint, ...]]]
    deployments: tuple[Deployment, ...]
