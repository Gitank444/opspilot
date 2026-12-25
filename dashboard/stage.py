"""The dark stage at the top of every page: headline and animated service map.

The map is plain SVG. Its colours change through CSS transitions whose delay grows with the
distance from the bottom of the dependency graph, so failure and recovery both travel along the
real path. Markup that does not change does not animate.
"""

from collections.abc import Mapping
from typing import Any, NamedTuple

import streamlit as st

from dashboard import theme
from dashboard.components import Html, esc
from dashboard.motion import transition

Point = tuple[float, float]
_DOT_SPACING = 48  # map units
_CLIENTS = "clients"


class Layout(NamedTuple):
    name: str
    size: tuple[int, int]
    node: tuple[int, int]
    font: int
    vertical: bool
    entry: Point
    nodes: dict[str, Point]


WIDE = Layout(
    "wide", (1400, 390), (238, 104), 19, False, (0, 195),
    {
        "gateway": (240, 195), "auth": (570, 74), "orders": (570, 254),
        "payments": (900, 170), "inventory": (900, 330), "acquirer-eu": (1230, 170),
    },
)  # fmt: skip
COMPACT = Layout(
    "compact", (760, 360), (142, 84), 16, False, (0, 180),
    {
        "gateway": (111, 180), "auth": (300, 66), "orders": (300, 234),
        "payments": (489, 156), "inventory": (489, 306), "acquirer-eu": (678, 156),
    },
)  # fmt: skip
TALL = Layout(
    "tall", (360, 560), (164, 84), 16, True, (180, 0),
    {
        "gateway": (180, 88), "auth": (90, 228), "orders": (270, 228),
        "payments": (90, 368), "inventory": (270, 368), "acquirer-eu": (90, 508),
    },
)  # fmt: skip


def dependency_depth(topology: Mapping[str, Any], service: str) -> int:
    """0 for a service without internal dependencies, otherwise one more than the deepest one."""
    below = topology[service]["depends_on"]
    return 1 + max(dependency_depth(topology, s) for s in below) if below else 0


def travel_time(rate: float, length: float, failing: bool) -> float:
    """Seconds a dot needs for a connector. More traffic is faster, a failing path is slower."""
    speed = 24 + rate * 0.35  # map units per second
    if failing:
        speed *= 0.4
    return round(max(0.6, min(length / speed, 30.0)) * 4) / 4


def _connector(start: Point, end: Point, vertical: bool) -> tuple[str, float]:
    (x0, y0), (x1, y1) = start, end
    if vertical:
        middle = (y0 + y1) / 2
        path = f"M{x0:g} {y0:g}V{middle:g}H{x1:g}V{y1:g}"
    else:
        middle = (x0 + x1) / 2
        path = f"M{x0:g} {y0:g}H{middle:g}V{y1:g}H{x1:g}"
    return path, abs(x1 - x0) + abs(y1 - y0)


def _edge_svg(
    path: str, length: float, rate: float | None, failing: bool, delay: float, radius: float
) -> str:
    dots = ""
    if rate is not None:
        seconds = travel_time(rate, length, failing)
        count = max(2, round(length / _DOT_SPACING))
        # Close together means bunched up. The count stays, so the same dots change state.
        spacing = (0.4 if failing else 1) / count
        for index in range(count):
            share = index * spacing
            dots += (
                f'<circle class="dot" r="{radius:g}" style="offset-path:path(\'{path}\');'
                f"offset-distance:{share * 100:.0f}%;animation-duration:{seconds:g}s;"
                f'animation-delay:-{share * seconds:.2f}s;transition-delay:{delay:.2f}s"></circle>'
            )
    return (
        f'<g class="{"edge failing" if failing else "edge"}"><path class="line" d="{path}"></path>'
        f'<path class="failure" d="{path}" pathLength="1" '
        f'style="transition-delay:{delay:.2f}s"></path>{dots}</g>'
    )


