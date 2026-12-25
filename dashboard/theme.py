"""Every design value of the dashboard: colours, type, spacing, motion and the stylesheet."""

from typing import NamedTuple

PAGE = "#F3F4F1"
SURFACE = "#FFFFFF"
INK = "#10151C"
SECONDARY = "#59626C"
BORDER = "#D9DCD7"
ACCENT = "#1F4BFF"
CRITICAL = "#E5322D"
HEALTHY = "#16824F"
WARNING = "#A65F00"
MUTED = "#A3AAA9"  # comparison bars

# Lighter steps for the dark stage. All text colours keep at least 4.5:1 on INK.
STAGE_TEXT = "#F3F4F1"
STAGE_SECONDARY = "#A9B2BC"
STAGE_LINE = "#46515D"
STAGE_NODE = "#1A222C"
STAGE_ACCENT = "#8FA6FF"
STAGE_CRITICAL = "#FF8A84"
STAGE_CRITICAL_NODE = "#3A1719"
STAGE_WARNING = "#F2B457"
STAGE_HEALTHY = "#6FD3A0"

SANS = "'IBM Plex Sans', 'Segoe UI', system-ui, sans-serif"
DISPLAY = "'Archivo Expanded', 'Arial Black', 'Segoe UI', sans-serif"
MONO = "'IBM Plex Mono', Consolas, monospace"
RADIUS = 2
CONTENT_WIDTH = 1840
# One gutter for masthead, stage and body keeps every left edge on the same line.
GUTTER = f"max(40px, calc((100vw - {CONTENT_WIDTH}px) / 2))"

SERVICE_COLORS = {
    "gateway": "#2F6DB5",
    "auth": "#8A7A1F",
    "orders": "#A23B72",
    "payments": "#1B7F8C",
    "inventory": "#6B7280",
}

# Failure and recovery move one dependency level per STEP_S, then the text changes.
STEP_S = 0.28
TEXT_DELAY_S = 0.8


class Status(NamedTuple):
    label: str
    color: str
    stage_color: str
    rank: int  # most urgent first


SERVICE_STATUS = {
    "critical": Status("Critical", CRITICAL, STAGE_CRITICAL, 0),
    "degraded": Status("Degraded", WARNING, STAGE_WARNING, 1),
    "healthy": Status("Healthy", HEALTHY, STAGE_SECONDARY, 2),
}
PAGE_KEYS = ("overview", "investigation", "report", "evaluation", "audit")

# Each page has its own animation name, so the fade runs on a page change and never on a rerun.
_PAGE_FADES = "".join(
    f"@keyframes page-{key} {{ from {{ opacity: 0; }} }}"
    f".st-key-page-{key} {{ animation: page-{key} .2s ease-out; }}"
    for key in PAGE_KEYS
)

