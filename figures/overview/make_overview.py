"""Benchmark overview schematic for the paper (figure* width, 455 pt).

Writes overview.html next to this file. Print it to a vector PDF with headless
Chrome; the page size equals the figure, so no cropping is needed:

    python3 figures/overview/make_overview.py
    chrome --headless --no-pdf-header-footer \
        --print-to-pdf=figures/overview/overview.pdf figures/overview/overview.html

The figure shows the design of the main evaluation (blind_oligopoly: three
providers, 64 tasks, trials O/S/H). The one example rule only illustrates the
rule language; no scores appear.
"""

from pathlib import Path

W, H = 455, 275
INK = "#000000"
PURPLE, BLUE, ORANGE = "#483e8c", "#1b76d2", "#dc8969"
TINT = "#eeecf6"  # container
CODE = "#f3f3f3"  # code boxes
RED = "#c0392b"
MARK = "#ffe69a"  # highlighter behind public statistics
CW = 0.602  # Menlo advance, em
# Font sizes in pt at print size (the figure spans the 455 pt text width).
FT, FB, FS, FM, FX = 9.4, 8.3, 7.8, 6.9, 7.2  # titles, labels, notes, mono, ticks
SANS = "Arial, Helvetica, sans-serif"
MONO = "Menlo, Consolas, monospace"

out = []


def add(s):
    out.append(s)


def text(x, y, s, size=7.4, anchor="start", fill=INK, font=SANS, weight=400, extra=""):
    add(
        f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}" {extra}>{s}</text>'
    )


def rect(x, y, w, h, fill="#fff", stroke=INK, sw=0.5, rx=2.5, extra=""):
    add(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{sw}" {extra}/>'
    )


def arrow(d, extra=""):
    add(
        f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="0.6" '
        f'marker-end="url(#tip)" {extra}/>'
    )


def badge(x, y, n):
    add(f'<circle cx="{x}" cy="{y}" r="5" fill="{INK}"/>')
    text(x, y + 2.75, n, size=7.6, anchor="middle", fill="#fff")


def icon(name, x, y, s=1.0):
    add(f'<g transform="translate({x} {y}) scale({s})">{ICONS[name]}</g>')


def doc(lines):
    return (
        '<rect x="-8" y="-9" width="15" height="19" rx="1.3" fill="#A6B8D2"/>'
        '<path d="M-6 -11 H3 L8 -6 V8 H-6 Z" fill="#E3EBF6" stroke="#98A9C1" stroke-width="0.55"/>'
        '<path d="M3 -11 L8 -6 H3 Z" fill="#94A5C2"/>'
        f'<path d="M-3 -6 H0 M-3 -2 H5 M-3 1 H5 M-3 4 H2" fill="none" stroke="{lines}" stroke-width="1.35"/>'
    )


