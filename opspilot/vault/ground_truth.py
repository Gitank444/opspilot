"""Labelled answers. Imported ONLY by the evaluator and the remediation engine.

`tests/test_isolation.py` walks the import graph to prove no agent, tool, provider or
retrieval module can reach this file.
"""

from typing import NamedTuple

from opspilot.agent.schemas import RootCauseCategory
from opspilot.simulator.actions import DEPLOYMENT_ACTIONS, ActionType, FixAction
from opspilot.simulator.models import ServiceName


class Truth(NamedTuple):
    category: RootCauseCategory
    service: ServiceName
    summary: str
    fixes: tuple[ActionType, ...]
    deployment_id: str | None = None


_UNDO: tuple[ActionType, ...] = ("rollback_deployment", "revert_config")

GROUND_TRUTH: dict[str, Truth] = {
    "drill-3a7c": Truth(
        "bad_deployment",
        "payments",
        "DEP-4417 reads order['amount']['value'], but amount is a string, so every capture raises.",
        _UNDO,
        "DEP-4417",
    ),
    "drill-91de": Truth(
        "memory_leak",
        "orders",
        "DEP-5120 added an unbounded in-process cache keyed by trace ID.",
        _UNDO,
        "DEP-5120",
    ),
    "drill-c05b": Truth(
        "db_connection_exhaustion",
        "inventory",
        "DEP-6204 returns early without releasing its pooled database connection.",
        _UNDO,
        "DEP-6204",
    ),
    "drill-7f18": Truth(
        "slow_query",
        "orders",
        "Migration DEP-7302 dropped the index that order history relies on.",
        (*_UNDO, "add_index"),
        "DEP-7302",
    ),
    "drill-e2b9": Truth(
        "expired_credential",
        "payments",
        "The card processor API key expired.",
        ("rotate_credential",),
    ),
    "drill-46f0": Truth(
        "dependency_timeout",
        "payments",
        "The external acquirer-eu service stopped answering in time.",
        ("enable_circuit_breaker",),
    ),
    "drill-b83d": Truth(
        "bad_configuration",
        "gateway",
        "DEP-9107 cut the global rate limit from 5000 to 50 requests per second.",
        _UNDO,
        "DEP-9107",
    ),
    "drill-58aa": Truth(
        "traffic_surge",
        "auth",
        "A newsletter campaign drove about six times the normal login traffic.",
        ("scale_service",),
    ),
    "drill-0d64": Truth(
        "expired_credential",
        "auth",
        "The token signing certificate expired.",
        ("rotate_credential",),
    ),
    "drill-a971": Truth(
        "slow_query",
        "inventory",
        "stock_movements grew to 21.9M rows and is queried without a suitable index.",
        ("add_index",),
    ),
    "drill-d23e": Truth(
        "bad_configuration",
        "orders",
        "DEP-2290 pointed INVENTORY_URL at the staging host.",
        _UNDO,
        "DEP-2290",
    ),
    "drill-1b95": Truth(
        "bad_deployment",
        "inventory",
        "DEP-3371 inverted the stock check, so in-stock items are refused.",
        _UNDO,
        "DEP-3371",
    ),
}


def fix_is_correct(key: str, fix: FixAction) -> bool:
    truth = GROUND_TRUTH[key]
    if fix.action not in truth.fixes or fix.service != truth.service:
        return False
    return fix.action not in DEPLOYMENT_ACTIONS or fix.deployment_id == truth.deployment_id
