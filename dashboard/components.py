"""Building blocks shared by the pages.

Logs and model output are untrusted. Everything placed in HTML goes through `esc`. Functions
whose names end in `_html` return markup that is already escaped.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime
from html import escape
from typing import Any, Literal, NamedTuple

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

ColumnKind = Literal["text", "fixed", "mono", "number"]
_CLASSES: dict[ColumnKind, str] = {
    "text": "",
    "fixed": "fixed",
    "mono": "mono fixed",
    "number": "number",
}


class Column(NamedTuple):
    title: str
    kind: ColumnKind = "text"


class Html(str):
    """Markup that is safe to insert as is."""

    __slots__ = ()


def esc(value: object) -> str:
    return escape(str(value))


def dot_html(text: str, color: str) -> Html:
    return Html(
        f'<span class="status"><span class="dot-mark" style="background:{color}"></span>'
        f"{esc(text)}</span>"
    )


def mono_html(text: object) -> Html:
    return Html(f'<span class="mono">{esc(text)}</span>')


def section(title: str) -> None:
    st.html(f'<h2 class="section">{esc(title)}</h2>')


def panel(name: str, **options: Any) -> DeltaGenerator:
    """A bordered surface. `name` must be unique on the page."""
    return st.container(key=f"panel-{name}", **options)


def text(value: str, *, secondary: bool = False) -> None:
    st.html(f'<div class="{"secondary" if secondary else ""}">{esc(value)}</div>')


def notice_html(message: str, color: str) -> Html:
    """One line of status: a coloured dot and text."""
    return Html(
        f'<div><span class="dot-mark" style="background:{color}"></span>{esc(message)}</div>'
    )


def notice(message: str, color: str) -> None:
    st.html(notice_html(message, color))


def table(
    columns: Sequence[Column],
    rows: Iterable[Sequence[object]],
    *,
    tall_rows: bool = False,
) -> None:
    """A real HTML table. Cells are escaped unless they are `Html`."""

    def cell(column: Column, value: object) -> str:
        content = value if isinstance(value, Html) else esc(value)
        return f'<td class="{_CLASSES[column.kind]}">{content}</td>'

    head = "".join(
        f'<th scope="col" class="{"number" if c.kind == "number" else ""}">{esc(c.title)}</th>'
        for c in columns
    )
    body = "".join(
        f"<tr>{''.join(cell(c, v) for c, v in zip(columns, row, strict=True))}</tr>" for row in rows
    )
    st.html(
        f'<div class="table-wrap{" tall-rows" if tall_rows else ""}"><table>'
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def facts(items: Iterable[tuple[str, object]]) -> None:
    rows = "".join(
        f"<div><dt>{esc(k)}</dt><dd>{v if isinstance(v, Html) else esc(v)}</dd></div>"
        for k, v in items
    )
    st.html(f'<dl class="facts">{rows}</dl>')


def mode_label(is_live: bool, model: str) -> str:
    return f"Live model, {model}" if is_live else f"Replay, {model}. No model is running."


def clock(iso: str) -> str:
    return f"{datetime.fromisoformat(iso):%H:%M:%S}"