ICONS = {
    "brief": doc("#6073DD"),
    "robot": (
        '<path d="M0 -6 V-10" fill="none" stroke="#293456" stroke-width="1.4"/>'
        '<circle cx="0" cy="-10" r="2" fill="#F7B443"/>'
        '<rect x="-12" y="-3" width="24" height="9" rx="2.6" fill="#EE7861"/>'
        '<rect x="-10" y="-7" width="20" height="16" rx="4.2" fill="#805AC3"/>'
        '<rect x="-9" y="-7.5" width="18" height="15" rx="4" fill="#C5C6FC"/>'
        '<rect x="-7.6" y="-4.2" width="15.2" height="8" rx="3" fill="#293456"/>'
        '<path d="M-3.8 -1.4 V.5 M3.8 -1.4 V.5" fill="none" stroke="#74F3F2" stroke-width="1.85"/>'
        '<path d="M-2 5.7 H2" fill="none" stroke="#293456" stroke-width="1.15"/>'
    ),
    "provider": (
        '<rect x="-7.5" y="-8" width="15" height="16" rx="1.6" fill="#293456"/>'
        '<rect x="-6" y="-6.4" width="12" height="3.6" rx="0.8" fill="#C5C6FC"/>'
        '<rect x="-6" y="-1.8" width="12" height="3.6" rx="0.8" fill="#C5C6FC"/>'
        '<rect x="-6" y="2.8" width="12" height="3.6" rx="0.8" fill="#C5C6FC"/>'
        '<circle cx="-4" cy="-4.6" r="0.9" fill="#25A99E"/>'
        '<circle cx="-4" cy="0" r="0.9" fill="#25A99E"/>'
        '<circle cx="-4" cy="4.6" r="0.9" fill="#F7B443"/>'
        '<path d="M-1.5 -4.6 H4.5 M-1.5 0 H4.5 M-1.5 4.6 H4.5" fill="none" stroke="#805AC3" stroke-width="0.9"/>'
    ),
    "firm": (
        '<rect x="-6.5" y="-7" width="3" height="10" rx="0.3" fill="#7C8FAF"/>'
        '<path d="M-8 -2 L-2 -5 V-2 L3 -5 V-2 L8 -5 V6 H-8 Z" fill="#7397D3"/>'
        '<path d="M-8 4 H8 V6 H-8 Z" fill="#434F8E"/>'
        '<rect x="-6" y="-0.7" width="2.4" height="2.3" rx="0.2" fill="#FFF1CB"/>'
        '<rect x="-1" y="-0.7" width="2.4" height="2.3" rx="0.2" fill="#FFF1CB"/>'
        '<rect x="4" y="-0.7" width="2.4" height="2.3" rx="0.2" fill="#FFF1CB"/>'
    ),
    "people": (
        '<rect x="-7" y="0" width="6" height="4.8" rx="2" fill="#EE7861" stroke="#FFFFFF" stroke-width="0.45"/>'
        '<circle cx="-4" cy="-2.8" r="2.5" fill="#FBD0A3" stroke="#FFFFFF" stroke-width="0.45"/>'
        '<path d="M-6.5 -3 Q-4 -9 -1.5 -3 Z" fill="#443448"/>'
        '<rect x="1" y="0" width="6" height="4.8" rx="2" fill="#25A99E" stroke="#FFFFFF" stroke-width="0.45"/>'
        '<circle cx="4" cy="-2.8" r="2.5" fill="#FBD0A3" stroke="#FFFFFF" stroke-width="0.45"/>'
        '<path d="M1.5 -3 Q4 -9 6.5 -3 Z" fill="#443448"/>'
        '<rect x="-3" y="2" width="6" height="4.8" rx="2" fill="#6073DD" stroke="#FFFFFF" stroke-width="0.45"/>'
        '<circle cx="0" cy="-0.8" r="2.5" fill="#FBD0A3" stroke="#FFFFFF" stroke-width="0.45"/>'
        '<path d="M-2.5 -1 Q0 -7 2.5 -1 Z" fill="#443448"/>'
    ),
    "gov": (
        '<path d="M-8 -3 L0 -8 L8 -3 Z M-7 6 H7 V8 H-7 Z" fill="#293456"/>'
        '<rect x="-7" y="-2.4" width="14" height="1.5" rx="0.3" fill="#6073DD"/>'
        '<rect x="-5" y="0" width="2" height="5" fill="#778AC7"/>'
        '<rect x="-1" y="0" width="2" height="5" fill="#778AC7"/>'
        '<rect x="3" y="0" width="2" height="5" fill="#778AC7"/>'
        '<circle cx="0" cy="-4.4" r="1.25" fill="#F7B443"/>'
    ),
}


def tag(xr, y, s):
    """Right-aligned policy channel tag."""
    w = len(s) * CW * FM + 5
    rect(xr - w, y - 7, w, 9.2, fill=TINT, stroke="none", rx=1.5)
    text(xr - 2.5, y, s, size=FM, font=MONO, anchor="end", fill=PURPLE)


# ───────────────────────── step 1: write one policy ─────────────────────────
badge(5.5, 6.3, "1")
text(14, 9.6, "Write one policy for two unknown futures", size=FT)

icon("brief", 22, 37, 1.15)
text(22, 60, "Local brief", size=FB, anchor="middle")
text(22, 69, "public data", size=FS, anchor="middle")
arrow("M38 37 H54")
icon("robot", 72, 38, 1.15)
text(72, 60, "Policymaker", size=FB, anchor="middle")
text(72, 69, "LLM under test", size=FS, anchor="middle")
arrow("M90 37 H105")

