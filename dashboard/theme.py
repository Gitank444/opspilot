"""Every design value of the dashboard: colours, type, spacing, motion and the stylesheet."""

from typing import NamedTuple

PAGE = "#0B0D0C"
PANEL = "#111413"
RAISED = "#1C201F"  # selected or hovered
BORDER = "rgba(255,255,255,0.09)"
TEXT = "#EDEDF0"
SECONDARY = "#9A9AA2"
PRIMARY = "#00804F"  # filled buttons with white text
ACCENT = "#34D399"  # lines, links and focus
CRITICAL = "#F87171"
WARNING = "#FBBF24"
HEALTHY = "#34D399"
MUTED = "#6B7280"  # comparison bars
WHITE = "#FFFFFF"

# Service map
LINE = "#3A403E"
NODE_CRITICAL = "#2A1818"
NODE_WARNING = "#292313"

SANS = "Inter, 'Segoe UI', system-ui, sans-serif"
MONO = "'JetBrains Mono', Consolas, monospace"
PANEL_RADIUS = 12
RADIUS = 8  # buttons and fields
CONTENT_WIDTH = 1200
TOPBAR = 56
# One gutter for the top bar, the header and the body keeps every left edge on the same line.
GUTTER = f"max(24px, calc((100% - {CONTENT_WIDTH}px) / 2))"

# Told apart in every pair, also with colour blindness, and distinct from the status colours.
SERVICE_COLORS = {
    "gateway": "#396ED6",
    "auth": "#A99D4B",
    "orders": "#AC4E86",
    "payments": "#43A9CB",
    "inventory": "#8D5416",
}

# Failure and recovery move one dependency level per STEP_S, then the text changes.
STEP_S = 0.2
TEXT_DELAY_S = 0.6


class Status(NamedTuple):
    label: str
    color: str
    rank: int  # most urgent first


SERVICE_STATUS = {
    "critical": Status("Critical", CRITICAL, 0),
    "degraded": Status("Degraded", WARNING, 1),
    "healthy": Status("Healthy", HEALTHY, 2),
}
PAGE_KEYS = ("overview", "investigation", "report", "evaluation", "audit")

# Each page has its own animation name, so the fade runs on a page change and never on a rerun.
_PAGE_FADES = "".join(
    f"@keyframes page-{key} {{ from {{ opacity: 0; }} }}"
    f".st-key-page-{key} {{ animation: page-{key} .2s ease-out; }}"
    for key in PAGE_KEYS
)
_LABEL = (
    f"font-family: {MONO}; font-size: 11px; line-height: 16px; font-weight: 400; "
    "letter-spacing: .08em; text-transform: uppercase"
)
_PANEL = f"background: {PANEL}; border: 1px solid {BORDER}; border-radius: {PANEL_RADIUS}px"

