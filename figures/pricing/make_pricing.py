"""Three-panel schematic for Section 2: who prices labor (figure* width, 455 pt).

(a) the textbook labor market, (b) the market for agent service, where compute
and power fix capacity, (c) the labor market on tasks agents can perform, where
the agent price divided by agent productivity caps the wage. Panel (c) redraws
the right panel of Figure 1 in Zhu (2026), "Who Prices Cognitive Labor in the
Age of Agents?", in this paper's notation.

Writes pricing.html and pricing.svg next to this file. Print to a vector PDF:

    python3 figures/pricing/make_pricing.py
    chrome --headless --no-pdf-header-footer \
        --print-to-pdf=figures/pricing/pricing.pdf figures/pricing/pricing.html

The curves are schematic. The two ceilings in (c) are drawn to scale with each
other: the lower one is one fifth of the upper one.
"""

from pathlib import Path

W, H = 455, 143
INK = "#000000"
GRAY = "#8a8a8a"
PURPLE, BLUE, ORANGE, RED = "#483e8c", "#1b76d2", "#dc8969", "#c0392b"
TINT = "#eeecf6"
WARM = "#fbeee8"
SANS = "Arial, Helvetica, sans-serif"
SERIF = "'Times New Roman', Times, serif"
FT, FB, FS = 8.3, 7.4, 6.9  # titles, labels, notes

PW, PH = 102, 80  # plot area
TOP = 37
BOT = TOP + PH
X0 = {"a": 27, "b": 180, "c": 346}

out = []


def add(s):
    out.append(s)


def text(x, y, s, size=FB, anchor="start", fill=INK, weight=400, extra=""):
    add(
        f'<text x="{x:.2f}" y="{y:.2f}" font-family="{SANS}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}" {extra}>{s}</text>'
    )


def var(s, size=8.6):
    """A math variable set in the paper's italic serif."""
    return f'<tspan font-family="{SERIF}" font-style="italic" font-size="{size}">{s}</tspan>'


def num(s, size=8.2):
    return f'<tspan font-family="{SERIF}" font-size="{size}">{s}</tspan>'


def sub(s):
    return f'<tspan font-family="{SERIF}" font-size="6" dy="1.7">{s}</tspan>'


def line(x1, y1, x2, y2, stroke=INK, sw=0.6, dash=None, extra=""):
    d = f'stroke-dasharray="{dash}"' if dash else ""
    add(
        f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{stroke}" '
        f'stroke-width="{sw}" {d} {extra}/>'
    )


