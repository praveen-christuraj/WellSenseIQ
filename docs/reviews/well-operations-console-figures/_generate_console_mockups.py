"""Render the Well Operations *console* figures for the rework plan.

These are **rendered interface mock-ups**, not screenshots of a running build: the
plan in `docs/reviews/well-operations-operations-console-plan.md` is reviewed from
them before any code is written. Every colour, radius, type size and spacing below
comes from `frontend/src/designSystem.ts` (light theme); type is the bundled Inter
family and IBM Plex Mono for figures, both shipped in `fonts/` so the rendering does
not depend on the machine's font set.

Run from the repository root:

    python3 docs/reviews/well-operations-console-figures/_generate_console_mockups.py

Requires Pillow (`pip install pillow`). Output: PNGs next to this file.

The committed PNGs are re-encoded to an optimised 256-colour palette (flat
interface artwork has far fewer colours than that), which keeps the repository
light without a visible difference; re-running the scripts writes full-colour
files, so re-quantise before committing if that matters to you.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent
FONT_DIR = OUT / "fonts"
S = 2  # supersample factor; saved images are 1/S of the drawing canvas

# --------------------------------------------------------------------------- tokens
CANVAS = "#F3F6F6"
PAPER = "#FFFFFF"
HOVER = "#F0F5F5"
SELECTED = "#E2EEEF"
DIVIDER = "#DFE7E8"
DIVIDER_STRONG = "#C2CFD1"
TEXT = "#0D1B22"
MUTED = "#52666D"
DISABLED = "#84969D"
PRIMARY = "#15515B"
PRIMARY_SOFT = "#E7F2F3"
PRIMARY_LINE = "#C2DBDF"
BRASS = "#A9782B"
BRASS_SOFT = "#F3E7CE"
SUCCESS_FG, SUCCESS_BG, SUCCESS_BD = "#1B5E3F", "#E8F3EC", "#C4DFCF"
WARNING_FG, WARNING_BG, WARNING_BD = "#76500E", "#FAF3E4", "#EAD7B1"
ERROR_FG, ERROR_BG, ERROR_BD = "#94261F", "#FBECEB", "#F0CBC7"
INFO_FG, INFO_BG, INFO_BD = "#10454F", "#E7F1F3", "#C2DBDF"
NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD = "#45585F", "#EEF3F4", "#DDE6E8"
RAIL = "#0B3037"
RAIL_RAISED = "#103F47"
RAIL_TEXT = "#DCE9EC"
RAIL_MUTED = "#7E959D"
RAIL_LINE = "#1E444B"
RAIL_ACTIVE = "#1D5760"

TONE = {
    "muted": (MUTED, NEUTRAL_BG, NEUTRAL_BD),
    "neutral": (NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD),
    "success": (SUCCESS_FG, SUCCESS_BG, SUCCESS_BD),
    "warning": (WARNING_FG, WARNING_BG, WARNING_BD),
    "error": (ERROR_FG, ERROR_BG, ERROR_BD),
    "info": (INFO_FG, INFO_BG, INFO_BD),
    "brand": (PRIMARY, PRIMARY_SOFT, PRIMARY_LINE),
    "brass": (BRASS, BRASS_SOFT, "#E6CFA0"),
}

_FILES = {
    "regular": "Inter-Regular-400.ttf",
    "medium": "Inter-Medium-500.ttf",
    "semi": "Inter-SemiBold-600.ttf",
    "semi2": "Inter-SemiBold-650.ttf",
    "bold": "Inter-Bold-700.ttf",
    "black": "Inter-ExtraBold-800.ttf",
    "mono": "PlexMono-Regular.ttf",
    "mono-medium": "PlexMono-Medium.ttf",
    "mono-bold": "PlexMono-SemiBold.ttf",
}


def font(size: float, weight: str = "regular") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / _FILES[weight]), int(round(size * S)))


def px(v: float) -> int:
    return int(round(v * S))


class C:
    """A small canvas with the product's primitives, so figures stay on-system."""

    def __init__(self, w: float, h: float, fill=CANVAS):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (px(w), px(h)), fill)
        self.d = ImageDraw.Draw(self.img)
        self.f = {
            "h1": font(21, "black"),
            "h2": font(16.5, "bold"),
            "h3": font(13, "semi2"),
            "h4": font(11.5, "semi2"),
            "eyebrow": font(8.8, "bold"),
            "body": font(11),
            "body-m": font(11, "medium"),
            "body-s": font(9.8),
            "label": font(9.4, "medium"),
            "micro": font(8.6),
            "micro-b": font(8.6, "semi2"),
            "kpi": font(25, "black"),
            "kpi-s": font(19, "bold"),
            "mono": font(9.6, "mono"),
            "mono-b": font(9.6, "mono-bold"),
            "mono-l": font(10.6, "mono-medium"),
            "mono-xl": font(15, "mono-bold"),
        }

    # -- primitives ---------------------------------------------------------
    def rect(self, x, y, w, h, fill=None, outline=None, r=0, width=1):
        box = [px(x), px(y), px(x + w), px(y + h)]
        if r:
            self.d.rounded_rectangle(box, radius=px(r), fill=fill, outline=outline, width=max(1, px(width)))
        else:
            self.d.rectangle(box, fill=fill, outline=outline, width=max(1, px(width)))

    def line(self, x1, y1, x2, y2, fill=DIVIDER, width=1):
        self.d.line([px(x1), px(y1), px(x2), px(y2)], fill=fill, width=max(1, px(width)))

    def text(self, x, y, s, f="body", fill=TEXT, anchor="la", spacing=None):
        kw = {"font": self.f[f], "fill": fill, "anchor": anchor}
        if spacing is not None:
            kw["spacing"] = px(spacing)
        self.d.text((px(x), px(y)), s, **kw)

    def tw(self, s, f="body") -> float:
        return self.d.textlength(s, font=self.f[f]) / S

    def chip(self, x, y, label, tone="neutral", f="micro-b", h=17, padx=7, dot=None, outline=True):
        fg, bg, bd = TONE[tone]
        w = self.tw(label, f) + padx * 2 + (7 if dot else 0)
        self.rect(x, y, w, h, fill=bg, outline=bd if outline else None, r=h / 2)
        tx = x + padx
        if dot:
            self.rect(tx, y + h / 2 - 2.4, 4.8, 4.8, fill=dot, r=2.4)
            tx += 7
        self.text(tx, y + h / 2 + 0.2, label, f, fg, anchor="lm")
        return w

    def button(self, x, y, label, primary=False, h=27, w=None, f="body-m", tone=None, icon=None):
        pad = 13
        extra = 12 if icon else 0
        w = w or self.tw(label, f) + pad * 2 + extra
        if primary:
            self.rect(x, y, w, h, fill=PRIMARY, r=6)
            fg = "#FFFFFF"
        elif tone == "danger":
            self.rect(x, y, w, h, fill=PAPER, outline=ERROR_BD, r=6)
            fg = ERROR_FG
        else:
            self.rect(x, y, w, h, fill=PAPER, outline=DIVIDER_STRONG, r=6)
            fg = TEXT
        tx = x + pad
        if icon:
            self.icon(icon, tx, y + h / 2, 5.2, fg, stroke=1.3)
            tx += 12
        self.text(tx, y + h / 2 + 0.2, label, f, fg, anchor="lm")
        return w

    def icon(self, kind, cx, cy, r, colour, stroke=1.2):
        d = self.d
        def L(pts, w=stroke):
            d.line([(px(cx + px_ / S), px(cy + py_ / S)) for px_, py_ in pts], fill=colour, width=max(1, px(w)), joint="curve")
        if kind == "dot":
            self.rect(cx - r / 2, cy - r / 2, r, r, fill=colour, r=r / 2)
        elif kind == "chevron":
            L([(-r / 2, -r / 3), (0, r / 4), (r / 2, -r / 3)], stroke)
        elif kind == "down":
            L([(-r, -r / 3), (0, r / 2), (r, -r / 3)], stroke)
        elif kind == "right":
            L([(-r / 3, -r), (r / 2, 0), (-r / 3, r)], stroke)
        elif kind == "left":
            L([(r / 3, -r), (-r / 2, 0), (r / 3, r)], stroke)
        elif kind == "check":
            L([(-r, 0), (-r / 4, r * 0.7), (r, -r * 0.8)], stroke)
        elif kind == "plus":
            L([(-r, 0), (r, 0)], stroke); L([(0, -r), (0, r)], stroke)
        elif kind == "warn":
            L([(0, -r), (r, r), (-r, r), (0, -r)], stroke); L([(0, -r / 3), (0, r / 3)], stroke)
        elif kind == "clock":
            d.ellipse([px(cx - r), px(cy - r), px(cx + r), px(cy + r)], outline=colour, width=max(1, px(stroke)))
            L([(0, 0), (0, -r * 0.6)], stroke); L([(0, 0), (r * 0.5, 0)], stroke)
        elif kind == "doc":
            self.rect(cx - r * 0.8, cy - r, r * 1.6, r * 2, outline=colour, r=1, width=stroke)
            L([(-r * 0.4, -r * 0.2), (r * 0.4, -r * 0.2)], stroke)
            L([(-r * 0.4, r * 0.35), (r * 0.4, r * 0.35)], stroke)
        elif kind == "grid":
            for dx in (-r * 0.55, r * 0.55):
                for dy in (-r * 0.55, r * 0.55):
                    self.rect(cx + dx - r * 0.3, cy + dy - r * 0.3, r * 0.6, r * 0.6, outline=colour, r=1, width=stroke)
        elif kind == "chart":
            L([(-r, r), (r, r)], stroke)
            for i, hgt in enumerate((0.6, 1.1, 0.8)):
                x0 = cx - r * 0.55 + i * r * 0.62
                self.rect(x0, cy + r - r * hgt, r * 0.34, r * hgt, fill=colour, r=1)
        elif kind == "layers":
            L([(-r, -r * 0.35), (0, -r * 0.9), (r, -r * 0.35), (0, r * 0.2), (-r, -r * 0.35)], stroke)
            L([(-r, r * 0.3), (0, r * 0.85), (r, r * 0.3)], stroke)
        elif kind == "search":
            d.ellipse([px(cx - r), px(cy - r), px(cx + r * 0.3), px(cy + r * 0.3)], outline=colour, width=max(1, px(stroke)))
            L([(cx and 0 + r * 0.25, r * 0.25), (r * 0.95, r * 0.95)], stroke)
        elif kind == "gear":
            d.ellipse([px(cx - r * 0.75), px(cy - r * 0.75), px(cx + r * 0.75), px(cy + r * 0.75)], outline=colour, width=max(1, px(stroke)))
            L([(0, 0), (0, -r)], stroke)
        elif kind == "arrow-down":
            L([(0, -r), (0, r)], stroke); L([(-r * 0.6, r * 0.35), (0, r), (r * 0.6, r * 0.35)], stroke)

    def bar(self, x, y, w, h, frac, fill, track=DIVIDER, r=None, over_frac=None):
        r = h / 2 if r is None else r
        self.rect(x, y, w, h, fill=track, r=r)
        seg = max(0.0, min(1.0, frac)) * w
        if seg > 0.6:
            self.rect(x, y, seg, h, fill=fill, r=r)

    def budget_bar(self, x, y, w, h, planned, logged, assigned=0.0, r=None, overrun=False):
        """Logged (brass) + this-line (brand) against the plan, with overrun marked."""
        r = h / 2 if r is None else r
        self.rect(x, y, w, h, fill=DIVIDER, r=r)
        if planned <= 0:
            return
        frac = min(1.0, logged / planned)
        if frac > 0:
            self.rect(x, y, max(0.8, w * frac), h, fill=ERROR_FG if overrun else BRASS, r=r)
        if assigned:
            start = min(1.0, logged / planned)
            more = min(1.0 - start, assigned / planned)
            if more > 0:
                self.rect(x + w * start, y, max(0.8, w * more), h, fill=PRIMARY if not overrun else ERROR_FG, r=r)

    def card(self, x, y, w, h, r=10, fill=PAPER, outline=DIVIDER):
        self.rect(x, y, w, h, fill=fill, outline=outline, r=r)

    def section(self, x, y, w, title, hint=None, action=None):
        self.text(x, y, title.upper(), "eyebrow", DISABLED, spacing=1.1)
        if hint:
            self.text(x, y + 13, hint, "micro", MUTED)
        if action:
            self.text(x + w, y + 1, action, "micro-b", PRIMARY, anchor="ra")

    def hline(self, x, y, w):
        self.line(x, y, x + w, y)

    def save(self, name):
        path = OUT / name
        self.img.resize((px(self.w) // S, px(self.h) // S), Image.LANCZOS).save(path)
        print("wrote", path)


# --------------------------------------------------------------------------- chrome
RAIL_ITEMS = [
    ("Command centre", "grid", True),
    ("Daily reports", "doc", False),
    ("Programme", "layers", False),
    ("Timeline & ledger", "chart", False),
    ("Documents", "doc", False),
    ("Well path", "chart", False),
    ("Analytics", "chart", False),
    ("Code library", "grid", False),
    ("Settings", "gear", False),
]


def shell(c: C, active="Command centre", title="", subtitle="", buttons=(), tabs=None, active_tab=None):
    """The operations console frame: ink rail, contextual bar, page heading."""
    RW = 214
    c.rect(0, 0, RW, c.h, fill=RAIL)
    # module mark
    c.rect(18, 16, 26, 26, fill=RAIL_ACTIVE, r=7)
    c.text(31, 29, "W", "h3", RAIL_TEXT, anchor="mm")
    c.text(52, 17, "WellSenseIQ", "h4", RAIL_TEXT)
    c.text(52, 32, "OPERATIONS", "eyebrow", RAIL_MUTED, spacing=1.2)
    y = 66
    c.text(18, y, "WELL · ACHARA-EAST-4PH · RIG-9", "eyebrow", RAIL_MUTED, spacing=0.8)
    y += 20
    for label, icon, on in RAIL_ITEMS:
        if on:
            c.rect(10, y - 6, RW - 20, 30, fill=RAIL_ACTIVE, r=7)
            c.rect(10, y - 6, 2.5, 30, fill="#8ACBD4", r=1)
        colour = RAIL_TEXT if on else RAIL_MUTED
        c.icon(icon, 28, y + 9, 5.4, colour, stroke=1.2)
        c.text(44, y + 9, label, "body-m", colour, anchor="lm")
        y += 34
    # rail footer: programme chip (only when the frame is tall enough)
    if c.h < 620:
        return _top_bar(c, RW, active, title, subtitle, buttons, tabs, active_tab)
    c.line(14, c.h - 92, RW - 14, c.h - 92, RAIL_LINE)
    c.text(18, c.h - 80, "BASELINE PROGRAMME", "eyebrow", RAIL_MUTED, spacing=0.8)
    c.text(18, c.h - 64, "v3 · active · 118 activities", "body-s", RAIL_TEXT)
    c.text(18, c.h - 48, "drilling · 104.000 planned days", "micro", RAIL_MUTED)
    return _top_bar(c, RW, active, title, subtitle, buttons, tabs, active_tab)


def _top_bar(c, RW, active, title, subtitle, buttons, tabs, active_tab):
    top = 0
    c.rect(RW, 0, c.w - RW, 46, fill=PAPER)
    c.line(RW, 46, c.w, 46, DIVIDER)
    c.text(RW + 20, 23, "Well Operations", "body-s", MUTED, anchor="lm")
    c.icon("right", RW + 112, 23, 3.4, DISABLED, stroke=1)
    c.text(RW + 124, 23, "ACHARA-EAST-4PH", "body-s", MUTED, anchor="lm")
    c.icon("right", RW + 226, 23, 3.4, DISABLED, stroke=1)
    c.text(RW + 238, 23, active, "body-m", TEXT, anchor="lm")
    # right side: day, avatar
    c.rect(c.w - 44, 11, 24, 24, fill=PRIMARY_SOFT, outline=PRIMARY_LINE, r=12)
    c.text(c.w - 32, 23.2, "AK", "micro-b", PRIMARY, anchor="mm")
    c.text(c.w - 56, 23, "16 Nov 2026", "body-s", MUTED, anchor="rm")

    y = 66
    if title:
        c.text(RW + 20, y, title, "h1", TEXT)
        y += 30
    if subtitle:
        c.text(RW + 20, y, subtitle, "body-s", MUTED)
        y += 22
    if buttons:
        bx = c.w - 20
        for label, primary in reversed(buttons):
            w = c.tw(label, "body-m") + 26
            bx -= w
            c.button(bx, 66, label, primary=primary)
            bx -= 8
    if tabs:
        ty = 128
        tx = RW + 20
        for label in tabs:
            tw = c.tw(label, "body-m")
            on = label == (active_tab or tabs[0])
            c.text(tx, ty, label, "body-m" if on else "body", TEXT if on else MUTED)
            if on:
                c.rect(tx, ty + 19, tw, 2, fill=PRIMARY, r=1)
            tx += tw + 24
        c.line(RW, ty + 21, c.w, ty + 21, DIVIDER)
    return RW


def kpi(c: C, x, y, w, h, label, value, unit="", delta=None, tone="neutral", note="", spark=None):
    c.card(x, y, w, h, r=10)
    c.text(x + 14, y + 12, label.upper(), "eyebrow", DISABLED, spacing=1.0)
    vw = c.tw(value, "kpi")
    c.text(x + 14, y + 30, value, "kpi", TONE[tone][0] if tone != "neutral" else TEXT)
    if unit:
        c.text(x + 14 + vw + 5, y + 45, unit, "body-s", MUTED)
    if delta:
        c.chip(x + 14, y + h - 26, delta, tone, h=16)
    if note:
        c.text(x + w - 14, y + h - 18, note, "micro", MUTED, anchor="ra")
    if spark:
        pts = [(x + w - 96 + i * 12, y + 40 - v * 22) for i, v in enumerate(spark)]
        c.d.line([(px(a), px(b)) for a, b in pts], fill=TONE[tone][0], width=px(1.4), joint="curve")


def rule_note(c: C, x, y, w, text, tone="info", title=None):
    fg, bg, bd = TONE[tone]
    h = 26 + (14 if title else 0)
    c.rect(x, y, w, h, fill=bg, outline=bd, r=7)
    c.rect(x, y + 6, 2.5, h - 12, fill=fg, r=1)
    tx = x + 12
    if title:
        c.text(tx, y + 7, title.upper(), "eyebrow", fg, spacing=0.9)
        c.text(tx, y + 21, text, "body-s", fg)
    else:
        c.text(tx, y + h / 2, text, "body-s", fg, anchor="lm")
    return h