BX, BY, BW, BH = 106, 16, 172, 69
rect(BX, BY, BW, BH, fill=CODE)
text(BX + 6, BY + 10.2, "Policy: one executable rule per channel", size=FB)
rows = [
    ("purchase", "tax on agent and tool purchases"),
    ("employer", "subsidy for wages or training"),
    ("person", "transfer to each resident"),
    ("owner", "surtax on dividends"),
    ("fund", "public stake in AI providers"),
]
for i, (k, d) in enumerate(rows):
    yy = BY + 20.4 + 8.6 * i
    text(BX + 6, yy, k, size=FM, font=MONO, fill=PURPLE)
    text(BX + 44, yy, d, size=FS)
text(BX + 6, BY + 64.6, "e.g.", size=FS)
text(BX + 23, BY + 64.6, "purchase: 0.5 if staff == 0 else 0", size=FM, font=MONO,
     extra='xml:space="preserve"')

# ───────────────────────── step 4: revise ─────────────────────────
badge(290.5, 6.3, "4")
text(299, 9.6, "Revise in quarters 7, 12, and 17", size=FT)
icon("robot", 299, 38, 1.15)
RX, RY, RW, RH = 322, 16, 132.6, 42
rect(RX, RY, RW, RH, fill=CODE)
text(RX + 6, RY + 10.2, "Three trials per task", size=FB)
trials = [
    ("Revise", "new rules per future"),
    ("Hold", "first policy replayed"),
    ("One-shot", "knows it cannot revise"),
]
for i, (k, d) in enumerate(trials):
    yy = RY + 20.4 + 8.6 * i
    text(RX + 6, yy, k, size=FS, fill=PURPLE)
    text(RX + 44, yy, d, size=FS)

# ───────────────────────── container ─────────────────────────
CY = 101
rect(0.4, CY, W - 0.8, H - CY - 0.4, fill=TINT, stroke=PURPLE, sw=0.6, rx=5)
rect(10, CY - 7.2, 88, 14.4, fill=PURPLE, stroke="none", rx=3)
text(54, CY + 3.3, "PolicymakerBench", size=9.2, anchor="middle", fill="#fff")

PY = 113
PH = H - PY - 6
TX, TW = 6, 121
SX, SW_ = 137, 188
GX, GW = 335, 114
for x, w in ((TX, TW), (SX, SW_), (GX, GW)):
    rect(x, PY, w, PH, rx=3.5)

# arrows between the top row and the simulator
arrow(f"M228 {BY + BH} V{PY - 0.6}")
badge(219, 95.5, "2")
arrow(f"M292 {PY} V52.5")
text(288, 95, "public history", size=FS, anchor="end")
arrow(f"M306 52 V{PY - 0.6}")
text(310, 95, "revised policy", size=FS)

# ───────────────────────── panel: task construction ─────────────────────────
x0 = TX + 6
text(x0, PY + 12.6, "Task construction", size=FT)
text(TX + TW - 6, PY + 12.6, "64 tasks", size=FS, anchor="end")

# a pair of economies
cy = PY + 19
for j in range(2):
    cx = x0 + j * 61
    rect(cx, cy, 48, 17, rx=2)
    icon("firm", cx + 10, cy + 9, 0.76)
    icon("people", cx + 24, cy + 8.4, 0.76)
    icon("provider", cx + 38, cy + 8.6, 0.68)
text(x0 + 54.5, cy + 12, "≠", size=9.2, anchor="middle")
text(x0, cy + 27.5, "16 pairs; only wage scale or", size=FS)
text(x0, cy + 36.3, "power limit differs. Each under", size=FS)

# technology scenarios
ty = cy + 41.5
rect(x0, ty, 41, 12.5, fill="#fff", rx=6.2)
text(x0 + 20.5, ty + 9, "Near term", size=FS, anchor="middle")
rect(x0 + 43.5, ty, 65.5, 12.5, fill=PURPLE, stroke=PURPLE, rx=6.2)
text(x0 + 76.2, ty + 9, "Superintelligence", size=FS, anchor="middle", fill="#fff")