def _latest(data: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    return {
        service: {metric: points[-1]["value"] for metric, points in series.items()}
        for service, series in data["series"].items()
    }


def _figures(values: Mapping[str, float]) -> tuple[str, str]:
    return f"{values['latency_p95_ms']:,.0f} ms", f"{values['error_rate_pct']:.1f}% errors"


def _map_svg(
    layout: Layout,
    topology: Mapping[str, Any],
    data: Mapping[str, Any],
    inspected: str | None,
    before: Mapping[str, Any] | None,
) -> str:
    health: Mapping[str, str] = data["health"]
    width, height = layout.node
    latest = _latest(data)
    earlier = _latest(before) if before else {}

    def port(name: str, leaving: bool, shift: float = 0) -> Point:
        x, y = layout.nodes[name]
        sign = 1 if leaving else -1
        if layout.vertical:
            return x + shift, y + sign * height / 2
        return x + sign * width / 2, y + shift

    def failing(name: str) -> bool:
        return health.get(name, "healthy") != "healthy"

    edges = [(_CLIENTS, "gateway")]
    edges += [(s, t) for s, info in topology.items() for t in info["depends_on"]]
    edges += [(s, t) for s, info in topology.items() for t in info["external"] if t in layout.nodes]
    parts = []
    for source, target in edges:
        # Connectors of one service leave apart, so a failing one never covers a healthy one.
        siblings = [t for s, t in edges if s == source]
        shift = (siblings.index(target) - (len(siblings) - 1) / 2) * layout.font * 2
        start = layout.entry if source == _CLIENTS else port(source, True, shift)
        path, length = _connector(start, port(target, False), layout.vertical)
        depth = dependency_depth(topology, target) if target in topology else 0
        broken = failing(target) and (source == _CLIENTS or failing(source))
        # The external service reports no metrics, so its connector shows no traffic.
        rate = latest[target]["request_rate_rps"] if target in latest else None
        parts.append(
            _edge_svg(path, length, rate, broken, (depth + 0.5) * theme.STEP_S, layout.font / 4.5)
        )
    for name, (x, y) in layout.nodes.items():
        state = health.get(name, "healthy")
        depth = dependency_depth(topology, name) if name in topology else 0
        delay = f'style="transition-delay:{depth * theme.STEP_S:.2f}s"'
        left, top, pad = x - width / 2, y - height / 2, layout.font * 0.85
        line = height / 3.6

        def figures(
            texts: tuple[str, str],
            css: str,
            x: float = left + pad,
            y: float = top + line * 2.1,
            step: float = line * 0.9,
            attributes: str = delay,
        ) -> str:
            return (
                f'<g class="{css}">'
                + "".join(
                    f'<text class="value" {attributes} x="{x:g}" y="{y + index * step:g}" '
                    f'font-size="{layout.font - 2}">{text}</text>'
                    for index, text in enumerate(texts)
                )
                + "</g>"
            )

        shown = _figures(latest[name]) if name in latest else ("external", "")
        numbers = figures(shown, "new" if name in latest else "")
        if name in earlier:
            numbers += figures(_figures(earlier[name]), "old")
        classes = f"node {state}{' inspected' if name == inspected else ''}"
        parts.append(
            f'<g class="{classes}"><rect class="box" {delay} x="{left:g}" y="{top:g}" '
            f'width="{width}" height="{height}" rx="2"></rect>'
            f'<text class="name" x="{left + pad:g}" y="{top + line * 1.1:g}" '
            f'font-size="{layout.font}">{esc(name)}</text>'
            f"{numbers}"
            f'<rect class="ring" x="{left - 6:g}" y="{top - 6:g}" width="{width + 12}" '
            f'height="{height + 12}" rx="4"></rect>'
            f'<text class="tag" x="{left:g}" y="{top - 13:g}" font-size="{layout.font - 3}">'
            "Inspecting</text></g>"
        )
    summary = ", ".join(f"{s} {state}" for s, state in health.items())
    return (
        f'<svg class="{layout.name}" viewBox="0 0 {layout.size[0]} {layout.size[1]}" role="img" '
        f'aria-label="Service map: {esc(summary)}">{"".join(parts)}</svg>'
    )


def service_map_html(
    topology: Mapping[str, Any],
    data: Mapping[str, Any],
    *,
    compact: bool = False,
    inspected: str | None = None,
    css: str = "",
    before: Mapping[str, Any] | None = None,
) -> Html:
    """`css` and `before` replace the numbers once the failure has spread (see `transition`)."""
    layouts = (COMPACT if compact else WIDE, TALL)
    drawings = "".join(_map_svg(layout, topology, data, inspected, before) for layout in layouts)
    return Html(f'<div class="map {css}">{drawings}</div>')


def draw(target: Any, markup: Html) -> None:
    """Insert SVG. `st.html` strips it, while markdown keeps it and only patches what changed."""
    target.markdown(markup, unsafe_allow_html=True)


def headline(slot: str, text: str, meta: str, deck: str = "", split: bool = False) -> None:
    """Page headline with the line above and below it.

    All three change together, after the failure has spread, and only if one of them changed.
    """
    css, previous = transition(slot, (text, meta, deck))

    def block(content: tuple[str, str, str], state: str, tag: str) -> str:
        title, above, below = content
        size = "headline split" if split else "headline"
        lower = f'<p class="deck">{esc(below)}</p>' if below else ""
        hidden = ' aria-hidden="true"' if state == "old" else ""
        return (
            f'<div class="{state}"{hidden}><div class="meta">{esc(above)}</div>'
            f'<{tag} class="{size}">{esc(title)}</{tag}>{lower}</div>'
        )

    old = block(previous, "old", "div") if css else ""
    st.html(f'<div class="swap {css}">{old}{block((text, meta, deck), "new", "h1")}</div>')
