"""Oversized key figures of the gateway. The metric that moved most from normal leads."""

import math
from typing import Any, NamedTuple

from dashboard.components import Html, esc

_WIDTH, _HEIGHT = 400, 80


class _Metric(NamedTuple):
    key: str
    label: str
    note: str
    normal: float
    template: str


_METRICS = (
    _Metric("error_rate_pct", "Gateway error rate", "Objective: below 2%", 0.4, "{:.1f}%"),
    _Metric("latency_p95_ms", "Gateway latency p95", "Normal: 210 ms", 210, "{:,.0f} ms"),
    _Metric("request_rate_rps", "Gateway traffic", "Normal: 420 req/s", 420, "{:,.0f} req/s"),
)


def _values(data: dict[str, Any], key: str) -> list[float]:
    return [float(p["value"]) for p in data["series"]["gateway"][key]]


def order(data: dict[str, Any]) -> list[str]:
    """Metric keys, furthest from normal first. Stable while an incident recovers."""
    keys = [m.key for m in _METRICS]
    if data["alert_time"] is None:
        return keys

    def deviation(metric: _Metric) -> float:
        # The peak over the whole window, so the order does not change during recovery.
        return max(abs(math.log(max(v, 0.05) / metric.normal)) for v in _values(data, metric.key))

    return [m.key for m in sorted(_METRICS, key=deviation, reverse=True)]


def sparkline(values: list[float]) -> str:
    """SVG path of the real series, scaled from zero to its maximum."""
    top = max(values) or 1.0
    step = _WIDTH / max(1, len(values) - 1)
    points = (f"{i * step:.1f} {_HEIGHT - v / top * _HEIGHT:.1f}" for i, v in enumerate(values))
    return "M" + "L".join(points)


def _swap(css: str, new: str, old: str | None) -> str:
    leaving = f'<div class="value old" aria-hidden="true">{old}</div>' if old else ""
    return f'<div class="swap {css}">{leaving}<div class="value new">{new}</div></div>'


def _healthy(data: dict[str, Any]) -> str:
    states = data["health"].values()
    return f"{sum(state == 'healthy' for state in states)} of {len(states)}"


def kpis_html(data: dict[str, Any], css: str = "", before: dict[str, Any] | None = None) -> Html:
    metrics = {m.key: m for m in _METRICS}
    unhealthy = data["health"]["gateway"] != "healthy"
    cells = []
    for index, key in enumerate(order(data)):
        metric, values = metrics[key], _values(data, key)
        old = metric.template.format(_values(before, key)[-1]) if before else None
        lead = " lead" if index == 0 else ""
        bad = " bad" if index == 0 and unhealthy else ""
        cells.append(
            f'<div class="kpi{lead}{bad}"><div><div>{esc(metric.label)}</div>'
            f"{_swap(css, metric.template.format(values[-1]), old)}"
            f'<div class="small secondary">{esc(metric.note)}</div></div>'
            f'<svg viewBox="0 0 {_WIDTH} {_HEIGHT}" preserveAspectRatio="none" role="img" '
            f'aria-label="{esc(metric.label)} over the last {len(values)} minutes">'
            f'<path d="{sparkline(values)}"></path></svg></div>'
        )
    cells.append(
        '<div class="kpi"><div><div>Healthy services</div>'
        f"{_swap(css, _healthy(data), _healthy(before) if before else None)}"
        '<div class="small secondary">Average of the last 5 minutes</div></div></div>'
    )
    return Html(f'<div class="kpis">{"".join(cells)}</div>')