# two futures
fy = ty + 29.5
text(x0, fy, "Two futures: demand or home", size=FS)
text(x0, fy + 8.8, "production; direction hidden", size=FS)
px, pw = x0 + 3, 94  # quarter 1 .. 20
top, mid, bot = fy + 23.5, fy + 32.5, fy + 41.5
q = lambda k: px + (k - 1) * pw / 19  # noqa: E731
for k in (6, 11, 16):
    add(f'<path d="M{q(k)} {top} V{bot}" fill="none" stroke="{INK}" stroke-width="0.4" stroke-dasharray="1.2 1.2"/>')
add(f'<path d="M{q(1)} {mid} H{q(6)}" fill="none" stroke="{INK}" stroke-width="1.1"/>')
for color, a, b in ((BLUE, top, bot), (ORANGE, bot, top)):
    add(
        f'<path d="M{q(6)} {a} H{q(11)} M{q(11)} {b} H{q(16)} M{q(16)} {a} H{q(20)}" '
        f'fill="none" stroke="{color}" stroke-width="1.1"/>'
    )
text(q(20) + 3.5, top + 2.6, "1", size=FX, fill=BLUE)
text(q(20) + 3.5, bot + 2.6, "2", size=FX, fill="#b9603c")
for k in (7, 12, 17):  # revision windows
    add(f'<path d="M{q(k) - 2.2} {fy + 14} H{q(k) + 2.2} L{q(k)} {fy + 18} Z" fill="{INK}"/>')
text(q(7) - 4.5, fy + 18.8, "revise", size=FS, anchor="end")
ay = bot + 6.5
add(f'<path d="M{q(1)} {ay} H{q(20)}" fill="none" stroke="{INK}" stroke-width="0.5"/>')
for k in (1, 6, 11, 16, 20):
    add(f'<path d="M{q(k)} {ay} v2" fill="none" stroke="{INK}" stroke-width="0.5"/>')
    text(q(k), ay + 9.6, f"Q{k}", size=FX, anchor="middle")

# ───────────────────────── panel: simulated economy ─────────────────────────
s0 = SX + 6
text(s0, PY + 12.6, "Simulated economy", size=FT)
text(SX + SW_ - 6, PY + 12.6, "20 quarters", size=FS, anchor="end")
# two stacked cards: future 2 behind future 1
cx0, cy0, cw, ch = s0, PY + 31, SW_ - 18, PH - 31 - 6
rect(cx0 + 6, cy0 - 8, cw, ch, fill="#fff", stroke=ORANGE, sw=0.7, rx=2.5)
rect(cx0, cy0, cw, ch, fill="#fff", stroke=BLUE, sw=0.7, rx=2.5)
rect(cx0 + cw - 33, cy0 - 13, 34, 10, fill="#fff", stroke=ORANGE, sw=0.7, rx=2)
text(cx0 + cw - 16, cy0 - 5.6, "future 2", size=FX, anchor="middle", fill="#b9603c")
rect(cx0 + 6, cy0 - 5, 34, 10, fill="#fff", stroke=BLUE, sw=0.7, rx=2)
text(cx0 + 23, cy0 + 2.4, "future 1", size=FX, anchor="middle", fill=BLUE)

# (icon, title, note, policy channels)
actors = [
    ("provider", "3 AI providers", "price agent-weeks, invest, may exit", ["fund"]),
    ("firm", "24 firms", "retain, assist, or automate", ["purchase", "employer"]),
    ("people", "20 workers, 2 investors", "wages, dividends, transfers", ["person", "owner"]),
    ("gov", "Government", "applies the policy, shares surplus", []),
]
step = (ch - 10) / len(actors)
centers = [cy0 + 8 + step * (k + 0.5) for k in range(len(actors))]
for yc, (ic, name, note, tags) in zip(centers, actors):
    if ic == "provider":  # a small deck of three servers
        for dx, dy_ in ((-3.6, -2.4), (0, 0), (3.6, 2.4)):
            icon(ic, cx0 + 14 + dx, yc + dy_, 0.76)
    else:
        icon(ic, cx0 + 14, yc, 1.0)
    text(cx0 + 29, yc - 1.4, name, size=FB)
    text(cx0 + 29, yc + 7.6, note, size=FS)
    if len(tags) == 1:  # on the title line, clear of the note
        tag(cx0 + cw - 4, yc - 1.4, tags[0])
    else:
        for k, t in enumerate(tags):
            tag(cx0 + cw - 4, yc + 3.2 + (k - (len(tags) - 1) / 2) * 10, t)
