"""Scripted investigations for replay mode.

These are hand-written and know the answer, so they are NOT evidence of model quality. They are
only loaded when replay is selected, are labelled in the UI and are refused by the evaluator.
Tools still run for real, and every citation is resolved from a real tool result.
"""

from typing import NamedTuple

from opspilot.agent.schemas import RootCauseCategory
from opspilot.simulator.actions import ActionType
from opspilot.simulator.models import MetricName, ServiceName


class ReplayScript(NamedTuple):
    service: ServiceName
    category: RootCauseCategory
    metric: MetricName
    log_text: str  # finds the decisive log group
    log_claim: str
    metric_claim: str
    root_cause: str
    wrong_hypothesis: str
    wrong_reason: str
    decoy: str  # harmless deployment that is inspected and ruled out
    decoy_service: ServiceName
    decoy_reason: str
    runbook_query: str
    fix: ActionType
    rationale: str
    culprit: str | None = None
    culprit_claim: str = ""


SCRIPTS: dict[str, ReplayScript] = {
    "drill-3a7c": ReplayScript(
        "payments",
        "bad_deployment",
        "error_rate_pct",
        "TypeError",
        "capture_payment raises a TypeError for every order.",
        "payments errors jump right after the release.",
        "Release DEP-4417 changed how payments reads the order amount. The amount is a string, so "
        "the new ['value'] lookup raises a TypeError and every capture fails.",
        "The gateway itself is failing.",
        "gateway only logs 502 responses that come from orders and payments.",
        "DEP-4423",
        "gateway",
        "It only changes the cache lifetime of static files.",
        "new exception after code release",
        "rollback_deployment",
        "Rolling back restores the previous amount parsing.",
        "DEP-4417",
        "The diff changes the exact line that raises.",
    ),
    "drill-91de": ReplayScript(
        "orders",
        "memory_leak",
        "memory_pct",
        "OOMKilled",
        "orders workers are killed for using too much memory.",
        "orders memory climbs steadily and never falls back.",
        "Release DEP-5120 added an in-process cache keyed by trace ID with no eviction. Every "
        "request adds an entry, so orders memory grows until workers are killed.",
        "More traffic is slowing down checkout.",
        "The request rate of orders and gateway is normal.",
        "DEP-5133",
        "payments",
        "It only changes the log format of payments.",
        "memory climbs OOMKilled garbage collection",
        "rollback_deployment",
        "Removing the unbounded cache stops the growth. A restart would only buy time.",
        "DEP-5120",
        "The diff adds a dictionary that is never cleared.",
    ),
    "drill-c05b": ReplayScript(
        "inventory",
        "db_connection_exhaustion",
        "db_connections",
        "QueuePool",
        "inventory cannot get a database connection.",
        "Connections climb to the pool limit of 40.",
        "Release DEP-6204 added a bulk reservation endpoint that returns early without releasing "
        "its connection. The inventory pool drains until requests time out.",
        "The HTTP client upgrade in orders broke cart updates.",
        "orders only reports HTTP 503 responses sent by inventory.",
        "DEP-6211",
        "orders",
        "It is a minor client version bump and does not touch inventory.",
        "connection pool limit reached",
        "rollback_deployment",
        "Rolling back removes the leaking endpoint. A larger pool would only delay the failure.",
        "DEP-6204",
        "The early return skips pool.release.",
    ),
    "drill-7f18": ReplayScript(
        "orders",
        "slow_query",
        "latency_p95_ms",
        "Seq Scan",
        "The order history query scans 8.4 million rows.",
        "orders latency jumps to more than 20 times its normal value.",
        "Migration DEP-7302 dropped the index on customer_id and created_at. The order history "
        "query in orders now needs a full table scan.",
        "The CSV export release slowed orders down.",
        "The slow query is the order history lookup, and it began before that release.",
        "DEP-7309",
        "orders",
        "It only adds a column name to an export.",
        "slow query sequential scan missing index",
        "add_index",
        "Recreating the index restores the fast lookup.",
        "DEP-7302",
        "The migration drops idx_orders_customer_id_created_at.",
    ),
    "drill-e2b9": ReplayScript(
        "payments",
        "expired_credential",
        "error_rate_pct",
        "api_key_expired",
        "The card processor rejects the API key as expired.",
        "Most payments fail from one minute to the next.",
        "The card processor API key used by payments expired. The processor now answers every "
        "request with HTTP 401.",
        "The receipt release broke payments.",
        "The errors are 401 responses from the processor, not exceptions in receipt code.",
        "DEP-8016",
        "payments",
        "It only adds the currency to the receipt text.",
        "401 api key expired",
        "rotate_credential",
        "A new key lets payments authenticate again.",
    ),
    "drill-46f0": ReplayScript(
        "payments",
        "dependency_timeout",
        "latency_p95_ms",
        "read timeout",
        "Calls to acquirer-eu time out after 10 seconds.",
        "payments latency sits at the timeout value.",
        "The external provider acquirer-eu stopped answering in time. payments waits for the full "
        "10 second timeout and checkout inherits the delay.",
        "payments is overloaded.",
        "payments CPU is below normal, so it is waiting and not working.",
        "DEP-8851",
        "orders",
        "It only translates a button label.",
        "external provider timeout low cpu",
        "enable_circuit_breaker",
        "Failing fast and using the fallback stops requests from piling up.",
    ),
    "drill-b83d": ReplayScript(
        "gateway",
        "bad_configuration",
        "error_rate_pct",
        "global_limit",
        "gateway rejects requests with a global limit of 50 rps.",
        "Most edge responses are errors.",
        "Configuration change DEP-9107 lowered the global gateway rate limit from 5000 to 50 "
        "requests per second, so normal traffic is refused with 429.",
        "A traffic surge triggers the rate limit.",
        "The gateway request rate is normal.",
        "DEP-9102",
        "auth",
        "It only changes a docstring.",
        "429 rate limit normal traffic",
        "revert_config",
        "Reverting restores the limit of 5000 requests per second.",
        "DEP-9107",
        "The diff changes requests_per_second from 5000 to 50.",
    ),
    "drill-58aa": ReplayScript(
        "auth",
        "traffic_surge",
        "request_rate_rps",
        "worker queue full",
        "auth rejects logins because its queue is full.",
        "auth receives more than six times its normal traffic.",
        "A newsletter campaign multiplied login traffic. auth runs at full CPU, its queue is full "
        "and logins are rejected.",
        "The passkey release slowed auth down.",
        "Latency rises together with request rate, long after that release.",
        "DEP-9533",
        "auth",
        "It only adds one counter.",
        "traffic surge cpu queue full",
        "scale_service",
        "More capacity lets auth work through the extra logins.",
    ),
    "drill-0d64": ReplayScript(
        "auth",
        "expired_credential",
        "error_rate_pct",
        "past notAfter",
        "auth refuses to sign tokens because its certificate is out of date.",
        "Almost every auth request fails.",
        "The certificate that auth uses to sign tokens passed its notAfter date, so no login can "
        "be completed.",
        "auth is overloaded.",
        "auth latency is lower than normal, so requests fail fast.",
        "DEP-9718",
        "auth",
        "It only shortens a log message.",
        "certificate expired token signing",
        "rotate_credential",
        "A new signing certificate lets auth issue tokens again.",
    ),
    "drill-a971": ReplayScript(
        "inventory",
        "slow_query",
        "latency_p95_ms",
        "Seq Scan",
        "The stock query scans 21.9 million rows.",
        "inventory latency climbs steadily.",
        "The stock_movements table grew to 21.9 million rows and the pending-stock query of "
        "inventory has no suitable index, so it scans the whole table.",
        "The email release slowed inventory down.",
        "The slow statement is a stock query, and latency rises with table growth.",
        "DEP-9902",
        "inventory",
        "It only renames an email subject.",
        "slow query table growth no migration",
        "add_index",
        "An index on warehouse_id and status avoids the full scan.",
    ),
    "drill-d23e": ReplayScript(
        "orders",
        "bad_configuration",
        "error_rate_pct",
        "could not resolve host",
        "orders tries to reach a staging host.",
        "More than half of the orders requests fail.",
        "Configuration change DEP-2290 pointed INVENTORY_URL of orders at the staging host, which "
        "does not resolve in production.",
        "inventory is down.",
        "inventory is healthy and simply receives no traffic.",
        "DEP-2284",
        "inventory",
        "It only removes an unused import.",
        "wrong hostname after configuration change",
        "revert_config",
        "Reverting restores the production URL.",
        "DEP-2290",
        "The diff replaces the production host with a staging host.",
    ),
    "drill-1b95": ReplayScript(
        "inventory",
        "bad_deployment",
        "error_rate_pct",
        "InsufficientStockError",
        "inventory refuses one item although 240 are available.",
        "Half of the inventory requests fail.",
        "Release DEP-3371 inverted the stock comparison in inventory, so reservations are refused "
        "exactly when enough stock is available.",
        "The session cookie change in auth stops customers from ordering.",
        "auth metrics are normal, and customers reach the reservation step.",
        "DEP-3378",
        "auth",
        "It only extends the cookie lifetime.",
        "new exception after code release",
        "rollback_deployment",
        "Rolling back restores the correct comparison.",
        "DEP-3371",
        "The diff flips the comparison from < to >.",
    ),
}
