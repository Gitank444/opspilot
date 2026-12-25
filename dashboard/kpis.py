"""Key figures: four equal cards. A bad value is red, never larger."""

from typing import Any, NamedTuple

from dashboard.components import Html, esc

_WIDTH, _HEIGHT = 240, 32


class _Metric(NamedTuple):
    key: str
    label: str
    note: str
    limit: float  # the value is bad from here on
    template: str


_METRICS = (
    _Metric("error_rate_pct", "Gateway error rate", "Objective: below 2%", 2, "{:.1f}%"),
    _Metric("latency_p95_ms", "Gateway latency p95", "Normal: 210 ms", 420, "{:,.0f} ms"),
    _Metric(
        "request_rate_rps", "Gateway traffic", "Normal: 420 req/s", float("inf"), "{:,.0f} req/s"
    ),
)


def _values(data: dict[str, Any], key: str) -> list[float]:
    return [float(p["value"]) for p in data["series"]["gateway"][key]]


def sparkline(values: list[float]) -> str:
    """SVG path of the real series, scaled from zero to its maximum."""
    top = max(values) or 1.0
    step = _WIDTH / max(1, len(values) - 1)
    points = (f"{i * step:.1f} {_HEIGHT - v / top * _HEIGHT:.1f}" for i, v in enumerate(values))
    return "M" + "L".join(points)


def _healthy(data: dict[str, Any]) -> str:
    states = data["health"].values()
    return f"{sum(state == 'healthy' for state in states)} of {len(states)}"


def _card(label: str, new: str, old: str | None, note: str, bad: bool, css: str, foot: str) -> str:
    leaving = f'<div class="value old" aria-hidden="true">{old}</div>' if old else ""
    return (
        f'<div class="kpi{" bad" if bad else ""}"><div class="label">{esc(label)}</div>'
        f'<div class="swap {css}">{leaving}<div class="value new">{new}</div></div>'
        f'<div class="small secondary">{esc(note)}</div>{foot}</div>'
    )


def kpis_html(data: dict[str, Any], css: str = "", before: dict[str, Any] | None = None) -> Html:
    cards = []
    for metric in _METRICS:
        values = _values(data, metric.key)
        old = metric.template.format(_values(before, metric.key)[-1]) if before else None
        chart = (
            f'<svg viewBox="0 0 {_WIDTH} {_HEIGHT}" preserveAspectRatio="none" role="img" '
            f'aria-label="{esc(metric.label)} over the last {len(values)} minutes">'
            f'<path d="{sparkline(values)}"></path></svg>'
        )
        new, bad = metric.template.format(values[-1]), values[-1] >= metric.limit
        cards.append(_card(metric.label, new, old, metric.note, bad, css, chart))
    states = data["health"]
    marks = "".join(f'<i class="{state}" title="{esc(s)}"></i>' for s, state in states.items())
    cards.append(
        _card(
            "Healthy services",
            _healthy(data),
            _healthy(before) if before else None,
            "5-minute average",
            any(state != "healthy" for state in states.values()),
            css,
            f'<div class="services">{marks}</div>',
        )
    )
    return Html(f'<div class="kpis">{"".join(cards)}</div>')