STYLESHEET = f"""
<style>
{_PAGE_FADES}
@keyframes rise {{ from {{ opacity: 0; transform: translateY(6px); }} }}
@keyframes slide {{ from {{ opacity: 0; transform: translateX(-8px); }} }}
@keyframes draw {{ from {{ transform: scaleX(0); }} }}
@keyframes appear {{ from {{ opacity: 0; }} }}
@keyframes appear-b {{ from {{ opacity: 0; }} }}
@keyframes leave-a {{ from {{ opacity: 1; }} to {{ opacity: 0; }} }}
@keyframes leave-b {{ from {{ opacity: 1; }} to {{ opacity: 0; }} }}
@keyframes travel {{ from {{ offset-distance: 0%; }} to {{ offset-distance: 100%; }} }}

[data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stStatusWidget"] {{
  display: none; }}
[data-testid="stMainBlockContainer"] {{ max-width: none; padding: 0 0 64px; }}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {{ gap: 0; }}
[data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}
[data-testid="stMarkdownContainer"], .stHtml {{ font-size: 14px; }}
.secondary {{ color: {SECONDARY}; }}
.small {{ font-size: 12px; line-height: 16px; }}
.mono {{ font-family: {MONO}; font-size: 12px; }}
.section {{ font-size: 17px !important; line-height: 24px; font-weight: 600 !important;
  letter-spacing: -.02em; margin: 0; padding: 0 !important; }}
.label {{ {_LABEL}; color: {SECONDARY}; }}
.prose {{ font-size: 14px; line-height: 22px; max-width: 76ch; margin: 0; }}
.dot-mark {{ display: inline-block; width: 7px; height: 7px; border-radius: 50%;
  margin-right: 8px; vertical-align: 1px; }}
.status {{ white-space: nowrap; }}

/* Top bar */
:has(> .st-key-masthead) {{ position: sticky; top: 0; z-index: 100; }}
.st-key-masthead {{ min-height: {TOPBAR}px; padding: 8px {GUTTER}; background: {PAGE};
  border-bottom: 1px solid {BORDER}; gap: 4px; }}
.st-key-masthead p {{ margin: 0; font-size: 13px; }}
.wordmark {{ font-size: 15px; font-weight: 600; letter-spacing: -.02em; margin-right: 16px; }}
[data-testid="stPageLink-NavLink"] {{ padding: 6px 12px; border-radius: {RADIUS}px;
  background: none; transition: background-color .15s, color .15s; }}
[data-testid="stPageLink-NavLink"] p {{ color: {SECONDARY}; transition: color .15s; }}
[data-testid="stPageLink-NavLink"]:hover p,
.st-key-nav-active [data-testid="stPageLink-NavLink"] p {{ color: {TEXT}; }}
[data-testid="stPageLink-NavLink"]:hover {{ background: {PANEL}; }}
.st-key-nav-active [data-testid="stPageLink-NavLink"] {{ background: {RAISED}; }}
.st-key-masthead button[kind="secondary"] {{ min-height: 32px; padding: 4px 12px; }}
.demo-note {{ padding: 8px {GUTTER}; border-bottom: 1px solid {BORDER}; color: {SECONDARY};
  font-size: 12px; line-height: 16px; }}
.demo-note strong {{ color: {TEXT}; font-weight: 500; }}
[class*="st-key-problem"] {{ padding: 24px {GUTTER}; }}

/* Page header */
.st-key-stage {{ padding: 16px {GUTTER}; min-height: 112px; justify-content: center;
  background: radial-gradient(rgba(255,255,255,.07) 1px, transparent 1px) 0 0 / 16px 16px; }}
.headline {{ font-size: 28px !important; line-height: 36px !important;
  font-weight: 600 !important; letter-spacing: -.02em; margin: 0; padding: 0 !important; }}
.meta {{ font-family: {MONO}; font-size: 12px; line-height: 16px; color: {SECONDARY};
  margin: 0 0 4px; }}
.deck {{ color: {SECONDARY}; font-size: 14px; line-height: 20px; margin: 4px 0 0;
  max-width: 88ch; }}
.st-key-actions {{ justify-content: flex-end; }}

/* Old content stays until the failure has spread, then the new content replaces it. */
.swap {{ display: grid; }}
.swap > * {{ grid-area: 1 / 1; }}
.swap .old, .map .old {{ opacity: 0; pointer-events: none; }}
.map .old .value {{ fill: {SECONDARY} !important; }}
.a > .new, .map.a .new {{ animation: appear .2s linear {TEXT_DELAY_S}s both; }}
.b > .new, .map.b .new {{ animation: appear-b .2s linear {TEXT_DELAY_S}s both; }}
.a > .old, .map.a .old {{ animation: leave-a .15s linear {TEXT_DELAY_S - 0.1:.2f}s both; }}
.b > .old, .map.b .old {{ animation: leave-b .15s linear {TEXT_DELAY_S - 0.1:.2f}s both; }}

.st-key-body {{ padding: 16px {GUTTER} 0; gap: 16px; }}
.st-key-body [data-testid="stHorizontalBlock"] {{ gap: 16px; }}
.st-key-body [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {{ gap: 16px; }}
[data-testid="stMarkdownContainer"]:has(> .map), [data-testid="stMarkdownContainer"]:has(> .kpis) {{
  margin-bottom: 0; }}
[class*="st-key-panel-"] {{ {_PANEL}; padding: 16px 24px 24px; gap: 16px; }}

/* Service map: drawn at its real size, so text and nodes keep their pixel sizes. */
.st-key-mapwrap {{ padding: 16px {GUTTER} 0; background: {PAGE}; }}
.map {{ {_PANEL}; padding: 32px; }}
.map.low {{ padding: 24px; }}
.map svg {{ display: block; width: 100%; height: auto; margin: 0 auto; overflow: visible; }}
.map .tall {{ display: none; }}
.map text {{ font-family: {SANS}; font-variant-numeric: tabular-nums; }}
.map .name {{ font-weight: 500; fill: {TEXT}; }}
.map .line {{ fill: none; stroke: {LINE}; }}
.map .failure {{ fill: none; stroke: {CRITICAL}; stroke-width: 1.5; stroke-dasharray: 1 1;
  stroke-dashoffset: -1; transition: stroke-dashoffset .2s linear; }}
.map .failing .failure {{ stroke-dashoffset: 0; }}
.map .dot {{ fill: {ACCENT}; offset-rotate: 0deg; transition: fill .2s;
  animation: travel linear infinite; }}
.map .failing .dot {{ fill: {CRITICAL}; }}
.map .box {{ fill: {RAISED}; stroke: {LINE}; transition: fill .2s, stroke .2s; }}
.map .critical .box {{ fill: {NODE_CRITICAL}; stroke: {CRITICAL}; }}
.map .degraded .box {{ fill: {NODE_WARNING}; stroke: {WARNING}; }}
.map .value {{ fill: {SECONDARY}; transition: fill .2s; }}
.map .critical .value {{ fill: {CRITICAL}; }}
.map .degraded .value {{ fill: {WARNING}; }}
.map .ring {{ fill: none; stroke: {ACCENT}; stroke-width: 1.5; opacity: 0;
  transition: opacity .2s; }}
.map .tag {{ fill: {ACCENT}; font-weight: 500; opacity: 0; transition: opacity .2s; }}
.map .inspected .ring, .map .inspected .tag {{ opacity: 1; }}

/* Buttons, fields and segmented controls */
button[kind="primary"], button[kind="secondary"] {{ min-height: 40px; padding: 8px 16px;
  border-radius: {RADIUS}px; font-weight: 500;
  transition: background-color .15s, color .15s, border-color .15s; }}
button[kind="primary"] p, button[kind="secondary"] p {{ font-size: 13px; white-space: nowrap; }}
button[kind="primary"]:not(:disabled), button[kind="primary"]:not(:disabled) p {{
  color: {WHITE}; }}
button[kind="primary"]:not(:disabled):hover {{ background: color-mix(in srgb, {PRIMARY} 84%, black);
  border-color: transparent; }}
button[kind="secondary"] {{ background: {PANEL}; border-color: {BORDER}; color: {TEXT}; }}
button[kind="secondary"]:not(:disabled):hover {{ background: {RAISED}; color: {TEXT};
  border-color: rgba(255,255,255,.2); }}
button:focus-visible, summary:focus-visible, a:focus-visible {{ box-shadow: none !important;
  outline: 2px solid {ACCENT} !important; outline-offset: 2px; }}
[data-testid="stSelectbox"] [role="group"] {{ min-height: 40px; align-items: center;
  background: {PANEL}; }}
[data-testid="stSelectbox"] [role="group"] * {{ background: transparent; font-size: 13px; }}
[data-testid="stSelectbox"] [role="group"]:focus-within,
[data-testid="stTextInputRootElement"]:focus-within {{ border-color: {ACCENT} !important; }}
[data-testid="stTextInputRootElement"], [data-testid="stTextInputRootElement"] * {{
  background: {PAGE}; }}
[data-testid="stWidgetLabel"] p {{ font-size: 12px; color: {SECONDARY}; }}
[data-testid="stCheckbox"] p {{ font-size: 13px; color: {TEXT}; }}
[data-testid="stButtonGroup"] [role="radiogroup"] {{ gap: 2px; padding: 2px; flex-wrap: wrap;
  border: 1px solid {BORDER}; border-radius: {RADIUS}px; background: {PAGE}; }}
button[data-variant="segmented_control"] {{ min-height: 24px; height: 24px; padding: 0 8px;
  margin: 0; border: 0; border-radius: 6px; background: transparent;
  transition: background-color .15s; }}
button[data-variant="segmented_control"] p {{ {_LABEL}; letter-spacing: .04em;
  color: {SECONDARY}; }}
button[data-variant="segmented_control"]:hover p {{ color: {TEXT}; }}
button[data-variant="segmented_control"][data-selected="true"] {{
  background: {RAISED} !important; }}
button[data-variant="segmented_control"][data-selected="true"] p {{ color: {TEXT}; }}
[data-testid="stExpander"] details {{ border: 0; background: none; }}
[data-testid="stExpander"] summary {{ padding: 0; min-height: 24px; color: {SECONDARY}; }}
[data-testid="stExpander"] summary p {{ font-size: 12px; }}
[data-testid="stExpanderDetails"] {{ padding: 8px 0 0; }}

/* Key figures: four equal cards */
.kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }}
.kpi {{ {_PANEL}; padding: 12px 16px; }}
.kpi .value {{ font-size: 26px; line-height: 32px; font-weight: 600; letter-spacing: -.02em;
  font-variant-numeric: tabular-nums; white-space: nowrap; margin-top: 4px; }}
.kpi.bad .value.new {{ color: {CRITICAL}; }}
.kpi svg, .kpi .services {{ display: block; width: 100%; height: 32px; margin-top: 8px; }}
.kpi svg {{ overflow: visible; }}
.kpi path {{ fill: none; stroke: {ACCENT}; stroke-width: 1.5;
  vector-effect: non-scaling-stroke; }}
.kpi.bad path {{ stroke: {CRITICAL}; }}
.kpi .services {{ display: flex; gap: 4px; align-items: flex-end; }}
.kpi .services i {{ flex: 1; height: 4px; border-radius: 2px; background: {ACCENT}; }}
.kpi .services i.critical {{ background: {CRITICAL}; }}
.kpi .services i.degraded {{ background: {WARNING}; }}

/* Tables */
.st-key-head-services, .st-key-head-metrics {{ min-height: 32px; align-items: center; }}
.table-wrap {{ overflow: auto; }}
.table-wrap table {{ width: 100%; border-collapse: collapse; margin: 0; font-size: 13px;
  line-height: 20px; font-variant-numeric: tabular-nums; }}
.table-wrap.tall-rows td {{ height: 48px; vertical-align: middle; }}
.table-wrap th {{ {_LABEL}; letter-spacing: .04em; position: sticky; top: 0;
  background: {PANEL}; color: {SECONDARY}; text-align: left; white-space: nowrap;
  padding: 8px 16px 8px 0; border: 0; box-shadow: inset 0 -1px 0 {BORDER}; }}
.table-wrap td {{ padding: 8px 16px 8px 0; border: 0; border-bottom: 1px solid {BORDER};
  vertical-align: top; overflow-wrap: anywhere; }}
.table-wrap tbody tr:last-child td {{ border-bottom: 0; }}
.table-wrap tbody tr {{ transition: background-color .15s; }}
.table-wrap tbody tr:hover {{ background: rgba(255,255,255,.03); }}
.table-wrap .number {{ text-align: right; white-space: nowrap; }}
.table-wrap .fixed {{ white-space: nowrap; overflow-wrap: normal; }}
.table-wrap th:last-child, .table-wrap td:last-child {{ padding-right: 0; }}

.facts {{ display: flex; flex-wrap: wrap; gap: 16px 32px;
  margin: 0 !important; padding: 0 !important; }}
.facts dt, .facts dd {{ padding: 0; margin-left: 0 !important; }}
.facts dt {{ {_LABEL}; color: {SECONDARY}; }}
.facts dd {{ margin: 4px 0 0 !important; font-size: 13px; line-height: 20px;
  overflow-wrap: anywhere; }}

/* Investigation: steps on the left and their evidence on the right of one panel */
.st-key-split {{ {_PANEL}; gap: 0; overflow: hidden; }}
.entry, .split-head {{ display: grid; grid-template-columns: 7fr 6fr; position: relative; }}
.split-head > div {{ padding: 12px 24px; border-bottom: 1px solid {BORDER}; }}
.split-head > :last-child, .entry .evidence {{ border-left: 1px solid {BORDER}; }}
.entry {{ border-top: 1px solid {BORDER}; font-size: 13px; line-height: 20px; }}
.split-head + .entry {{ border-top: 0; }}
.entry .action {{ display: grid; grid-template-columns: 24px minmax(0, 1fr);
  padding: 12px 24px 12px 16px; }}
.entry .step {{ font-family: {MONO}; font-size: 12px; color: {SECONDARY}; }}
.entry .what {{ font-size: 14px; font-weight: 500; }}
.entry .action, .entry .evidence {{ min-width: 0; }}
.entry .action .mono, .entry .evidence {{ overflow-wrap: anywhere; }}
.entry .evidence {{ position: relative; padding: 12px 24px; }}
.entry .link {{ position: absolute; left: -9px; top: 21px; width: 25px; height: 1px;
  background: {ACCENT}; transform-origin: left; }}
.entry .ids {{ display: grid; gap: 4px; }}
.entry details summary {{ cursor: pointer; color: {ACCENT}; font-size: 12px; }}
.entry .ids + details {{ margin-top: 8px; }}
.entry pre {{ background: {PAGE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
  padding: 12px; margin: 8px 0 0; max-height: 320px; overflow: auto; font-family: {MONO};
  font-size: 12px; line-height: 18px; white-space: pre-wrap; overflow-wrap: anywhere; }}
.entry.enter {{ animation: slide .2s ease-out; }}
.entry.enter .link {{ animation: draw .2s ease-out .15s both; }}
.entry.enter .ids {{ animation: appear .2s linear .25s both; }}
.hypothesis {{ border-top: 1px solid {BORDER}; padding: 12px 0; font-size: 13px;
  line-height: 20px; }}
.hypothesis:first-child {{ border-top: 0; padding-top: 0; }}
.hypothesis:last-child {{ padding-bottom: 0; }}
.hypothesis.rejected .statement {{ color: {SECONDARY}; text-decoration: line-through; }}

/* Report */
[class*="st-key-reveal-"] {{ animation: rise .2s ease-out both; }}
[class*="st-key-reveal-evidence"] {{ animation-delay: .15s; }}
[class*="st-key-reveal-fix"] {{ animation-delay: .3s; }}
[class*="-evidence"], [class*="-fix"] {{ gap: 16px; }}
.fix {{ font-size: 14px; line-height: 20px; font-weight: 600; margin: 0; }}

/* While a fix is being checked, the map stays in view next to the decision. */
@media (min-width: 1100px) and (min-height: 700px) {{
  .st-key-page-report:has(.fix-live) > :first-child {{ position: sticky; top: {TOPBAR}px;
    z-index: 5; background: {PAGE}; box-shadow: 0 16px 0 {PAGE}; }}
}}
@media (max-width: 1099px) {{
  .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); grid-auto-rows: 1fr; }}
  .map, .map.low {{ padding: 24px 16px; }}
  .map .wide, .map .slim {{ display: none; }}
  .map .tall {{ display: block; max-width: 320px; }}
}}
@media (max-width: 640px) {{
  .st-key-masthead, .demo-note, [class*="st-key-problem"], .st-key-stage, .st-key-body,
  .st-key-mapwrap {{ padding-left: 16px; padding-right: 16px; }}
  .st-key-masthead [data-testid="stPageLink-NavLink"] {{ padding: 4px 8px; }}
  .wordmark {{ margin-right: 8px; }}
  .headline {{ font-size: 24px !important; line-height: 32px !important; }}
  .st-key-actions {{ justify-content: flex-start; }}
  .kpis {{ gap: 8px; }}
  .kpi {{ padding: 12px; }}
  .kpi .value {{ font-size: 22px; }}
  [class*="st-key-panel-"] {{ padding: 16px; }}
  .entry, .split-head {{ grid-template-columns: minmax(0, 1fr); }}
  .split-head > :last-child {{ display: none; }}
  .entry .action {{ padding: 12px 16px 8px; }}
  .entry .evidence {{ border-left: 0; padding: 0 16px 12px 40px; }}
  .entry .link {{ display: none; }}
  .table-wrap table {{ font-size: 12px; }}
  .table-wrap th {{ white-space: normal; vertical-align: bottom; letter-spacing: 0; }}
  .table-wrap th, .table-wrap td {{ padding-right: 10px; }}
  .table-wrap td[class=""] {{ min-width: 120px; }}
  .table-wrap td[class=""]:last-child {{ min-width: 180px; }}
  .table-wrap td[class=""]:nth-child(6) {{ min-width: 320px; }}
  .table-wrap td.mono {{ white-space: normal; min-width: 110px; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ animation: none !important; transition: none !important; }}
}}
</style>
"""