STYLESHEET = f"""
<style>
{_PAGE_FADES}
@keyframes rise {{ from {{ opacity: 0; transform: translateY(18px); }} }}
@keyframes slide {{ from {{ opacity: 0; transform: translateX(-24px); }} }}
@keyframes draw {{ from {{ transform: scaleX(0); }} }}
@keyframes appear {{ from {{ opacity: 0; }} }}
@keyframes appear-b {{ from {{ opacity: 0; }} }}
@keyframes swap-a {{ from {{ opacity: 0; transform: translateY(14px); }} }}
@keyframes swap-b {{ from {{ opacity: 0; transform: translateY(14px); }} }}
@keyframes leave-a {{ from {{ opacity: 1; }} to {{ opacity: 0; }} }}
@keyframes leave-b {{ from {{ opacity: 1; }} to {{ opacity: 0; }} }}
@keyframes travel {{ from {{ offset-distance: 0%; }} to {{ offset-distance: 100%; }} }}

[data-testid="stHeader"] {{ display: none; }}
[data-testid="stSidebar"], [data-testid="stStatusWidget"] {{ display: none; }}
[data-testid="stMainBlockContainer"] {{ max-width: none; padding: 0 0 72px; }}
[data-stale="true"] {{ opacity: 1 !important; transition: none !important; }}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {{ gap: 0; }}
.st-key-body {{ padding: 40px {GUTTER} 0; gap: 40px; }}

.st-key-masthead {{ padding: 14px {GUTTER}; background: {PAGE}; }}
.st-key-masthead p {{ margin: 0; }}
[class*="st-key-problem"] {{ padding: 24px {GUTTER}; }}
.demo-note {{ padding: 8px {GUTTER}; border-top: 1px solid {BORDER}; font-size: 14px; }}
.wordmark {{ font: 800 22px/1.2 {DISPLAY}; letter-spacing: -.02em; margin-right: 20px; }}
[data-testid="stPageLink-NavLink"] {{ padding: 6px 2px; background: none !important;
  border-radius: 0; position: relative; }}
[data-testid="stPageLink-NavLink"]::after {{ content: ""; position: absolute; left: 0; right: 0;
  bottom: 0; height: 3px; background: {ACCENT}; transform: scaleX(0); transform-origin: left;
  transition: transform .2s ease-out; }}
[data-testid="stPageLink-NavLink"]:hover::after,
.st-key-nav-active [data-testid="stPageLink-NavLink"]::after {{ transform: scaleX(1); }}
.st-key-nav-active p {{ font-weight: 600; }}

.st-key-stage {{ background: {INK}; color: {STAGE_TEXT};
  padding: 36px {GUTTER} 40px; gap: 24px; }}
.st-key-stage p, .st-key-stage label {{ color: {STAGE_TEXT}; }}
.headline {{ font-family: {DISPLAY}; font-weight: 800; letter-spacing: -.03em; line-height: 1.02;
  font-size: clamp(48px, 4.2vw, 64px); margin: 0; text-wrap: balance; }}
.headline.split {{ font-size: clamp(36px, 3.2vw, 54px); }}
.meta {{ color: {STAGE_SECONDARY}; margin: 0 0 14px; }}
.deck {{ color: {STAGE_SECONDARY}; font-size: 18px; line-height: 1.5; margin: 16px 0 0;
  max-width: 64ch; }}
.swap {{ display: grid; }}
.swap > * {{ grid-area: 1 / 1; }}
.map .old {{ opacity: 0; }}
.map .old .value {{ fill: {STAGE_SECONDARY} !important; }}
.map.a .new {{ animation: appear .2s linear {TEXT_DELAY_S}s both; }}
.map.b .new {{ animation: appear-b .2s linear {TEXT_DELAY_S}s both; }}
.map.a .old {{ animation: leave-a .15s linear {TEXT_DELAY_S - 0.1:.2f}s both; }}
.map.b .old {{ animation: leave-b .15s linear {TEXT_DELAY_S - 0.1:.2f}s both; }}
.swap .old {{ opacity: 0; pointer-events: none; }}
.swap.a .new {{ animation: swap-a .4s cubic-bezier(.2,.7,.2,1) {TEXT_DELAY_S}s both; }}
.swap.b .new {{ animation: swap-b .4s cubic-bezier(.2,.7,.2,1) {TEXT_DELAY_S}s both; }}
.swap.a .old {{ animation: leave-a .15s linear {TEXT_DELAY_S - 0.1:.2f}s both; }}
.swap.b .old {{ animation: leave-b .15s linear {TEXT_DELAY_S - 0.1:.2f}s both; }}

.map svg {{ display: block; width: 100%; height: auto; }}
.map .tall {{ display: none; }}
.map text {{ font-family: {SANS}; font-variant-numeric: tabular-nums; }}
.map .name {{ font-weight: 600; fill: {STAGE_TEXT}; }}
.map .line {{ fill: none; stroke: {STAGE_LINE}; stroke-width: 1.5; }}
.map .failure {{ fill: none; stroke: {CRITICAL}; stroke-width: 2.5; stroke-dasharray: 1 1;
  stroke-dashoffset: -1; transition: stroke-dashoffset .3s linear; }}
.map .failing .failure {{ stroke-dashoffset: 0; }}
.map .dot {{ fill: {STAGE_SECONDARY}; offset-rotate: 0deg; transition: fill .3s;
  animation: travel linear infinite; }}
.map .failing .dot {{ fill: {STAGE_CRITICAL}; }}
.map .box {{ fill: {STAGE_NODE}; stroke: {STAGE_LINE}; stroke-width: 1.5;
  transition: fill .3s, stroke .3s; }}
.map .critical .box {{ fill: {STAGE_CRITICAL_NODE}; stroke: {CRITICAL}; stroke-width: 3; }}
.map .degraded .box {{ stroke: {STAGE_WARNING}; stroke-width: 2.5; }}
.map .value {{ fill: {STAGE_SECONDARY}; transition: fill .3s; }}
.map .critical .value {{ fill: {STAGE_CRITICAL}; }}
.map .degraded .value {{ fill: {STAGE_WARNING}; }}
.map .ring {{ fill: none; stroke: {STAGE_ACCENT}; stroke-width: 3; opacity: 0;
  transition: opacity .2s; }}
.map .tag {{ fill: {STAGE_ACCENT}; font-weight: 600; opacity: 0; transition: opacity .2s; }}
.map .inspected .ring, .map .inspected .tag {{ opacity: 1; }}

button[kind="primary"], button[kind="secondary"] {{ font-weight: 600; min-height: 44px;
  padding: 8px 20px; transition: background-color .18s, color .18s, border-color .18s,
  transform .18s; }}
button[kind="primary"]:hover {{ transform: translateY(-2px); }}
button[kind="primary"]:active {{ transform: none; }}
button:focus-visible, summary:focus-visible, a:focus-visible {{ outline: 3px solid {ACCENT};
  outline-offset: 2px; }}
.st-key-stage button:focus-visible {{ outline-color: {STAGE_ACCENT}; }}
.st-key-stage button[kind="secondary"] {{ background: transparent; color: {STAGE_TEXT};
  border-color: {STAGE_SECONDARY}; }}
.st-key-stage button[kind="secondary"]:hover {{ background: {STAGE_TEXT}; color: {INK}; }}
.st-key-stage button[kind="secondary"]:hover p {{ color: {INK}; }}
/* As tall as the large button, so the map stays in place when an incident starts. */
.st-key-controls {{ min-height: 64px; }}
.st-key-hero-action button {{ min-height: 64px; padding: 12px 36px; }}
.st-key-hero-action button p {{ font: 800 20px/1.2 {DISPLAY}; letter-spacing: -.01em; }}
.st-key-stage [data-testid="stSelectbox"] [role="group"] {{ background: {STAGE_NODE};
  border-color: {STAGE_SECONDARY}; min-height: 44px; align-items: center; }}
.st-key-stage [data-testid="stSelectbox"] [role="group"] * {{ background: transparent;
  color: {STAGE_TEXT}; }}

.section {{ font: 800 22px/1.2 {DISPLAY}; letter-spacing: -.02em; margin: 0; }}
.small {{ font-size: 14px; }}
.secondary {{ color: {SECONDARY}; }}
.st-key-stage .secondary {{ color: {STAGE_SECONDARY}; }}
.mono {{ font-family: {MONO}; font-size: 13px; }}
.prose {{ font-size: clamp(20px, 1.6vw, 24px); line-height: 1.45; max-width: 60ch; margin: 0; }}
.dot-mark {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%;
  margin-right: 8px; vertical-align: 1px; }}
.status {{ white-space: nowrap; }}

.kpis {{ display: grid; grid-template-columns: 7fr 5fr; grid-template-rows: repeat(3, 1fr);
  column-gap: 56px; }}
.kpi {{ display: grid; grid-template-columns: 1fr minmax(120px, 42%); align-items: center;
  gap: 4px 24px; border-top: 1px solid {BORDER}; padding: 14px 0; }}
.kpi .value {{ font: 800 40px/1.05 {DISPLAY}; letter-spacing: -.03em; white-space: nowrap; }}
.kpi.lead {{ grid-row: 1 / 4; display: flex; flex-direction: column; align-items: stretch;
  border-top: 6px solid {INK}; }}
.kpi.lead.bad {{ border-color: {CRITICAL}; }}
.kpi.lead .value {{ font-size: clamp(88px, 10.5vw, 176px); line-height: .95; margin: 8px 0; }}
.kpi.bad .value {{ color: {CRITICAL}; }}
.kpi svg {{ width: 100%; height: 48px; overflow: visible; }}
.kpi.lead svg {{ height: auto; flex: 1; min-height: 72px; max-height: 120px; }}
.kpi path {{ fill: none; stroke: {INK}; stroke-width: 2; vector-effect: non-scaling-stroke; }}
.kpi.bad path {{ stroke: {CRITICAL}; stroke-width: 3; }}

.st-key-head-services, .st-key-head-metrics {{ min-height: 48px; align-items: center; }}
.table-wrap {{ overflow: auto; border-top: 2px solid {INK}; }}
.table-wrap table {{ width: 100%; border-collapse: collapse; margin: 0; font-size: 15px;
  line-height: 1.45; font-variant-numeric: tabular-nums; }}
.table-wrap.tall-rows td {{ height: 62px; vertical-align: middle; }}
.table-wrap th {{ position: sticky; top: 0; background: {PAGE}; color: {SECONDARY};
  font-size: 14px; font-weight: 400; text-align: left; white-space: nowrap;
  padding: 10px 16px 10px 0; border: 0; box-shadow: inset 0 -1px 0 {BORDER}; }}
.table-wrap td {{ padding: 10px 16px 10px 0; border: 0; border-bottom: 1px solid {BORDER};
  vertical-align: top; overflow-wrap: anywhere; }}
.table-wrap tbody tr {{ transition: background-color .15s; }}
.table-wrap tbody tr:hover {{ background: {SURFACE}; }}
.table-wrap .number {{ text-align: right; white-space: nowrap; }}
.table-wrap .fixed {{ white-space: nowrap; overflow-wrap: normal; }}
.table-wrap th:last-child, .table-wrap td:last-child {{ padding-right: 4px; }}

.facts {{ display: flex; flex-wrap: wrap; gap: 16px 48px;
  margin: 0 !important; padding: 0 !important; }}
.facts dt, .facts dd {{ padding: 0; margin-left: 0 !important; }}
.facts dt {{ color: {SECONDARY}; font-size: 14px; }}
.facts dd {{ margin: 2px 0 0 !important; padding: 0; font-weight: 600; overflow-wrap: anywhere; }}

.entry {{ display: grid; grid-template-columns: 72px minmax(0, 1fr) 40px 280px; column-gap: 16px;
  border-top: 1px solid {BORDER}; padding: 18px 0; line-height: 1.5; }}
.entry .step {{ font: 800 34px/1 {DISPLAY}; letter-spacing: -.03em; }}
.entry .what {{ font-size: 17px; font-weight: 600; }}
.entry .link {{ height: 2px; background: {ACCENT}; margin-top: 12px; transform-origin: left; }}
.entry .ids {{ display: grid; gap: 3px; align-content: start; white-space: nowrap; }}
.entry details summary {{ cursor: pointer; color: {ACCENT}; font-size: 14px; }}
.entry pre {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: {RADIUS}px;
  padding: 12px 14px; margin: 8px 0 0; max-height: 340px; overflow: auto; font-family: {MONO};
  font-size: 12.5px; line-height: 1.5; white-space: pre-wrap; overflow-wrap: anywhere; }}
.entry.enter {{ animation: slide .4s cubic-bezier(.2,.7,.2,1); }}
.entry.enter .link {{ animation: draw .3s ease-out .35s both; }}
.entry.enter .ids {{ animation: appear .25s linear .6s both; }}
.hypothesis {{ border-top: 1px solid {BORDER}; padding: 14px 0; }}
.hypothesis.rejected .statement {{ color: {SECONDARY}; text-decoration: line-through; }}

[class*="-evidence"] .section {{ margin-top: 24px; }}
[class*="st-key-reveal-"] {{ animation: rise .5s cubic-bezier(.2,.7,.2,1) both; }}
[class*="st-key-reveal-evidence"] {{ animation-delay: .45s; }}
[class*="st-key-reveal-fix"] {{ animation-delay: .9s; }}
.st-key-approval {{ background: {SURFACE}; border-top: 6px solid {ACCENT};
  padding: 24px 28px 28px; }}
.fix {{ font: 800 28px/1.1 {DISPLAY}; letter-spacing: -.02em; margin: 0; }}

/* While a fix is being checked, the map stays in view next to the decision. */
@media (min-width: 901px) and (min-height: 700px) {{
  .st-key-page-report:has(.fix-live) > :first-child {{ position: sticky; top: 0; z-index: 5; }}
  .st-key-page-report:has(.fix-live) .st-key-stage {{ padding-top: 20px; padding-bottom: 20px; }}
}}
@media (max-width: 900px) {{
  .kpis {{ grid-template-columns: 1fr; grid-template-rows: none; }}
  .kpi.lead {{ grid-row: auto; }}
}}
@media (max-width: 640px) {{
  .st-key-masthead {{ padding: 12px 16px; gap: 4px 16px; }}
  .demo-note {{ padding: 8px 16px; }}
  [class*="st-key-problem"] {{ padding: 24px 16px; }}
  .st-key-stage {{ padding: 24px 16px 28px; }}
  .st-key-body {{ padding: 28px 16px 0; }}
  .headline, .headline.split {{ font-size: 34px; }}
  .kpi.lead .value {{ font-size: 72px; }}
  .kpi .value {{ font-size: 32px; }}
  .map .wide, .map .compact {{ display: none; }}
  .map .tall {{ display: block; }}
  .entry {{ grid-template-columns: 44px minmax(0, 1fr); }}
  .entry .step {{ font-size: 24px; }}
  .entry .link {{ display: none; }}
  .entry .ids {{ grid-column: 2; margin-top: 8px; border-left: 2px solid {ACCENT};
    padding-left: 10px; }}
  .table-wrap table {{ font-size: 13px; }}
  .table-wrap th {{ font-size: 13px; padding-right: 10px; }}
  .table-wrap td {{ padding-right: 10px; }}
  .table-wrap td[class=""] {{ min-width: 200px; }}
  .table-wrap td.mono {{ white-space: normal; min-width: 110px; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ animation: none !important; transition: none !important; }}
  button[kind="primary"]:hover {{ transform: none; }}
}}
</style>
"""