for a, b in zip(centers, centers[1:]):
    arrow(f"M{cx0 + 14} {a + 10} V{b - 10.2}")

# ───────────────────────── panel: scoring ─────────────────────────
g0 = GX + 6
gw = GW - 12
text(g0, PY + 12.6, "Scoring", size=FT)
dy = PY + 19
rect(g0, dy, gw, 43, rx=2)
text(g0 + gw / 2, dy + 11, "Feasible in both futures?", size=FB, anchor="middle")
for i, s_ in enumerate(("valid rules", "debt within the limit", "everyone consumes")):
    yb = dy + 21 + 8.5 * i
    add(
        f'<path d="M{g0 + 9} {yb - 2.8} l2 2.2 l3.5 -4.6" fill="none" '
        f'stroke="{PURPLE}" stroke-width="0.9"/>'
    )
    text(g0 + 18.5, yb, s_, size=FS)

ry = dy + 43
uy = ry + 24
xn = g0 + gw - 25
arrow(f"M{g0 + 14} {ry} V{uy - 0.6}")
text(g0 + 17.5, ry + 14.5, "yes", size=FS)
arrow(f"M{xn} {ry} V{ry + 8.4}")
text(xn - 3.5, ry + 7.2, "no", size=FS, anchor="end")
rect(xn - 25, ry + 9, 50, 12.4, fill="#fff", stroke=RED, rx=2)
text(xn, ry + 18, "tied for last", size=FS, anchor="middle", fill=RED)

rect(g0, uy, gw, 23.5, rx=2)
text(g0 + gw / 2, uy + 9.8, "Rank by mean utility of", size=FS, anchor="middle")
text(g0 + gw / 2, uy + 18.6, "22 residents in 2 futures", size=FS, anchor="middle")

ebottom = PY + PH - 5.5
ey = ebottom - 33
arrow(f"M{g0 + 14} {uy + 23.5} V{ey - 0.6}")
rect(g0, ey, gw, 33, rx=2)
text(g0 + gw / 2, ey + 10, "Report welfare gain over", size=FS, anchor="middle")
text(g0 + gw / 2, ey + 18.8, "current law: all residents", size=FS, anchor="middle")
text(g0 + gw / 2, ey + 27.6, "and the nine lowest earners", size=FS, anchor="middle")

# arrows between panels
my = PY + PH / 2
arrow(f"M{TX + TW} {my} H{SX - 0.6}")
arrow(f"M{SX + SW_} {my} H{GX - 0.6}")
badge((SX + SW_ + GX) / 2, my - 8.5, "3")

svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}pt" height="{H}pt" '
    f'viewBox="0 0 {W} {H}">'
    '<defs><marker id="tip" viewBox="0 0 6 6" refX="5.4" refY="3" markerWidth="4.6" '
    f'markerHeight="4.6" orient="auto-start-reverse"><path d="M0 0.4 L6 3 L0 5.6 Z" fill="{INK}"/>'
    "</marker></defs>" + "\n".join(out) + "</svg>"
)
html = (
    '<!DOCTYPE html><html><head><meta charset="utf-8"><title>PolicymakerBench overview</title>'
    f"<style>@page{{size:{W}pt {H}pt;margin:0}}html,body{{margin:0;padding:0;background:#fff}}"
    "svg{display:block}</style></head><body>" + svg + "</body></html>"
)
here = Path(__file__).resolve().parent
(here / "overview.html").write_text(html, encoding="utf-8")
(here / "overview.svg").write_text(svg, encoding="utf-8")
print("wrote", here / "overview.html")
