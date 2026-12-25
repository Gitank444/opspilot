"""Plotly figures: metric chart and evaluation comparison."""

from datetime import datetime
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import theme

METRIC_LABELS = {
    "error_rate_pct": "Error rate",
    "latency_p95_ms": "Latency p95",
    "request_rate_rps": "Traffic",
    "cpu_pct": "CPU",
    "memory_pct": "Memory",
    "db_connections": "DB connections",
}
_SUFFIX = {
    "error_rate_pct": "%",
    "latency_p95_ms": " ms",
    "request_rate_rps": " req/s",
    "cpu_pct": "%",
    "memory_pct": "%",
    "db_connections": "",
}
_LABEL_HEIGHT_PX = 17
_MARGIN = {"l": 8, "r": 92, "t": 24, "b": 8}


def _style(figure: go.Figure, height: int) -> None:
    figure.update_layout(
        height=height,
        margin=_MARGIN,
        paper_bgcolor=theme.PAGE,
        plot_bgcolor=theme.PAGE,
        font={"family": theme.SANS, "color": theme.SECONDARY, "size": 13},
        hoverlabel={
            "bgcolor": theme.SURFACE,
            "bordercolor": theme.BORDER,
            "font": {"family": theme.SANS, "color": theme.INK},
        },
    )


def spread_labels(values: dict[str, float], gap: float, top: float) -> dict[str, float]:
    """Move line-end labels apart so they never overlap, keeping their order."""
    names = sorted(values, key=lambda n: values[n])
    placed: list[float] = []
    for name in names:
        placed.append(max(values[name], placed[-1] + gap) if placed else values[name])
    ceiling = top
    for index in reversed(range(len(placed))):
        placed[index] = min(placed[index], ceiling)
        ceiling = placed[index] - gap
    return dict(zip(names, placed, strict=True))


def metric_chart(data: dict[str, Any], metric: str, height: int = 320) -> None:
    """One metric, one line per service. Unhealthy services stand out, the rest is muted."""
    unhealthy = {s for s, state in data["health"].items() if state != "healthy"}
    figure = go.Figure()
    last_values: dict[str, float] = {}
    highest = 0.0
    last = datetime.min
    # Unhealthy services are drawn last so they lie on top.
    for service in sorted(theme.SERVICE_COLORS, key=lambda s: s in unhealthy):
        points = data["series"][service][metric]
        times = [datetime.fromisoformat(p["ts"]) for p in points]
        values = [p["value"] for p in points]
        last, last_values[service] = times[-1], values[-1]
        highest = max(highest, *values)
        muted = bool(unhealthy) and service not in unhealthy
        figure.add_scatter(
            x=times,
            y=values,
            name=service,
            mode="lines",
            line={
                "color": theme.SERVICE_COLORS[service],
                "width": 3.5 if service in unhealthy else 1.5,
            },
            opacity=0.45 if muted else 1,
            hovertemplate=f"%{{y:,.1f}}{_SUFFIX[metric]}",
        )
    top = highest * 1.06 or 1.0
    plot_height = height - _MARGIN["t"] - _MARGIN["b"] - 36
    labels = spread_labels(last_values, top * _LABEL_HEIGHT_PX / plot_height, top)
    for service, y in labels.items():
        figure.add_annotation(
            x=1, xref="paper", xanchor="left", xshift=6, y=y, showarrow=False,
            text=f"<span style='color:{theme.SERVICE_COLORS[service]}'>■</span> {service}",
            font={"color": theme.INK, "size": 13},
        )  # fmt: skip
    markers = []
    if data["alert_time"]:
        markers.append((datetime.fromisoformat(data["alert_time"]), "Alert", "right"))
    fix_time = datetime.fromisoformat(data["fix_time"])
    if last.replace(tzinfo=fix_time.tzinfo) > fix_time:
        markers.append((fix_time, "Fix applied", "left"))
    for moment, label, anchor in markers:
        figure.add_shape(
            type="line", x0=moment, x1=moment, y0=0, y1=1, yref="paper",
            line={"color": theme.SECONDARY, "width": 1, "dash": "dot"},
        )  # fmt: skip
        figure.add_annotation(
            x=moment, y=1, yref="paper", yanchor="bottom", xanchor=anchor, text=label,
            showarrow=False, font={"color": theme.INK, "size": 13},
        )  # fmt: skip
    _style(figure, height)
    figure.update_layout(hovermode="x unified", showlegend=False)
    figure.update_xaxes(showgrid=False, linecolor=theme.BORDER, tickformat="%H:%M")
    figure.update_yaxes(
        gridcolor=theme.BORDER, zeroline=False, range=[0, top], ticksuffix=_SUFFIX[metric],
        nticks=6,
    )  # fmt: skip
    st.plotly_chart(figure, key=f"chart-{metric}", config={"displayModeBar": False})


def metric_table(data: dict[str, Any], metric: str) -> pd.DataFrame:
    """The values behind a chart, every five minutes and newest first."""
    columns = {}
    for service in theme.SERVICE_COLORS:
        points = data["series"][service][metric]
        times = [f"{datetime.fromisoformat(p['ts']):%H:%M}" for p in points]
        columns[service] = pd.Series([p["value"] for p in points], index=pd.Index(times))
    return pd.DataFrame(columns).iloc[::-5]


def rate_comparison(labels: list[str], systems: dict[str, list[float | None]]) -> None:
    """Horizontal bars, one group per metric."""
    colors = {"agent": theme.ACCENT, "baseline": theme.MUTED}
    figure = go.Figure()
    for name in systems:
        values = [None if v is None else v * 100 for v in systems[name]]
        figure.add_bar(
            y=labels,
            x=values,
            orientation="h",
            name=name.capitalize(),
            marker={"color": colors[name]},
            text=["n/a" if v is None else f"{v:.0f}%" for v in values],
            textposition="outside",
            textfont={"color": theme.INK},
            hovertemplate="%{x:.0f}%",
        )
    _style(figure, 470)
    figure.update_layout(
        barmode="group",
        bargap=0.35,
        margin={"l": 8, "r": 16, "t": 32, "b": 8},
        legend={
            "orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0,
        },
    )  # fmt: skip
    figure.update_xaxes(range=[0, 125], showgrid=False, showticklabels=False, zeroline=False)
    figure.update_yaxes(autorange="reversed", tickfont={"color": theme.INK, "size": 13})
    st.plotly_chart(figure, key="evaluation-rates", config={"displayModeBar": False})
