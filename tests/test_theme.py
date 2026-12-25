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
    assert values["base"] == "light"
    assert values["backgroundColor"] == theme.PAGE
    assert values["secondaryBackgroundColor"] == theme.SURFACE
    assert values["textColor"] == theme.INK
    assert values["borderColor"] == theme.BORDER
    assert values["primaryColor"] == values["linkColor"] == theme.ACCENT
    assert values["redColor"] == theme.CRITICAL
    assert values["greenColor"] == theme.HEALTHY
    assert values["yellowColor"] == theme.WARNING
    assert values["font"] == theme.SANS
    assert values["headingFont"] == theme.DISPLAY
    assert values["codeFont"] == theme.MONO
    assert values["baseRadius"] == f"{theme.RADIUS}px"


def test_fonts_are_bundled_with_their_licences() -> None:
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    for face in config["theme"]["fontFaces"]:
        assert (ROOT / "dashboard" / face["url"].removeprefix("app/")).is_file()
    assert len(list((ROOT / "dashboard" / "static" / "fonts").glob("OFL-*.txt"))) == 2


def _contrast(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def test_text_contrast() -> None:
    on_stage = (theme.STAGE_TEXT, theme.STAGE_SECONDARY, theme.STAGE_ACCENT, theme.STAGE_CRITICAL,
                theme.STAGE_WARNING, theme.STAGE_HEALTHY)  # fmt: skip
    pairs = [(color, theme.INK) for color in on_stage]
    pairs += [(color, theme.STAGE_NODE) for color in on_stage]
    pairs += [(theme.STAGE_TEXT, theme.STAGE_CRITICAL_NODE)]
    pairs += [(theme.STAGE_CRITICAL, theme.STAGE_CRITICAL_NODE)]
    pairs += [(color, theme.PAGE) for color in (theme.INK, theme.SECONDARY, theme.ACCENT)]
    pairs += [(theme.SURFACE, theme.ACCENT)]
    for text, background in pairs:
        assert _contrast(text, background) >= 4.5, (text, background)


def test_pages_do_not_define_their_own_colours() -> None:
    for path in (ROOT / "dashboard").rglob("*.py"):
        if path.name != "theme.py":
            assert not re.findall(r"#[0-9A-Fa-f]{6}\b", path.read_text(encoding="utf-8")), path


def test_every_service_has_a_colour() -> None:
    assert set(theme.SERVICE_COLORS) == set(TOPOLOGY)


def test_line_labels_do_not_overlap_or_leave_the_chart() -> None:
    placed = spread_labels({"a": 0.0, "b": 0.1, "c": 0.2, "d": 98.0, "e": 99.0}, 7, 100)
    ordered = sorted(placed.values())
    assert all(high - low >= 7 for low, high in pairwise(ordered))
    assert ordered[-1] <= 100