def dot(x, y, fill, r=1.9, stroke=None):
    s = f'stroke="{stroke}" stroke-width="0.7"' if stroke else ""
    add(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{fill}" {s}/>')


def pt(panel, u, v):
    """Plot coordinates in [0, 1] x [0, 1] to page points."""
    return X0[panel] + u * PW, BOT - v * PH


def axes(panel, xlabel, ylabel, off=15.5):
    x, _ = pt(panel, 0, 0)
    add(
        f'<path d="M{x} {TOP - 5} V{BOT} H{x + PW + 5}" fill="none" stroke="{INK}" '
        'stroke-width="0.7" marker-start="url(#tip)" marker-end="url(#tip)"/>'
    )
    text(x + PW / 2, BOT + 20.5, xlabel, anchor="middle")
    yc = TOP + PH / 2
    text(x - off, yc, ylabel, anchor="middle", extra=f'transform="rotate(-90 {x - off} {yc})"')


def title(panel, letter, first, second):
    x = X0[panel] - 19
    text(x, 9.5, letter, size=FT, weight=700)
    text(x + 9, 9.5, first, size=FT)
    text(x + 9, 19.3, second, size=FT)


# Shared schematic curves, in plot coordinates.
D0, D1 = (0.10, 0.95), (1.0, 0.13)  # demand
S0, S1 = (0.04, 0.04), (0.80, 0.775)  # labor supply


def on(p0, p1, v):
    """u where the segment p0-p1 reaches height v."""
    return p0[0] + (v - p0[1]) * (p1[0] - p0[0]) / (p1[1] - p0[1])


def at(p0, p1, u):
    return p0[1] + (u - p0[0]) * (p1[1] - p0[1]) / (p1[0] - p0[0])


def curve(panel, p0, p1, color, sw=1.5):
    line(*pt(panel, *p0), *pt(panel, *p1), stroke=color, sw=sw, extra='stroke-linecap="round"')


# Textbook equilibrium.
ue = (S0[1] - D0[1] + D0[0] * (D1[1] - D0[1]) / (D1[0] - D0[0])
      - S0[0] * (S1[1] - S0[1]) / (S1[0] - S0[0])) / (
    (D1[1] - D0[1]) / (D1[0] - D0[0]) - (S1[1] - S0[1]) / (S1[0] - S0[0])
)
ve = at(S0, S1, ue)
CEIL = 0.36  # ceiling p/b in (c), and the price p in (b), as plot heights
LOW = CEIL / 5

# ---------------------------------------------------------------- (a)
title("a", "a", "Without agents, labor supply", "and demand set the wage")
axes("a", "Weeks of human work", "Weekly wage")
x, y = pt("a", ue, ve)
ax, _ = pt("a", 0, 0)
line(ax, y, x, y, dash="2 1.6", sw=0.5)
line(x, y, x, BOT, dash="2 1.6", sw=0.5)
curve("a", D0, D1, BLUE)
curve("a", S0, S1, ORANGE)
dot(x, y, INK)
text(ax - 3, y + 2.6, var("w") + sub("0"), anchor="end")
text(*pt("a", 0.17, 0.925), "Labor demand", size=FS, fill=BLUE)
text(*pt("a", 0.80, 0.82), "Labor supply", size=FS, fill=ORANGE, anchor="middle")

# ---------------------------------------------------------------- (b)
title("b", "b", "Compute and power cap agent", "supply, so the price rises with demand")
axes("b", "Agent-weeks", "Weekly price of an agent")
CAP = on(D0, D1, CEIL)  # capacity placed so that demand meets it at height CEIL
COST = 0.14
bx, _ = pt("b", 0, 0)
x, y = pt("b", CAP, CEIL)
line(bx, y, x, y, dash="2 1.6", sw=0.5)
curve("b", D0, D1, BLUE)
xc, yc = pt("b", CAP, COST)
add(
    f'<path d="M{bx:.2f} {yc:.2f} H{xc:.2f} V{TOP + 2:.2f}" fill="none" stroke="{PURPLE}" '
    'stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>'
)
dot(x, y, INK)
text(bx - 3, y + 2.6, var("p"), anchor="end")
text(xc, BOT + 9.3, var("M"), anchor="middle")
line(xc - 3.4, BOT + 2.4, xc + 3.6, BOT + 2.4, sw=0.5)
text(*pt("b", 0.17, 0.925), "Demand", size=FS, fill=BLUE)
text(*pt("b", CAP + 0.045, 0.925), "Capacity", size=FS, fill=PURPLE)
text(*pt("b", 0.04, COST + 0.045), "operating cost", size=FS, fill=PURPLE)
x1, y1 = pt("b", CAP + 0.05, 0.70)
x2, _ = pt("b", CAP + 0.25, 0.70)
add(
    f'<path d="M{x1:.2f} {y1:.2f} H{x2:.2f}" fill="none" stroke="{PURPLE}" stroke-width="0.7" '
    'marker-end="url(#ptip)"/>'
)
text(x1, y1 + 8.6, "investment", size=FS, fill=PURPLE)

# ---------------------------------------------------------------- (b) -> (c)
cx, _ = pt("c", 0, 0)
_, y = pt("c", 0, CEIL)
g0, g1 = X0["b"] + PW + 10, cx - 38
add(
    f'<path d="M{g0} {y:.2f} H{g1}" fill="none" stroke="{RED}" stroke-width="0.9" '
    'marker-end="url(#rtip)"/>'
)
text((g0 + g1) / 2, y - 4.5, "divide", size=FS, fill=RED, anchor="middle")
text((g0 + g1) / 2, y + 9.5, "by " + var("b", 8), size=FS, fill=RED, anchor="middle")

# ---------------------------------------------------------------- (c)
title("c", "c", "No firm pays a worker more", "than agents cost")
axes("c", "Weeks of work", "Weekly wage", off=28.5)
uh, ud = on(S0, S1, CEIL), on(D0, D1, CEIL)
xh, yq = pt("c", uh, CEIL)
xd, _ = pt("c", ud, CEIL)
# work filled by people and by agents under the ceiling
add(f'<rect x="{cx:.2f}" y="{yq:.2f}" width="{xh - cx:.2f}" height="{BOT - yq:.2f}" fill="{WARM}"/>')
add(f'<rect x="{xh:.2f}" y="{yq:.2f}" width="{xd - xh:.2f}" height="{BOT - yq:.2f}" fill="{TINT}"/>')
line(xh, yq, xh, BOT, dash="2 1.6", sw=0.5)
line(xd, yq, xd, BOT, dash="2 1.6", sw=0.5)
# the old equilibrium, for reference
xe, ye = pt("c", ue, ve)
line(cx, ye, xe, ye, dash="2 1.6", sw=0.5, stroke=GRAY)
curve("c", D0, D1, BLUE)
curve("c", S0, S1, ORANGE)
dot(xe, ye, "#fff", stroke=GRAY)
text(cx - 3, ye + 2.6, var("w") + sub("0"), anchor="end", fill=GRAY)
# ceilings
xr, _ = pt("c", 1.0, 0)
line(cx, yq, xr, yq, stroke=RED, sw=1.5)
_, yl = pt("c", 0, LOW)
line(cx, yl, xr, yl, stroke=RED, sw=1.0, dash="3 1.8")
dot(xh, yq, INK)
dot(xd, yq, INK)
text(cx - 3, yq + 2.6, var("p") + num("/") + var("b"), anchor="end", fill=RED)
text(cx - 3, yl + 2.6, var("p") + num("/(5") + var("b") + num(")"), anchor="end", fill=RED)
xa, _ = pt("c", 0.405, 0)
add(
    f'<path d="M{xa:.2f} {yq + 2.2:.2f} V{yl - 1.6:.2f}" fill="none" stroke="{RED}" '
    'stroke-width="0.7" marker-end="url(#rtip)"/>'
)
text(*pt("c", 0.17, 0.925), "Labor demand", size=FS, fill=BLUE)
text(*pt("c", 0.80, 0.82), "Labor supply", size=FS, fill=ORANGE, anchor="middle")
text(xr, yq - 10.6, "wage", size=FS, fill=RED, anchor="end")
text(xr, yq - 3.2, "ceiling", size=FS, fill=RED, anchor="end")
text((cx + xh) / 2, BOT + 9.3, "workers", size=FS, anchor="middle")
text((xh + xd) / 2, BOT + 9.3, "agents", size=FS, anchor="middle", fill=PURPLE)
text(xa + 3, (yq + yl) / 2 - 1.2, "agents", size=FS, fill=RED)
text(xa + 3, (yq + yl) / 2 + 6.2, "5× faster", size=FS, fill=RED)


def tip(name, color):
    return (
        f'<marker id="{name}" viewBox="0 0 6 6" refX="5.4" refY="3" markerWidth="4.6" '
        f'markerHeight="4.6" orient="auto-start-reverse"><path d="M0 0.4 L6 3 L0 5.6 Z" '
        f'fill="{color}"/></marker>'
    )


svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" '
    f'viewBox="0 0 {W} {H}"><defs>'
    + tip("tip", INK)
    + tip("rtip", RED)
    + tip("ptip", PURPLE)
    + "</defs>"
    + "\n".join(out)
    + "</svg>"
)
html = (
    '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Who prices labor</title>'
    f"<style>@page{{size:{W}pt {H}pt;margin:0}}html,body{{margin:0;padding:0;background:#fff}}"
    "svg{display:block}</style></head><body>" + svg + "</body></html>"
)
here = Path(__file__).resolve().parent
(here / "pricing.html").write_text(html, encoding="utf-8")
(here / "pricing.svg").write_text(svg, encoding="utf-8")
print("wrote", here / "pricing.html")
