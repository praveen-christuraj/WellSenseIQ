"""Generate the review mock-ups for the Backdated Records module.

These are *wireframes*, not screenshots: they exist so the plan in
`docs/reviews/backdated-records-module-plan.md` can be reviewed before any code
is written. Colours are the committed light-mode tokens from
`frontend/src/designSystem.ts`; type is the bundled Inter + IBM Plex Mono used
by the previous console figures.

Run from the repository root:

    python3 docs/reviews/backdated-records-figures/_generate_mockups.py

Requires Pillow (`pip install pillow`). Output: PNG next to this file.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent
FONT_DIR = Path(__file__).resolve().parents[1] / "well-operations-console-figures" / "fonts"
S = 2  # supersample factor; final images are 1/S of the drawing canvas

# ---------------------------------------------------------------------------
# Tokens (light theme, frontend/src/designSystem.ts)
# ---------------------------------------------------------------------------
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
BRASS = "#A9782B"
BRASS_SOFT = "#F3E7CE"
SUCCESS_FG, SUCCESS_BG, SUCCESS_BD = "#1B5E3F", "#E8F3EC", "#C4DFCF"
WARNING_FG, WARNING_BG, WARNING_BD = "#76500E", "#FAF3E4", "#EAD7B1"
ERROR_FG, ERROR_BG, ERROR_BD = "#94261F", "#FBECEB", "#F0CBC7"
INFO_FG, INFO_BG, INFO_BD = "#10454F", "#E7F1F3", "#C2DBDF"
NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD = "#45585F", "#EEF3F4", "#DDE6E8"


def _font(file: str, size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / file), int(round(size * S)))


F = {
    "title": _font("Inter-SemiBold-600.ttf", 16.5),
    "stat": _font("Inter-Bold-700.ttf", 15.5),
    "h": _font("Inter-SemiBold-600.ttf", 11.5),
    "b": _font("Inter-Regular-400.ttf", 10.3),
    "bs": _font("Inter-SemiBold-600.ttf", 10.3),
    "sub": _font("Inter-Regular-400.ttf", 10.4),
    "s": _font("Inter-Regular-400.ttf", 9.5),
    "xs": _font("Inter-Regular-400.ttf", 8.6),
    "xbs": _font("Inter-SemiBold-600.ttf", 8.6),
    "mono": _font("PlexMono-Regular.ttf", 9.0),
    "monob": _font("PlexMono-SemiBold.ttf", 9.0),
    "kpi": _font("Inter-Bold-700.ttf", 18),
}


def px(v: float) -> int:
    return int(round(v * S))


class Canvas:
    def __init__(self, w: float, h: float):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (px(w), px(h)), CANVAS)
        self.d = ImageDraw.Draw(self.img)

    def rect(self, x, y, w, h, fill=None, outline=None, r=0, width=1):
        box = [px(x), px(y), px(x + w), px(y + h)]
        if r:
            self.d.rounded_rectangle(box, radius=px(r), fill=fill, outline=outline, width=px(width))
        else:
            self.d.rectangle(box, fill=fill, outline=outline, width=px(width))

    def line(self, x1, y1, x2, y2, fill=DIVIDER, width=1):
        self.d.line([px(x1), px(y1), px(x2), px(y2)], fill=fill, width=px(width))

    def text(self, x, y, s, f="b", fill=TEXT, anchor="la"):
        self.d.text((px(x), px(y)), s, font=F[f], fill=fill, anchor=anchor)

    def tw(self, s, f="b"):
        return self.d.textlength(s, font=F[f]) / S

    def text_fit(self, x, y, s, maxw, f="b", fill=TEXT, anchor="la"):
        """Draw s truncated with an ellipsis so it fits maxw pixels."""
        if self.tw(s, f) <= maxw:
            self.text(x, y, s, f, fill, anchor)
            return
        while s and self.tw(s + "…", f) > maxw:
            s = s[:-1]
        self.text(x, y, s + "…", f, fill, anchor)

    def chip(self, x, y, label, fg=NEUTRAL_FG, bg=NEUTRAL_BG, bd=NEUTRAL_BD, f="xbs", padx=7, h=18):
        w = self.tw(label, f) + padx * 2
        self.rect(x, y, w, h, fill=bg, outline=bd, r=9)
        self.text(x + w / 2, y + h / 2 + 0.3, label, f, fg, anchor="mm")
        return w

    def button(self, x, y, label, primary=False, w=None, h=26, f="bs", outline=DIVIDER_STRONG):
        w = w or self.tw(label, f) + 26
        if primary:
            self.rect(x, y, w, h, fill=PRIMARY, r=6)
            self.text(x + w / 2, y + h / 2 + 0.3, label, f, "#FFFFFF", anchor="mm")
        else:
            self.rect(x, y, w, h, fill=PAPER, outline=outline, r=6)
            self.text(x + w / 2, y + h / 2 + 0.3, label, f, TEXT, anchor="mm")
        return w

    def card(self, x, y, w, h, fill=PAPER, r=10, outline=DIVIDER):
        self.rect(x, y, w, h, fill=fill, outline=outline, r=r)

    def save(self, name):
        path = OUT / name
        self.img.resize((px(self.w) // S, px(self.h) // S), Image.LANCZOS).save(path)
        print("wrote", path)


# ---------------------------------------------------------------------------
# Drawn glyphs — Inter has no ▾ → ● ○ ⋯ ✓ ✗ 🔗 ⠿, so every one of these is
# painted as shapes instead of text (a missing glyph renders as a tofu bar).
# ---------------------------------------------------------------------------
def check(c: Canvas, x, y, size=9, colour=TEXT, width=1.6):
    """A tick whose bounding box starts at (x, y)."""
    s = size
    c.d.line(
        [px(x), px(y + s * 0.55), px(x + s * 0.38), px(y + s * 0.9), px(x + s), px(y + s * 0.12)],
        fill=colour, width=px(width), joint="curve",
    )


def cross(c: Canvas, x, y, size=9, colour=TEXT, width=1.6):
    c.d.line([px(x), px(y), px(x + size), px(y + size)], fill=colour, width=px(width))
    c.d.line([px(x + size), px(y), px(x), px(y + size)], fill=colour, width=px(width))


def caret_down(c: Canvas, x, y, w=7, colour=MUTED):
    c.d.polygon([(px(x), px(y)), (px(x + w), px(y)), (px(x + w / 2), px(y + w * 0.62))], fill=colour)


def caret_right(c: Canvas, x, y, w=7, colour=MUTED):
    c.d.polygon([(px(x), px(y)), (px(x), px(y + w)), (px(x + w * 0.62), px(y + w / 2))], fill=colour)


def arrow_right(c: Canvas, x, y, length=16, colour=PRIMARY, width=1.6):
    c.d.line([px(x), px(y), px(x + length - 5), px(y)], fill=colour, width=px(width))
    c.d.line([px(x + length - 9), px(y - 4), px(x + length - 1), px(y)], fill=colour, width=px(width))
    c.d.line([px(x + length - 9), px(y + 4), px(x + length - 1), px(y)], fill=colour, width=px(width))


def kebab(c: Canvas, x, y, colour=PRIMARY):
    """Three horizontal dots, centred on y."""
    for i in range(3):
        c.d.ellipse([px(x + i * 6), px(y - 1.6), px(x + i * 6 + 3.2), px(y + 1.6)], fill=colour)


def handle(c: Canvas, x, y, colour=DISABLED):
    """A six-dot drag handle centred on (x, y)."""
    for col in range(2):
        for row in range(3):
            hx, hy = x + col * 5.5, y - 6.5 + row * 5.5
            c.d.ellipse([px(hx), px(hy), px(hx + 2.6), px(hy + 2.6)], fill=colour)


def link_icon(c: Canvas, x, y, colour=PRIMARY):
    """Two overlapping ring outlines — a chain link, centred on (x, y)."""
    r = 3.4
    for cx_ in (x + 3.2, x + 9.6):
        c.d.ellipse([px(cx_ - r), px(y - r), px(cx_ + r), px(y + r)], outline=colour, width=px(1.3))


# ---------------------------------------------------------------------------
# Shared chrome
# ---------------------------------------------------------------------------
def header_band(c: Canvas, title, subtitle, right_buttons, width, y=0):
    c.rect(0, y, width, 62, fill=PAPER)
    c.line(0, y + 62, width, y + 62, DIVIDER)
    c.text(20, y + 13, title, "title")
    c.text(20, y + 38, subtitle, "sub", MUTED)
    x = width - 20
    for label, primary in reversed(right_buttons):
        if label == "⋯":  # a kebab-only button
            w = 34
            x -= w
            c.rect(x, y + 17, w, 26, fill=PAPER, outline=DIVIDER_STRONG, r=6)
            kebab(c, x + 10, y + 30, PRIMARY)
            x -= 8
            continue
        caret = label.endswith(" ▾")
        if caret:
            label = label[:-2]
        w = c.tw(label, "bs") + 26 + (13 if caret else 0)
        x -= w
        c.button(x, y + 17, label, primary=primary, w=w)
        if caret:
            caret_down(c, x + w - 15, y + 27, 6, "#FFFFFF" if primary else MUTED)
        x -= 8


def steps(c: Canvas, x, y, labels, active=0):
    cursor = x
    for i, label in enumerate(labels):
        done = i < active
        n = str(i + 1)
        r = 9
        if done:
            c.rect(cursor, y, 18, 18, fill=SUCCESS_FG, r=r)
            check(c, cursor + 4.5, y + 4.5, 9, "#FFFFFF", 1.8)
        elif i == active:
            c.rect(cursor, y, 18, 18, fill=PRIMARY, r=r)
            c.text(cursor + 9, y + 9.3, n, "xbs", "#FFFFFF", anchor="mm")
        else:
            c.rect(cursor, y, 18, 18, fill=PAPER, outline=DIVIDER_STRONG, r=r)
            c.text(cursor + 9, y + 9.3, n, "xbs", DISABLED, anchor="mm")
        c.text(cursor + 24, y + 9.3, label, "bs" if i == active else "s", TEXT if i <= active else MUTED, anchor="lm")
        cursor += 24 + c.tw(label, "bs" if i == active else "s") + 18
        if i < len(labels) - 1:
            c.line(cursor - 14, y + 9, cursor - 4, y + 9, DIVIDER_STRONG)
            cursor -= 4
    return cursor


def table_header(c: Canvas, x, y, cols, w, fill="#F6F8F8"):
    """cols = [(label, width, align)] where align in l/r."""
    c.rect(x, y, w, 26, fill=fill)
    c.line(x, y, x + w, y, DIVIDER)
    c.line(x, y + 26, x + w, y + 26, DIVIDER)
    cx = x + 8
    for label, cw, align in cols:
        if align == "r":
            c.text(cx + cw - 8, y + 13, label, "xbs", MUTED, anchor="rm")
        else:
            c.text(cx, y + 13, label, "xbs", MUTED, anchor="lm")
        cx += cw
    return y + 26


def nav_strip(c: Canvas, active_label: str, items: list[tuple[str, list[str]]]):
    """A compact left navigation to show where the module sits."""
    w = 216
    c.rect(0, 0, w, c.h, fill="#0D1B22")
    c.text(16, 16, "WellSenseIQ", "h", "#FFFFFF")
    c.text(16, 34, "my-company", "xs", "#8FA6AE")
    y = 58
    for module, subitems in items:
        is_active = module == active_label
        if is_active:
            c.rect(8, y, w - 16, 22 + 20 * len(subitems), fill="#15515B", r=8)
        c.text(18, y + 11, module, "xbs" if is_active else "s", "#FFFFFF" if is_active else "#A9BEC6", anchor="lm")
        y += 24
        if is_active:
            for sub in subitems:
                sub_active = sub == subitems[0] and False
                c.text(30, y + 9, sub, "s", "#DCE9EC", anchor="lm")
                y += 19
            y += 3
        else:
            y += 4
    return w


# ===========================================================================
# Figure 1 — module landing (navigation + dataset library)
# ===========================================================================
def figure_overview():
    W, H = 1480, 620
    c = Canvas(W, H)
    c.rect(0, 0, W, H, fill=CANVAS)
    nav = nav_strip(c, "Backdated records", [
        ("Master data", []),
        ("Rigs & wells", []),
        ("AFE & cost", []),
        ("Daily cost", []),
        ("Backdated records", ["Overview", "Datasets", "Import history", "Deleted entries"]),
        ("Well operations", []),
        ("Reports", []),
        ("Workspace", []),
    ])
    x0 = nav
    main_w = W - nav

    c.rect(x0, 0, main_w, 62, fill=PAPER)
    c.line(x0, 62, W, 62, DIVIDER)
    c.text(x0 + 20, 13, "Backdated records", "title")
    c.text(x0 + 20, 38, "Named custom tables for rigs, blocks, wells, days, costs and NPT/UPA history — upload once, report forever.", "sub", MUTED)
    x = W - 20
    for label, primary in reversed([("Templates", False), ("Import", False), ("+ New dataset", True)]):
        w = c.tw(label, "bs") + 26
        x -= w
        c.button(x, 17, label, primary=primary)
        x -= 8

    # KPI strip
    ky = 76
    kpis = [
        ("Datasets", "6", "2 drafts · 1 archived"),
        ("Rows stored", "48,213", "across 4 active datasets"),
        ("Linked entities", "214", "38 wells · 12 rigs · 6 blocks"),
        ("Last import", "2 Dec 2026", "WellSummary.xlsx · 4,798 rows"),
        ("Storage", "12.4 MB", "of 250 MB workspace cap"),
    ]
    kw = (main_w - 40 - 4 * 12) / 5
    for i, (label, value, sub) in enumerate(kpis):
        kx = x0 + 20 + i * (kw + 12)
        c.card(kx, ky, kw, 74)
        c.text(kx + 14, ky + 14, label.upper(), "xbs", DISABLED)
        c.text(kx + 14, ky + 32, value, "kpi", TEXT)
        c.text_fit(kx + 14, ky + 56, sub, kw - 28, "xs", MUTED)

    # toolbar
    ty = ky + 90
    c.text(x0 + 20, ty + 8, "ALL DATASETS", "xbs", DISABLED)
    sx = x0 + 140
    c.rect(sx, ty, 300, 28, fill=PAPER, outline=DIVIDER_STRONG, r=6)
    c.text(sx + 10, ty + 14, "Search datasets…", "s", MUTED, anchor="lm")
    w1 = c.chip(sx + 312, ty + 5, "Status: all", padx=16, h=19)
    caret_down(c, sx + 312 + w1 - 13, ty + 11, 6, MUTED)
    w2 = c.chip(sx + 312 + w1 + 8, ty + 5, "Owner: everyone", padx=16, h=19)
    caret_down(c, sx + 312 + w1 + 8 + w2 - 13, ty + 11, 6, MUTED)
    x = W - 20
    for label in ["Export list", "Columns"]:
        w = c.tw(label, "bs") + 34
        x -= w
        c.button(x, ty + 1, label, h=26, w=w)
        if label == "Columns":
            caret_down(c, x + w - 14, ty + 10, 6, MUTED)
        x -= 8

    # datasets table
    gy = ty + 40
    cols = [
        ("Dataset", 330, "l"), ("Columns", 74, "r"), ("Rows", 88, "r"),
        ("Linked", 150, "l"), ("Status", 96, "l"), ("Last import", 230, "l"),
        ("Updated", 96, "l"), ("", 36, "l"),
    ]
    tw_ = sum(w for _, w, _ in cols)
    table_header(c, x0 + 20, gy, cols, tw_)
    rows = [
        ("Well Summary 2015–2024", "16", "48,213", "38 wells", ("Active", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD), "2 Dec 2026 · WellSummary.xlsx", "2 Dec", True),
        ("NPT & UPA history 2018–2024", "11", "9,402", "21 wells", ("Active", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD), "28 Nov 2026 · NPT_UPA.xlsx", "28 Nov", False),
        ("Rig availability history", "9", "6,110", "12 rigs", ("Active", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD), "14 Nov 2026 · rigs.csv", "14 Nov", False),
        ("Well cost actuals (legacy ERP)", "22", "14,870", "51 wells", ("Active", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD), "2 Nov 2026 · erp_costs.xlsx", "2 Nov", False),
        ("Block & concession register", "8", "412", "6 blocks", ("Draft", INFO_FG, INFO_BG, INFO_BD), "—", "29 Nov", False),
        ("Consumables usage history", "10", "3,205", "—", ("Archived", NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD), "18 Sep 2026 · cons.xlsx", "1 Oct", False),
    ]
    # fix typo-safe status tuple (defensive: normalise 4-tuples)
    y = gy + 26
    row_h = 42
    for idx, (name, colsn, rowsn, linked, status, last_import, updated, selected) in enumerate(rows):
        c.rect(x0 + 20, y, tw_, row_h, fill=SELECTED if selected else (PAPER if idx % 2 == 0 else "#FBFCFC"))
        if selected:
            c.rect(x0 + 20, y, 3, row_h, fill=PRIMARY)
        c.line(x0 + 20, y + row_h, x0 + 20 + tw_, y + row_h, DIVIDER)
        cx = x0 + 28
        c.text(cx, y + row_h / 2, name, "bs" if selected else "b", TEXT, anchor="lm")
        cx += cols[0][1]
        c.text(cx + cols[1][1] - 8, y + row_h / 2, colsn, "mono", TEXT, anchor="rm"); cx += cols[1][1]
        c.text(cx + cols[2][1] - 8, y + row_h / 2, rowsn, "mono", TEXT, anchor="rm"); cx += cols[2][1]
        if linked != "—":
            c.chip(cx, y + 12, linked, PRIMARY, PRIMARY_SOFT, INFO_BD, h=18)
        else:
            c.text(cx, y + row_h / 2, "—", "s", DISABLED, anchor="lm")
        cx += cols[3][1]
        label, fg, bg, bd = status
        c.chip(cx, y + 12, label, fg, bg, bd, h=18)
        cx += cols[4][1]
        c.text_fit(cx, y + row_h / 2, last_import, cols[5][1] - 12, "s", TEXT)
        cx += cols[5][1]
        c.text(cx, y + row_h / 2, updated, "s", MUTED, anchor="lm")
        cx += cols[6][1]
        kebab(c, cx + 10, y + row_h / 2, PRIMARY)
        y += row_h

    # pagination
    c.rect(x0 + 20, y, tw_, 36, fill=PAPER)
    c.line(x0 + 20, y + 36, x0 + 20 + tw_, y + 36, DIVIDER)
    c.text(x0 + 32, y + 18, "6 datasets · 81,712 rows in total", "s", MUTED, anchor="lm")
    pxs = x0 + 20 + tw_ - 210
    c.chip(pxs, y + 9, "25 / page", h=19)
    c.text(pxs + 90, y + 18, "‹  1  ›", "bs", PRIMARY, anchor="lm")

    # footnote
    fy = y + 56
    c.line(x0 + 20, fy, W - 20, fy, DIVIDER)
    c.text(x0 + 20, fy + 14, "WHERE HISTORY LIVES", "xbs", DISABLED)
    c.text(x0 + 180, fy + 14, "Backdated rows never appear in Rigs & wells, AFE or Daily cost registers — they are their own tables,", "s", MUTED)
    c.text(x0 + 180, fy + 32, "visible here and inside the Report Builder. Wells are matched, never created, for history.", "s", MUTED)

    c.save("01-overview.png")


# ===========================================================================
# Figure 2 — the dataset designer (custom table + columns)
# ===========================================================================
def figure_designer():
    W, H = 1480, 880
    c = Canvas(W, H)
    c.rect(0, 0, W, H, fill=CANVAS)
    header_band(
        c,
        "New dataset · Well Summary 2015–2024",
        "A named custom table: you choose the columns, their types and their links. Starter template applied — edit anything.",
        [("Cancel", False), ("Save draft", False), ("Create dataset", True)],
        W,
    )
    steps(c, 20, 76, ["Details", "Columns", "Links & keys", "Review"], active=1)

    # left: details card
    lx, ly, lw = 20, 118, 300
    c.card(lx, ly, lw, H - ly - 20)
    c.text(lx + 16, ly + 16, "DATASET DETAILS", "xbs", DISABLED)
    c.text(lx + 16, ly + 38, "Name", "xs", MUTED)
    c.rect(lx + 16, ly + 50, lw - 32, 28, fill=PAPER, outline=PRIMARY, r=6)
    c.text(lx + 26, ly + 64, "Well Summary 2015–2024", "s", TEXT, anchor="lm")
    c.text(lx + 16, ly + 88, "Description", "xs", MUTED)
    c.rect(lx + 16, ly + 100, lw - 32, 54, fill=PAPER, outline=DIVIDER_STRONG, r=6)
    c.text_fit(lx + 26, ly + 110, "Planned vs actual days & costs for", lw - 52, "s", TEXT)
    c.text_fit(lx + 26, ly + 126, "wells drilled 2015–2024, from the", lw - 52, "s", TEXT)
    c.text_fit(lx + 26, ly + 142, "legacy well-summary workbook.", lw - 52, "s", TEXT)
    c.text(lx + 16, ly + 170, "Starter template", "xs", MUTED)
    c.rect(lx + 16, ly + 182, lw - 32, 28, fill=PAPER, outline=DIVIDER_STRONG, r=6)
    c.text(lx + 26, ly + 196, "Well summary (planned vs actual)", "s", TEXT, anchor="lm")
    caret_down(c, lx + lw - 34, ly + 193, 6, MUTED)
    c.text(lx + 16, ly + 224, "Owner", "xs", MUTED)
    c.rect(lx + 16, ly + 236, lw - 32, 28, fill=PAPER, outline=DIVIDER_STRONG, r=6)
    c.text(lx + 26, ly + 250, "Everyone with custom-data:read", "s", TEXT, anchor="lm")
    caret_down(c, lx + lw - 34, ly + 247, 6, MUTED)

    c.line(lx + 16, ly + 282, lx + lw - 16, ly + 282, DIVIDER)
    c.text(lx + 16, ly + 298, "SCHEMA RULES", "xbs", DISABLED)
    rules = [
        "Keys and types lock after the first import.",
        "Labels, order and visibility stay editable.",
        "New columns can be added any time — old",
        "rows simply show them blank.",
        "Two-step delete, full audit, tenant-scoped.",
    ]
    ry = ly + 318
    for r in rules:
        c.text(lx + 16, ry, "•", "s", PRIMARY)
        c.text_fit(lx + 28, ry, r, lw - 46, "s", MUTED)
        ry += 18

    # starter-template callout
    c.rect(lx + 16, ry + 10, lw - 32, 76, fill=BRASS_SOFT, outline=WARNING_BD, r=8)
    c.text(lx + 28, ry + 24, "TEMPLATE PRE-FILLS 16 COLUMNS", "xbs", BRASS)
    c.text_fit(lx + 28, ry + 42, "rig · block · well · spud · planned /", lw - 56, "s", TEXT)
    c.text_fit(lx + 28, ry + 58, "actual days · services + consumables +", lw - 56, "s", TEXT)
    c.text_fit(lx + 28, ry + 74, "tangibles costs · NPT · UPA · currency.", lw - 56, "s", TEXT)

    # main: column builder
    mx = lx + lw + 16
    mw = W - mx - 20
    c.card(mx, ly, mw, H - ly - 20)
    c.text(mx + 16, ly + 16, "COLUMNS · 16", "xbs", DISABLED)
    c.text(mx + 16, ly + 34, "Drag to reorder. “Link” turns a text column into an optional match against live master data.", "s", MUTED)
    bx = mx + 16
    by = ly + 54
    bcols = [("", 26, "l"), ("Key", 178, "l"), ("Label", 210, "l"), ("Type", 118, "l"),
             ("Options / format", 150, "l"), ("Req", 44, "l"), ("Visible", 60, "l"), ("Link", 168, "l"), ("", 30, "l")]
    bw = sum(w for _, w, _ in bcols)
    table_header(c, bx, by, bcols, bw)
    cols_rows = [
        ("rig_name", "Rig", "Text", "", True, True, ""),
        ("block_name", "Block", "Text", "", True, True, ""),
        ("well_name", "Well", "Text", "", True, True, "links to Wells"),
        ("spud_date", "Spud date", "Date", "DD/MM/YYYY", True, True, ""),
        ("planned_days", "Planned days", "Number", "2 decimals", True, True, ""),
        ("actual_days", "Actual days", "Number", "2 decimals", True, True, ""),
        ("planned_cost_services", "Planned · services", "Number", "2 dp · USD", True, True, ""),
        ("planned_cost_consumables", "Planned · consumables", "Number", "2 dp · USD", False, True, ""),
        ("planned_cost_tangibles", "Planned · tangibles", "Number", "2 dp · USD", False, True, ""),
        ("actual_cost_total", "Actual cost total", "Number", "2 dp · USD", True, True, ""),
        ("npt_days", "NPT days", "Number", "2 decimals", False, True, ""),
        ("npt_cost_usd", "NPT cost", "Number", "2 dp · USD", False, True, ""),
        ("upa_days", "UPA days", "Number", "2 decimals", False, True, ""),
        ("upa_cost_usd", "UPA cost", "Number", "2 dp · USD", False, True, ""),
        ("currency", "Currency", "Select", "USD · NGN", False, True, ""),
        ("remarks", "Remarks", "Text", "free text", False, False, ""),
    ]
    y = by + 26
    row_h = 27
    for idx, (key, label, typ, opts, req, vis, link) in enumerate(cols_rows):
        c.rect(bx, y, bw, row_h, fill=PAPER if idx % 2 == 0 else "#FBFCFC")
        c.line(bx, y + row_h, bx + bw, y + row_h, DIVIDER)
        cx = bx + 8
        handle(c, cx + 2, y + row_h / 2, DISABLED); cx += bcols[0][1]
        c.text(cx, y + row_h / 2, key, "mono", TEXT, anchor="lm"); cx += bcols[1][1]
        c.text(cx, y + row_h / 2, label, "s", TEXT, anchor="lm"); cx += bcols[2][1]
        tone = {"Number": (INFO_FG, INFO_BG, INFO_BD), "Date": (BRASS, BRASS_SOFT, WARNING_BD),
                "Select": (NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD)}.get(typ, (NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD))
        c.chip(cx, y + 4.5, typ, *tone, h=18); cx += bcols[3][1]
        c.text(cx, y + row_h / 2, opts, "xs", MUTED, anchor="lm"); cx += bcols[4][1]
        # required / visible — drawn dots, because ● ○ are not in Inter
        mid = y + row_h / 2
        if req:
            c.d.ellipse([px(cx + 10), px(mid - 4), px(cx + 18), px(mid + 4)], fill=PRIMARY)
        else:
            c.d.ellipse([px(cx + 10), px(mid - 4), px(cx + 18), px(mid + 4)], outline=DIVIDER_STRONG, width=px(1.4))
        cx += bcols[5][1]
        if vis:
            c.d.ellipse([px(cx + 14), px(mid - 4), px(cx + 22), px(mid + 4)], fill=PRIMARY)
        else:
            c.d.ellipse([px(cx + 14), px(mid - 4), px(cx + 22), px(mid + 4)], outline=DIVIDER_STRONG, width=px(1.4))
        cx += bcols[6][1]
        if link:
            lw_ = c.chip(cx, y + 4.5, link, PRIMARY, PRIMARY_SOFT, INFO_BD, h=18)
            link_icon(c, cx + lw_ + 7, y + 13.5, PRIMARY)
        else:
            c.text(cx, y + row_h / 2, "—", "s", DISABLED, anchor="lm")
        cx += bcols[7][1]
        kebab(c, cx + 8, y + row_h / 2, PRIMARY)
        y += row_h

    # add column + footer
    c.rect(bx, y + 6, bw, 30, fill=HOVER, outline=DIVIDER, r=6)
    c.text(bx + 14, y + 21, "+  Add column", "bs", PRIMARY, anchor="lm")
    c.text(bx + 140, y + 21, "Text · Number · Date · DateTime · Boolean · Select — types are validated on every import and edit.", "xs", MUTED, anchor="lm")
    c.line(bx, H - 76, bx + bw, H - 76, DIVIDER)
    c.text(bx, H - 62, "KEY & TYPE LOCK", "xbs", DISABLED)
    c.text_fit(bx + 130, H - 62, "After the first import the keys and types above are frozen so uploaded data can never be reinterpreted. Labels and order remain editable.", bw - 130, "s", MUTED)

    c.save("02-designer.png")


# ===========================================================================
# Figure 3 — import: mapping + validation preview
# ===========================================================================
def figure_import():
    W, H = 1480, 800
    c = Canvas(W, H)
    c.rect(0, 0, W, H, fill=CANVAS)
    header_band(
        c,
        "Import · Well Summary 2015–2024",
        "WellSummary_2015-2024.xlsx · 4,812 rows · 18 columns · 1.9 MB · parsed in 1.2 s",
        [("Cancel", False), ("Import 4,798 rows", True)],
        W,
    )
    steps(c, 20, 76, ["File", "Map columns", "Validate", "Commit"], active=1)

    # mapping panel (left)
    mx, my, mw = 20, 118, 760
    c.card(mx, my, mw, 448)
    c.text(mx + 16, my + 16, "MAP FILE HEADERS → DATASET COLUMNS", "xbs", DISABLED)
    c.text(mx + 16, my + 34, "Auto-matched by name and alias. Change any arrow before validating.", "s", MUTED)
    mcols = [("File header", 300, "l"), ("", 40, "l"), ("Dataset column", 250, "l"), ("Status", 130, "l")]
    ty = table_header(c, mx + 16, my + 54, mcols, sum(w for _, w, _ in mcols))
    maps = [
        ("Rig", "rig_name", "auto", False),
        ("Block / OML", "block_name", "auto", False),
        ("Well Name", "well_name", "auto · link", True),
        ("SPUD DATE", "spud_date", "auto", False),
        ("Planned Days", "planned_days", "auto", False),
        ("Actual Days", "actual_days", "auto", False),
        ("NPT Cost ($)", "npt_cost_usd", "auto", False),
        ("UPA Days", "upa_days", "auto", False),
        ("Legacy Ref (sheet2)", "— ignore —", "unmapped", False),
    ]
    y = ty
    row_h = 30
    for idx, (src, dst, status, linked) in enumerate(maps):
        c.rect(mx + 16, y, sum(w for _, w, _ in mcols), row_h, fill=PAPER if idx % 2 == 0 else "#FBFCFC")
        c.line(mx + 16, y + row_h, mx + 16 + sum(w for _, w, _ in mcols), y + row_h, DIVIDER)
        c.text(mx + 26, y + row_h / 2, src, "s", TEXT, anchor="lm")
        if status != "unmapped":
            arrow_right(c, mx + 336, y + row_h / 2, 16, PRIMARY)
        else:
            c.text(mx + 340, y + row_h / 2, "–", "bs", DISABLED, anchor="lm")
        if dst.startswith("—"):
            c.text(mx + 380, y + row_h / 2, dst, "s", DISABLED, anchor="lm")
        else:
            c.rect(mx + 380, y + 5, 250, 20, fill=PAPER, outline=DIVIDER_STRONG, r=5)
            c.text(mx + 390, y + 15.5, dst, "mono", TEXT, anchor="lm")
        if status == "unmapped":
            c.chip(mx + 646, y + 6, "ignored", NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD, h=18)
        else:
            label = "auto · link" if linked else "auto"
            wch = c.chip(mx + 646, y + 6, label, SUCCESS_FG, SUCCESS_BG, SUCCESS_BD, h=18)
            check(c, mx + 646 + wch + 3, y + 10, 8, SUCCESS_FG, 1.6)
        y += row_h
    c.rect(mx + 16, y + 8, sum(w for _, w, _ in mcols), 30, fill=HOVER, outline=DIVIDER, r=6)
    c.text(mx + 30, y + 23, "+  Map another header", "bs", PRIMARY, anchor="lm")
    c.text(mx + 210, y + 23, "9 of 18 headers mapped · 9 already match a dataset column", "xs", MUTED, anchor="lm")

    # validation summary (right top)
    vx, vy, vw = mx + mw + 16, 118, W - (mx + mw + 16) - 20
    c.card(vx, vy, vw, 208)
    c.text(vx + 16, vy + 16, "VALIDATION · 4,812 ROWS READ", "xbs", DISABLED)
    stats = [("4,798", "valid", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD),
             ("14", "with errors", ERROR_FG, ERROR_BG, ERROR_BD),
             ("0", "duplicates", NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD)]
    sw = (vw - 32 - 16) / 3
    for i, (n, label, fg, bg, bd) in enumerate(stats):
        sx = vx + 16 + i * (sw + 8)
        c.rect(sx, vy + 38, sw, 54, fill=bg, outline=bd, r=8)
        c.text(sx + sw / 2, vy + 58, n, "kpi", fg, anchor="mm")
        c.text(sx + sw / 2, vy + 80, label, "xs", fg, anchor="mm")
    c.text(vx + 16, vy + 108, "IF ROWS HAVE ERRORS", "xbs", DISABLED)
    c.rect(vx + 16, vy + 126, 14, 14, fill=PAPER, outline=PRIMARY, r=7)
    c.rect(vx + 19.5, vy + 129.5, 7, 7, fill=PRIMARY, r=4)
    c.text(vx + 38, vy + 133, "Import valid rows, report the skipped ones", "s", TEXT, anchor="lm")
    c.rect(vx + 16, vy + 152, 14, 14, fill=PAPER, outline=DIVIDER_STRONG, r=7)
    c.text(vx + 38, vy + 159, "Block until the file is fixed", "s", MUTED, anchor="lm")
    c.text(vx + 16, vy + 182, "Skipped rows are written to the batch log, downloadable as CSV.", "xs", MUTED)

    # error preview (right bottom)
    ey = vy + 224
    c.card(vx, ey, vw, 214)
    c.text(vx + 16, ey + 16, "ROWS WITH ERRORS · 14", "xbs", DISABLED)
    ecols = [("Row", 44, "l"), ("Cell", 130, "l"), ("Value", 110, "l"), ("Problem", 240, "l")]
    ty2 = table_header(c, vx + 16, ey + 36, ecols, sum(w for _, w, _ in ecols))
    errs = [
        ("12", "planned_days", "N/A", "Not a number"),
        ("87", "spud_date", "31/02/2019", "Not a date"),
        ("204", "well_name", "(blank)", "Required"),
        ("611", "npt_cost_usd", "1,2O0.00", "Not a number (letter O)"),
    ]
    y = ty2
    for idx, (row_no, cell, value, problem) in enumerate(errs):
        c.rect(vx + 16, y, sum(w for _, w, _ in ecols), 30, fill=PAPER if idx % 2 == 0 else "#FBFCFC")
        c.line(vx + 16, y + 30, vx + 16 + sum(w for _, w, _ in ecols), y + 30, DIVIDER)
        c.text(vx + 26, y + 15, row_no, "mono", MUTED, anchor="lm")
        c.text(vx + 70, y + 15, cell, "mono", TEXT, anchor="lm")
        c.rect(vx + 200, y + 5, 104, 20, fill=ERROR_BG, outline=ERROR_BD, r=4)
        c.text(vx + 208, y + 15.5, value, "mono", ERROR_FG, anchor="lm")
        c.text(vx + 314, y + 15, problem, "s", ERROR_FG, anchor="lm")
        y += 30
    c.text(vx + 16, y + 14, "Download all 14 error rows as CSV — fix them in Excel and re-import just those.", "xs", MUTED)

    # footnote band
    fy = 590
    c.line(20, fy, W - 20, fy, DIVIDER)
    c.text(20, fy + 16, "WHAT THE COMMIT DOES", "xbs", DISABLED)
    c.text(200, fy + 16, "One transaction writes a batch record (file, hash, mapping, counts), then the rows — append, replace,", "s", MUTED)
    c.text(200, fy + 34, "update-by-key or upsert. The batch can be reviewed later under Import history; nothing is written twice.", "s", MUTED)

    # batch modes card
    by = fy + 62
    c.card(20, by, W - 40, 132)
    c.text(36, by + 16, "IMPORT MODES", "xbs", DISABLED)
    modes = [
        ("Append", "add rows to the dataset", "default for new history"),
        ("Update by key", "match on your key column, update matched rows", "re-import corrections"),
        ("Upsert", "update matched, append new", "rolling refresh"),
        ("Replace all", "clear the dataset, then load the file", "two-step confirmed"),
    ]
    mw2 = (W - 72 - 24) / 4
    for i, (name, what, when) in enumerate(modes):
        bx = 36 + i * (mw2 + 8)
        c.rect(bx, by + 38, mw2, 76, fill=HOVER, outline=DIVIDER, r=8)
        c.text(bx + 14, by + 54, name, "bs", TEXT)
        c.text_fit(bx + 14, by + 72, what, mw2 - 28, "xs", MUTED)
        c.text_fit(bx + 14, by + 94, when, mw2 - 28, "xs", PRIMARY)

    c.save("03-import.png")


# ===========================================================================
# Figure 4 — the data grid: filters, search, pagination, drill-through rail
# ===========================================================================
def figure_grid():
    W, H = 1560, 900
    c = Canvas(W, H)
    c.rect(0, 0, W, H, fill=CANVAS)
    header_band(
        c,
        "Well Summary 2015–2024",
        "48,213 rows · schema v2 · Active · key column: well_name + spud_date · last import 2 Dec 2026",
        [("Edit schema", False), ("Import more", False), ("Export ▾", False), ("⋯", False)],
        W,
    )

    # toolbar: search + filter chips
    ty = 74
    c.rect(20, ty, 320, 30, fill=PAPER, outline=DIVIDER_STRONG, r=6)
    c.text(32, ty + 15, "Search 48,213 rows (text, numbers, dates)…", "s", MUTED, anchor="lm")
    cx = 352
    cx += c.chip(cx, ty + 6, "spud_date >= 01 Jan 2015", PRIMARY, PRIMARY_SOFT, INFO_BD, h=19) + 8
    cx += c.chip(cx, ty + 6, "actual_days > 0", PRIMARY, PRIMARY_SOFT, INFO_BD, h=19) + 8
    c.chip(cx, ty + 6, "+ Add filter", NEUTRAL_FG, PAPER, DIVIDER_STRONG, h=19)
    cx += c.tw("+ Add filter", "xbs") + 30
    wadv = c.chip(cx, ty + 6, "Advanced", padx=16, h=19)
    caret_down(c, cx + wadv - 13, ty + 12, 6, MUTED)
    x = W - 20
    for label in ["Density", "Columns"]:
        w = c.tw(label, "bs") + 34
        x -= w
        c.button(x, ty + 2, label, h=26, w=w)
        caret_down(c, x + w - 14, ty + 11, 6, MUTED)
        x -= 8

    # grid
    gy = ty + 44
    rail_w = 340
    grid_w = W - rail_w - 20
    cols = [
        ("Well", 150, "l"), ("Rig", 130, "l"), ("Block", 100, "l"), ("Spud date", 104, "l"),
        ("Plan d", 82, "r"), ("Act d", 82, "r"), ("Var d", 82, "r"),
        ("Planned $", 132, "r"), ("Actual $", 132, "r"), ("NPT d", 74, "r"), ("UPA d", 74, "r"),
    ]
    tw_ = sum(w for _, w, _ in cols)
    table_header(c, 0, gy, cols, grid_w)
    rows = [
        ("AKER-12X", "ENSCO-104", "OML-12", "14 Mar 2016", "38.500", "41.250", "+2.750", "12,450,000", "13,102,540", "4.100", "0.750", True),
        ("AKER-14", "ENSCO-104", "OML-12", "02 Aug 2016", "31.000", "29.875", "−1.125", "9,870,400", "9,410,220", "1.500", "0.250", False),
        ("OMO-7ST", "JU-2000", "OML-58", "19 Jan 2017", "54.250", "60.125", "+5.875", "18,220,000", "20,914,700", "7.625", "1.250", False),
        ("OMO-9", "JU-2000", "OML-58", "11 Jun 2017", "44.000", "44.000", "0.000", "15,004,100", "14,998,050", "2.000", "0.000", False),
        ("IDU-3", "ANACONDA", "OML-23", "27 Nov 2018", "62.750", "71.500", "+8.750", "24,310,500", "28,744,900", "9.875", "2.125", False),
        ("IDU-5", "ANACONDA", "OML-23", "05 Apr 2019", "48.500", "46.250", "−2.250", "17,880,000", "16,902,340", "1.750", "0.500", False),
        ("ETA-2", "DEEPSEEKER", "OML-31", "22 Sep 2020", "71.000", "83.625", "+12.625", "31,455,000", "37,880,150", "12.375", "3.500", False),
        ("ETA-4", "DEEPSEEKER", "OML-31", "16 Feb 2021", "58.250", "57.875", "−0.375", "26,102,700", "25,884,600", "3.250", "0.875", False),
        ("PHA-1X", "MAERSK-7", "OML-42", "08 Jul 2022", "40.750", "47.125", "+6.375", "14,775,900", "17,208,410", "6.500", "1.000", False),
        ("PHA-3", "MAERSK-7", "OML-42", "30 Mar 2023", "36.500", "35.250", "−1.250", "13,201,000", "12,774,880", "0.875", "0.375", False),
        ("OKR-6", "ATLANTIC-3", "OML-88", "12 Oct 2024", "66.000", "74.750", "+8.750", "28,990,400", "33,010,770", "8.125", "2.750", False),
        ("OKR-8", "ATLANTIC-3", "OML-88", "04 May 2025", "42.000", "45.500", "+3.500", "16,440,000", "17,902,100", "3.750", "0.625", False),
        ("UQU-2", "DEEPSEEKER", "OML-31", "18 Aug 2015", "57.250", "57.250", "0.000", "21,004,800", "20,998,410", "2.250", "0.000", False),
        ("UQU-4", "JU-2000", "OML-58", "27 Feb 2018", "49.750", "53.125", "+3.375", "17,330,200", "18,774,900", "4.500", "0.875", False),
        ("UBA-1X", "ANACONDA", "OML-23", "09 Jun 2020", "78.500", "91.250", "+12.750", "34,110,900", "40,882,600", "14.125", "4.250", False),
        ("UBA-3", "ANACONDA", "OML-23", "21 Jan 2022", "61.000", "58.750", "−2.250", "25,770,000", "24,880,340", "2.875", "1.125", False),
        ("IMO-5", "MAERSK-7", "OML-42", "14 Sep 2023", "45.250", "52.000", "+6.750", "18,990,600", "21,770,450", "7.250", "1.500", False),
        ("IMO-7", "ENSCO-104", "OML-12", "02 Apr 2025", "39.000", "38.625", "−0.375", "14,220,000", "14,101,700", "1.125", "0.250", False),
        ("IMO-9ST", "ENSCO-104", "OML-12", "17 Nov 2025", "53.500", "61.875", "+8.375", "20,440,500", "23,990,800", "9.500", "2.375", False),
    ]
    y = gy + 26
    row_h = 34
    for idx, r in enumerate(rows):
        selected = r[-1]
        vals = r[:-1]
        c.rect(0, y, grid_w, row_h, fill=SELECTED if selected else (PAPER if idx % 2 == 0 else "#FBFCFC"))
        if selected:
            c.rect(0, y, 3, row_h, fill=PRIMARY)
        c.line(0, y + row_h, grid_w, y + row_h, DIVIDER)
        cx = 8
        for (label, cw, align), val in zip(cols, vals):
            if label == "Well":
                # link chip: matched to a live well, no well was created
                wch = c.chip(cx, y + 8, val, PRIMARY, PRIMARY_SOFT, INFO_BD, h=18)
                link_icon(c, cx + wch + 5, y + row_h / 2, PRIMARY)
            elif label in ("Rig", "Block"):
                c.text(cx, y + row_h / 2, val, "s", TEXT, anchor="lm")
            elif label == "Spud date":
                c.text(cx, y + row_h / 2, val, "s", MUTED, anchor="lm")
            else:
                fill = TEXT
                if label == "Var d" and val.startswith("+"):
                    fill = ERROR_FG
                elif label == "Var d" and val.startswith("−"):
                    fill = SUCCESS_FG
                f = "monob" if selected else "mono"
                if align == "r":
                    c.text(cx + cw - 8, y + row_h / 2, val, f, fill, anchor="rm")
                else:
                    c.text(cx, y + row_h / 2, val, f, fill, anchor="lm")
            cx += cw
        y += row_h

    # pagination
    c.rect(0, y, grid_w, 40, fill=PAPER)
    c.line(0, y + 40, grid_w, y + 40, DIVIDER)
    c.text(16, y + 20, "1–11 of 48,213 rows · server-side page, sort and filter", "s", MUTED, anchor="lm")
    wpp = c.chip(grid_w - 320, y + 11, "50 / page", padx=16, h=19)
    caret_down(c, grid_w - 320 + wpp - 13, y + 17, 6, MUTED)
    c.text(grid_w - 220, y + 20, "‹   1   2   3   …   965   ›", "bs", PRIMARY, anchor="lm")
    c.text(grid_w - 16, y + 20, "CSV · XLSX · PDF", "xs", DISABLED, anchor="rm")

    # ---- drill-through rail ----------------------------------------------
    rx = grid_w + 8
    c.card(rx, gy, rail_w, H - gy - 20)
    c.rect(rx + 10, gy + 10, rail_w - 20, 30, fill=HOVER, r=8)
    c.rect(rx + 12, gy + 12, 138, 26, fill=PAPER, outline=DIVIDER_STRONG, r=6)
    c.text(rx + 26, gy + 19, "Row detail", "bs", PRIMARY)
    c.text(rx + 172, gy + 19, "Batch #18", "b", MUTED)
    c.text(rx + 16, gy + 56, "AKER-12X · IMPORTED ROW 12", "xbs", DISABLED)
    wlk = c.chip(rx + 16, gy + 72, "linked to live well", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD, h=18)
    check(c, rx + 16 + wlk + 3, gy + 76, 8, SUCCESS_FG, 1.6)

    fields = [
        ("Well", "AKER-12X"), ("Rig", "ENSCO-104"), ("Block", "OML-12"),
        ("Spud date", "14 Mar 2016"), ("Planned days", "38.500"), ("Actual days", "41.250"),
        ("Variance", "+2.750 d"), ("Planned · services", "$8,150,000"),
        ("Planned · consumables", "$2,410,000"), ("Planned · tangibles", "$1,890,000"),
        ("Actual cost total", "$13,102,540"), ("NPT", "4.100 d · $1,102,300"),
        ("UPA", "0.750 d · $184,500"), ("Currency", "USD"), ("Remarks", "BHA failure, 2 extra days"),
    ]
    fy = gy + 104
    for i, (label, value) in enumerate(fields):
        if i % 2 == 0:
            c.rect(rx + 10, fy - 3, rail_w - 20, 26, fill="#FBFCFC")
        c.text(rx + 18, fy + 10, label, "xs", MUTED, anchor="lm")
        c.text(rx + rail_w - 18, fy + 10, value, "monob" if value[0].isdigit() or value[0] in "$+" else "s", TEXT, anchor="rm")
        fy += 26
    c.line(rx + 12, fy + 8, rx + rail_w - 12, fy + 8, DIVIDER)
    c.text(rx + 16, fy + 22, "PROVENANCE", "xbs", DISABLED)
    c.text(rx + 16, fy + 40, "Batch #18 · WellSummary.xlsx", "s", TEXT)
    c.text(rx + 16, fy + 56, "imported 2 Dec 2026 by a.oyelaran", "xs", MUTED)
    c.text(rx + 16, fy + 72, "mode: update-by-key · 14 rows skipped", "xs", MUTED)
    by = fy + 92
    c.button(rx + 16, by, "Open well in Rig & wells", w=rail_w - 32, h=28)
    c.button(rx + 16, by + 36, "View import batch", w=rail_w - 32, h=28)
    c.text(rx + 16, by + 78, "Every edit is audited: old value, new value,", "xs", DISABLED)
    c.text(rx + 16, by + 94, "user, time — under custom-data:read.", "xs", DISABLED)

    c.save("04-grid.png")


# ===========================================================================
# Figure 5 — Report Builder: a backdated dataset as a first-class source
# ===========================================================================
def figure_report():
    W, H = 1480, 830
    c = Canvas(W, H)
    c.rect(0, 0, W, H, fill=CANVAS)
    header_band(
        c,
        "Report Builder · Backdated vs live — well days & cost",
        "Draft · source: Backdated Records → Well Summary 2015–2024 · 48,213 rows",
        [("Validate", False), ("Save", False), ("Run", True)],
        W,
    )

    # source panel
    sx, sy, sw = 20, 76, 290
    c.card(sx, sy, sw, 560)
    c.text(sx + 14, sy + 14, "DATA SOURCE", "xbs", DISABLED)
    c.rect(sx + 14, sy + 32, sw - 28, 26, fill=PAPER, outline=DIVIDER_STRONG, r=6)
    c.text(sx + 24, sy + 45, "Search tables…", "s", MUTED, anchor="lm")
    groups = [
        ("Daily Cost Management", ["Daily Cost Entries", "Daily Cost Service Lines"], False),
        ("Rig & Well Management", ["Wells", "Rigs", "Blocks"], False),
        ("Backdated Records", ["Well Summary 2015–2024", "NPT & UPA history 2018–2024"], True),
    ]
    gy = sy + 70
    for name, tables, active in groups:
        if active:
            caret_down(c, sx + 14, gy + 5, 7, PRIMARY)
        else:
            caret_right(c, sx + 14, gy + 5, 7, MUTED)
        c.text(sx + 28, gy, name, "xbs" if active else "s", PRIMARY if active else TEXT, anchor="lm")
        gy += 20
        if active:
            for t in tables:
                if t.startswith("Well Summary"):
                    c.rect(sx + 22, gy - 1, sw - 44, 22, fill=SELECTED, r=5)
                    c.text(sx + 34, gy + 10, t, "bs", PRIMARY, anchor="lm")
                    check(c, sx + sw - 44, gy + 6, 9, PRIMARY, 1.7)
                else:
                    c.text(sx + 34, gy + 10, t, "s", MUTED, anchor="lm")
                gy += 22
        else:
            for t in tables:
                c.text(sx + 34, gy + 8, t, "s", MUTED, anchor="lm")
                gy += 19
        gy += 6
    c.line(sx + 14, sy + 560 - 74, sx + sw - 14, sy + 560 - 74, DIVIDER)
    c.text(sx + 14, sy + 560 - 58, "A dataset appears here the moment it", "xs", MUTED)
    c.text(sx + 14, sy + 560 - 42, "is created — no migration, no restart.", "xs", MUTED)
    c.text(sx + 14, sy + 560 - 24, "Sources: 134 tables + your datasets", "xs", DISABLED)

    # column shelf
    cx0 = sx + sw + 16
    cw = 420
    c.card(cx0, sy, cw, 560)
    c.text(cx0 + 14, sy + 14, "REPORT COLUMNS", "xbs", DISABLED)

    def shelf(y, heading, items, tone):
        c.text(cx0 + 14, y, heading, "xbs", tone)
        yy = y + 18
        for label, checked, sub in items:
            c.rect(cx0 + 14, yy, 14, 14, fill=PRIMARY if checked else PAPER, outline=PRIMARY if checked else DIVIDER_STRONG, r=3)
            if checked:
                check(c, cx0 + 17.5, yy + 3, 8, "#FFFFFF", 1.6)
            c.text(cx0 + 36, yy + 7, label, "s", TEXT, anchor="lm")
            if sub:
                c.text(cx0 + cw - 16, yy + 7, sub, "xs", MUTED, anchor="rm")
            yy += 22
        return yy + 8

    y = sy + 36
    y = shelf(y, "DATA · from the uploaded dataset", [
        ("planned_days", True, "number"),
        ("actual_days", True, "number"),
        ("npt_cost_usd", True, "number"),
        ("upa_days", False, "number"),
        ("spud_date", False, "date · date basis"),
    ], DISABLED)
    y = shelf(y, "RELATED · joined through the row's linked well", [
        ("wells · well_name", True, "FK hop"),
        ("wells · block_name", True, "FK hop"),
        ("wells · status", False, "FK hop"),
    ], PRIMARY)
    y = shelf(y, "CALCULATED", [
        ("variance_days = actual − planned", True, "formula"),
    ], BRASS)
    c.line(cx0 + 14, sy + 560 - 74, cx0 + cw - 14, sy + 560 - 74, DIVIDER)
    c.text(cx0 + 14, sy + 560 - 58, "Related columns follow the row's linked", "xs", MUTED)
    c.text(cx0 + 14, sy + 560 - 42, "well — one declared foreign-key hop.", "xs", MUTED)
    c.text(cx0 + 14, sy + 560 - 24, "Filters, grouping, sorting and totals as usual", "xs", DISABLED)

    # preview panel (right)
    px0 = cx0 + cw + 16
    pw = W - px0 - 20
    c.card(px0, sy, pw, 560)
    c.text(px0 + 16, sy + 16, "PREVIEW · 12 rows grouped by block", "xbs", DISABLED)
    wtc = c.chip(px0 + pw - 148, sy + 10, "Table · Chart", padx=16, h=20)
    caret_down(c, px0 + pw - 148 + wtc - 13, sy + 16, 6, MUTED)

    # mini bar chart: plan vs actual per well
    chx, chy, chw, chh = px0 + 16, sy + 40, pw - 32, 150
    c.rect(chx, chy, chw, chh, fill="#FBFCFC", outline=DIVIDER, r=8)
    c.text(chx + 12, chy + 10, "Planned vs actual days by well (click a bar to drill)", "xbs", MUTED)
    bars = [(41, 38.5), (30, 31), (60, 54.25), (44, 44), (71.5, 62.75), (46.25, 48.5), (83.6, 71), (47.1, 40.75)]
    base_y = chy + chh - 26
    max_v = 90
    bw = 16
    gap = 22
    bx = chx + 30
    for actual, planned in bars:
        ha = (actual / max_v) * (chh - 66)
        hp = (planned / max_v) * (chh - 66)
        c.rect(bx, base_y - ha, bw, ha, fill=BRASS, r=2)
        c.rect(bx + bw + 3, base_y - hp, bw, hp, fill=PRIMARY, r=2)
        bx += bw * 2 + gap + 8
    c.line(chx + 12, base_y, chx + chw - 12, base_y, DIVIDER_STRONG)
    c.rect(chx + chw - 140, chy + 12, 10, 10, fill=BRASS, r=2)
    c.text(chx + chw - 124, chy + 17, "actual", "xs", MUTED, anchor="lm")
    c.rect(chx + chw - 78, chy + 12, 10, 10, fill=PRIMARY, r=2)
    c.text(chx + chw - 62, chy + 17, "planned", "xs", MUTED, anchor="lm")

    # preview table
    pgy = chy + chh + 14
    pcols = [("Well", 110, "l"), ("Block", 80, "l"), ("Status", 90, "l"),
             ("Plan d", 74, "r"), ("Act d", 74, "r"), ("Var d", 74, "r"), ("NPT $", 110, "r")]
    ptw = sum(w for _, w, _ in pcols)
    table_header(c, px0 + 16, pgy, pcols, ptw)
    prows = [
        ("AKER-12X", "OML-12", ("active", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD), "38.500", "41.250", "+2.750", "1,102,300"),
        ("AKER-14", "OML-12", ("completed", INFO_FG, INFO_BG, INFO_BD), "31.000", "29.875", "−1.125", "402,110"),
        ("OMO-7ST", "OML-58", ("completed", INFO_FG, INFO_BG, INFO_BD), "54.250", "60.125", "+5.875", "2,884,500"),
        ("OMO-9", "OML-58", ("completed", INFO_FG, INFO_BG, INFO_BD), "44.000", "44.000", "0.000", "771,400"),
        ("IDU-3", "OML-23", ("completed", INFO_FG, INFO_BG, INFO_BD), "62.750", "71.500", "+8.750", "3,990,250"),
        ("(not linked)", "—", ("upcoming", NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD), "52.000", "55.250", "+3.250", "1,204,880"),
    ]
    y = pgy + 26
    for idx, (well, block, status, plan, act, var, npt) in enumerate(prows):
        c.rect(px0 + 16, y, ptw, 30, fill=PAPER if idx % 2 == 0 else "#FBFCFC")
        c.line(px0 + 16, y + 30, px0 + 16 + ptw, y + 30, DIVIDER)
        cx = px0 + 24
        c.text(cx, y + 15, well, "s", TEXT if well != "(not linked)" else MUTED, anchor="lm"); cx += pcols[0][1]
        c.text(cx, y + 15, block, "s", MUTED, anchor="lm"); cx += pcols[1][1]
        label, fg, bg, bd = status
        c.chip(cx, y + 6, label, fg, bg, bd, h=18); cx += pcols[2][1]
        for (l, w_, a), val in zip(pcols[3:], (plan, act, var, npt)):
            fill = TEXT
            if l == "Var d" and val.startswith("+"):
                fill = ERROR_FG
            elif l == "Var d" and val.startswith("−"):
                fill = SUCCESS_FG
            c.text(cx + w_ - 8, y + 15, val, "mono", fill, anchor="rm"); cx += w_
        y += 30
    # totals
    c.rect(px0 + 16, y, ptw, 32, fill=HOVER)
    c.line(px0 + 16, y + 32, px0 + 16 + ptw, y + 32, DIVIDER_STRONG)
    c.text(px0 + 24, y + 16, "TOTAL · 48,213 rows", "xbs", TEXT, anchor="lm")
    cx = px0 + 24 + pcols[0][1] + pcols[1][1] + pcols[2][1]
    for (l, w_, a), val in zip(pcols[3:], ("280.500", "302.000", "+21.500", "10,355,440")):
        c.text(cx + w_ - 8, y + 16, val, "monob", TEXT, anchor="rm"); cx += w_

    # footer note
    fy = sy + 578
    c.line(20, fy, W - 20, fy, DIVIDER)
    c.text(20, fy + 16, "HOW THE JOIN WORKS", "xbs", DISABLED)
    c.text(190, fy + 16, "Each uploaded row may carry an optional match to an existing well (matched by code/name, ambiguity flagged — never", "s", MUTED)
    c.text(190, fy + 34, "created). The report outer-joins through it, so linked rows gain live Well facts and unlinked rows still report.", "s", MUTED)
    c.text(190, fy + 58, "History never enters the Rigs & wells registers; this report and the Database Browser are its windows.", "s", PRIMARY)

    # limits note
    c.rect(20, fy + 84, W - 40, 72, fill=BRASS_SOFT, outline=WARNING_BD, r=8)
    c.text(36, fy + 100, "PHASE 2 SCOPE", "xbs", BRASS)
    c.text(36, fy + 122, "One hop (dataset to well facts) ships first — it needs no engine rewrite. Two-hop chains (dataset to well to live daily-cost rows)", "s", TEXT)
    c.text(36, fy + 140, "and chart-click drill into the dataset arrive in Phase 2, sized separately.", "s", TEXT)

    c.save("05-report.png")


# ===========================================================================
# Figure 6 — architecture + the three well strategies
# ===========================================================================
def figure_architecture():
    W, H = 1480, 760
    c = Canvas(W, H)
    c.rect(0, 0, W, H, fill=CANVAS)
    header_band(
        c,
        "How it fits together — and what happens to wells",
        "One pipeline from file to report; three strategies for history's wells, with the recommended one in the middle.",
        [],
        W,
    )

    # ---- pipeline ----------------------------------------------------------
    c.text(20, 84, "ONE PIPELINE", "xbs", DISABLED)
    py = 104
    boxes = [
        ("Excel / CSV", "your backdated\nworkbooks", NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD),
        ("Map & validate", "header to column,\ntype checks, batch log", INFO_FG, INFO_BG, INFO_BD),
        ("custom_dataset_rows", "typed columns · JSON values\nwell_id / rig_id / block_id links", PRIMARY, PRIMARY_SOFT, INFO_BD),
        ("Three windows", "grid · report builder ·\ndatabase browser / Power BI", BRASS, BRASS_SOFT, WARNING_BD),
    ]
    bw = 300
    gap = 56
    bx = 20
    for bi, (title, sub, fg, bg, bd) in enumerate(boxes):
        c.rect(bx, py, bw, 96, fill=bg, outline=bd, r=10)
        c.text(bx + 16, py + 18, title, "h", fg)
        for i, line in enumerate(sub.split("\n")):
            c.text(bx + 16, py + 44 + i * 17, line, "s", TEXT if i == 0 else MUTED)
        bx += bw
        if bi < len(boxes) - 1:
            c.line(bx + 8, py + 48, bx + gap - 14, py + 48, DIVIDER_STRONG, width=2)
            c.line(bx + gap - 20, py + 42, bx + gap - 14, py + 48, DIVIDER_STRONG, width=2)
            c.line(bx + gap - 20, py + 54, bx + gap - 14, py + 48, DIVIDER_STRONG, width=2)
            bx += gap

    # security note on pipeline
    c.rect(20, py + 112, W - 40, 46, fill=PAPER, outline=DIVIDER, r=8)
    c.text(36, py + 136, "WHY JSON ROWS", "xbs", DISABLED)
    c.text(170, py + 136, "The application database role is deliberately DML-only (no CREATE TABLE) — the schema stays owned by Alembic. Column definitions are stored", "s", MUTED)
    c.text(170, py + 152, "column-wise and typed; only each row's values are JSON, which is what makes user-defined tables possible without weakening that boundary.", "s", MUTED)

    # ---- well strategies ---------------------------------------------------
    c.text(20, py + 186, "THE WELL QUESTION — THREE STRATEGIES", "xbs", DISABLED)
    cy = py + 208
    cards = [
        ("✗", "Create wells in Rig & wells", ERROR_FG, ERROR_BG, ERROR_BD, [
            "Hundreds of history rows land in the live",
            "well registers, dashboards and selectors.",
            "Every register query must be taught the",
            "difference — one missed filter leaks history",
            "into operations. You said you don't want",
            "this confusion; the codebase agrees.",
        ], "rejected"),
        ("✗", "Plain text only, no link", NEUTRAL_FG, NEUTRAL_BG, NEUTRAL_BD, [
            "Zero risk to existing modules, but reports",
            "can never join history to live data — no",
            "join path exists between free text and the",
            "wells table. Correlation, your end goal,",
            "would need manual spreadsheet work",
            "outside the product.",
        ], "rejected"),
        ("✓", "No creation · optional match", SUCCESS_FG, SUCCESS_BG, SUCCESS_BD, [
            "well_name stays your own text. An entity",
            "index collects distinct values; auto-match",
            "links a row to an existing well by code or",
            "unambiguous name, and you can match or",
            "leave unmatched per row. Reports join",
            "through the link; history never appears in",
            "Rigs & wells — recommended.",
        ], "recommended"),
    ]
    cw = (W - 40 - 24) / 3
    verdict_lines = [
        "verdict · would leak history into the live registers",
        "verdict · no join path, so no correlation",
        "",
    ]
    for i, (mark, title, fg, bg, bd, lines, verdict) in enumerate(cards):
        x = 20 + i * (cw + 12)
        c.rect(x, cy, cw, 276, fill=PAPER, outline=fg if verdict == "recommended" else DIVIDER, r=10, width=2 if verdict == "recommended" else 1)
        c.rect(x, cy, cw, 40, fill=bg, r=10)
        c.rect(x, cy + 30, cw, 10, fill=bg)
        if mark == "✓":
            check(c, x + 16, cy + 13, 13, fg, 2.2)
        else:
            cross(c, x + 16, cy + 14, 12, fg, 2.2)
        c.text(x + 42, cy + 20, title, "h", fg, anchor="lm")
        c.chip(x + cw - 108, cy + 11, verdict, fg, bg, bd, h=18)
        ly = cy + 56
        for line in lines:
            c.text(x + 16, ly, line, "s", TEXT if verdict == "recommended" else MUTED)
            ly += 19
        if verdict == "recommended":
            c.rect(x + 16, ly + 8, cw - 32, 66, fill=SUCCESS_BG, outline=SUCCESS_BD, r=8)
            c.text(x + 28, ly + 24, "REPORT JOIN", "xbs", SUCCESS_FG)
            c.text(x + 28, ly + 42, "row.well_id joins wells (outer join)", "mono", TEXT)
            c.text(x + 28, ly + 58, "matched on well_code / well_name", "xs", MUTED)
        else:
            c.line(x + 16, cy + 276 - 52, x + cw - 16, cy + 276 - 52, DIVIDER)
            c.text(x + 16, cy + 276 - 34, verdict_lines[i], "xs", fg if i == 0 else NEUTRAL_FG)

    # ---- phases ------------------------------------------------------------
    fy = cy + 320
    c.line(20, fy, W - 20, fy, DIVIDER)
    c.text(20, fy + 18, "DELIVERY", "xbs", DISABLED)
    phases = [
        ("Phase 1", ["Module · designer · upload · grid", "drill-through · RBAC · audit"]),
        ("Phase 2", ["Report sources · entity matching ·", "Database Browser · exports"]),
        ("Phase 3", ["Two-hop correlation · chart drill ·", "saved views · adopt-a-well"]),
    ]
    pw = (W - 40 - 24) / 3
    for i, (name, lines) in enumerate(phases):
        x = 20 + i * (pw + 12)
        c.rect(x, fy + 36, pw, 64, fill=HOVER, outline=DIVIDER, r=8)
        c.text(x + 14, fy + 54, name, "bs", PRIMARY)
        c.text(x + 14, fy + 74, lines[0], "xs", MUTED)
        c.text(x + 14, fy + 90, lines[1], "xs", MUTED)

    c.save("06-architecture.png")


def main():
    figure_overview()
    figure_designer()
    figure_import()
    figure_grid()
    figure_report()
    figure_architecture()


if __name__ == "__main__":
    main()
