"""The Streamlit config repeats some theme values, so both must agree."""

import re
import tomllib
from itertools import pairwise
from pathlib import Path

from dashboard import theme
from dashboard.charts import spread_labels
from opspilot.simulator.topology import TOPOLOGY

ROOT = Path(__file__).resolve().parent.parent


def test_config_matches_the_theme_module() -> None:
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    values = config["theme"]
    assert values["base"] == "dark"
    assert values["backgroundColor"] == theme.PAGE
    assert values["secondaryBackgroundColor"] == theme.PANEL
    assert values["textColor"] == theme.TEXT
    assert values["borderColor"] == theme.BORDER
    assert values["primaryColor"] == theme.PRIMARY
    assert values["linkColor"] == theme.ACCENT
    assert values["redColor"] == theme.CRITICAL
    assert values["greenColor"] == theme.HEALTHY
    assert values["yellowColor"] == theme.WARNING
    assert values["font"] == theme.SANS
    assert values["codeFont"] == theme.MONO
    assert values["baseRadius"] == f"{theme.RADIUS}px"


def test_fonts_are_bundled_with_their_licences() -> None:
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    for face in config["theme"]["fontFaces"]:
        assert (ROOT / "dashboard" / face["url"].removeprefix("app/")).is_file()
    folder = ROOT / "dashboard" / "static" / "fonts"
    assert len(list(folder.glob("OFL-*.txt"))) == 2
    used = {Path(face["url"]).name for face in config["theme"]["fontFaces"]}
    assert {p.name for p in folder.glob("*.woff2")} == used


def _contrast(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def test_text_contrast() -> None:
    texts = (theme.TEXT, theme.SECONDARY, theme.ACCENT, theme.CRITICAL, theme.WARNING)
    surfaces = (theme.PAGE, theme.PANEL, theme.RAISED)
    pairs = [(text, surface) for text in texts for surface in surfaces]
    pairs += [(theme.TEXT, theme.NODE_CRITICAL), (theme.CRITICAL, theme.NODE_CRITICAL)]
    pairs += [(theme.TEXT, theme.NODE_WARNING), (theme.WARNING, theme.NODE_WARNING)]
    pairs += [(theme.WHITE, theme.PRIMARY)]
    for text, background in pairs:
        assert _contrast(text, background) >= 4.5, (text, background)


def test_pages_do_not_define_their_own_colours() -> None:
    for path in (ROOT / "dashboard").rglob("*.py"):
        if path.name != "theme.py":
            assert not re.findall(r"#[0-9A-Fa-f]{6}\b", path.read_text(encoding="utf-8")), path


def test_every_service_has_a_readable_colour() -> None:
    assert set(theme.SERVICE_COLORS) == set(TOPOLOGY)
    assert not set(theme.SERVICE_COLORS.values()) & {theme.CRITICAL, theme.WARNING, theme.HEALTHY}
    for color in theme.SERVICE_COLORS.values():
        assert _contrast(color, theme.PANEL) >= 3  # lines, their labels use the text colour


def test_line_labels_do_not_overlap_or_leave_the_chart() -> None:
    placed = spread_labels({"a": 0.0, "b": 0.1, "c": 0.2, "d": 98.0, "e": 99.0}, 7, 100)
    ordered = sorted(placed.values())
    assert all(high - low >= 7 for low, high in pairwise(ordered))
    assert ordered[-1] <= 100
