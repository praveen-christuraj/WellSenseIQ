"""Figure 2 — the daily report as a full page, not a dialog.

Nine columns, one scroll region, a pinned programme strip above and a persistent
seven-pair inspector beside the grid. The sequence cell carries the code's own
hours-left, and the inspector states the sequence's balance *after this line*.
"""

from _generate_console_mockups import (
    BRASS, BRASS_SOFT, C, CANVAS, DIVIDER, DISABLED, ERROR_BD, ERROR_FG, HOVER,
    INFO_BD, INFO_FG, MUTED, PAPER, PRIMARY, PRIMARY_LINE, PRIMARY_SOFT, SELECTED,
    SUCCESS_BD, SUCCESS_FG, TEXT, WARNING_BD, WARNING_FG, shell,
)

X0 = 234
X1 = 1580
RX = 1150  # inspector origin


def fit(c, s, f, w):
    if c.tw(s, f) <= w:
        return s
    while s and c.tw(s + "…", f) > w:
        s = s[:-1]
    return s + "…"


ROWS = [
    # seq, time, dur, activity, code, budget, line_pct, alloc, state
    ("1", "00:00–07:30", "7.500", 'Drill 12¼" directional 2,900–3,010 m · wash & ream', "12", "1.500", 0.94, "PT", "in progress"),
    ("2", "07:30–08:15", "0.750", "Circulate hole clean · pump tandem pill", "12", "0.750", 1.0, "PT", "in progress"),
    ("3", "08:15–09:45", "1.500", "Trip out of hole with 12¼\" BHA", "12", "0.750", 1.0, "PT", "over plan"),
    ("4", "09:45–11:00", "1.250", "Lay down BHA · pick up 9-5/8\" casing string", "13", "3.500", 0.36, "PT", "in progress"),
    ("5", "11:00–13:30", "2.500", "Run 9-5/8\" casing to 2,960 m", "13", "3.500", 0.71, "PT", "in progress"),
    ("6", "13:30–15:00", "1.500", "Wait on cement unit · third-party late arrival", "—", "—", 0.0, "NPT", "unplanned"),
    ("7", "15:00–18:30", "3.500", "Cement job · lead & tail slurry, bump plug", "14", "—", 0.0, "SP", "over plan"),
    ("8", "18:30–21:00", "2.500", "WOC · pressure test casing head", "14", "—", 0.0, "PT", "over plan"),
    ("9", "21:00–23:45", "2.750", "Nipple up BOP · function test", "20", "6.000", 0.46, "PT", "in progress"),
]

CHIP = {
    "in progress": (PRIMARY, PRIMARY_SOFT, PRIMARY_LINE),
    "over plan": (ERROR_FG, "#FBECEB", ERROR_BD),
    "unplanned": (WARNING_FG, "#FAF3E4", WARNING_BD),
}


def figure_report_page():
    W, H = 1600, 990
    c = C(W, H, fill=CANVAS)
    shell(
        c,
        active="Daily reports",
        title="Daily report · DDR-55 · 16 Nov 2026",
        subtitle="ACHARA-EAST-4PH · drilling · day 18 · draft · 9 lines · 23.750 h of 24.000 · report period 00:00–24:00 WAT",
        buttons=[("Print PDF", False), ("Save draft", False), ("Submit report", True)],
    )

    # ------------------------------------------------------- programme strip
    sy = 132
    c.card(X0, sy, X1 - X0, 52, r=8)
    c.text(X0 + 14, sy + 9, "PROGRAMME v3", "eyebrow", DISABLED)
    c.text(X0 + 14, sy + 23, "7 finished · 14 open · 1 skipped · 4 over plan", "micro", MUTED)
    c.line(X0 + 236, sy + 10, X0 + 236, sy + 42, fill=DIVIDER)

    facts = [
        ("Sequence outcome", "+1.250 h", "+0.052 d · lead", "success"),
        ("Schedule position", "−0.375 d", "18.500 elapsed vs 18.125 planned", "warning"),
        ("Hours still owed", "214.000 h", "9.000 d on 14 open sequences", "brand"),
        ("Lag all sources", "11.500 h", "overrun 4.000 · unplanned 7.500", "error"),
    ]
    fx = X0 + 252
    for i, (label, value, note, tone) in enumerate(facts):
        c.text(fx, sy + 9, label.upper(), "eyebrow", DISABLED)
        fg = {"success": SUCCESS_FG, "warning": WARNING_FG, "brand": PRIMARY, "error": ERROR_FG}[tone]
        c.text(fx, sy + 22, value, "h4", fg)
        c.text(fx + c.tw(value, "h4") + 6, sy + 26, note, "micro", MUTED)
        fx += 300
        if i < 3:
            c.line(fx - 20, sy + 10, fx - 20, sy + 42, fill=DIVIDER)

    # ------------------------------------------------------- grid header meta
    gy = 196
    c.text(X0, gy, "ACTIVITY LOG", "eyebrow", DISABLED)
    c.text(X0 + 84, gy, "· 9 lines · sorted by start time", "micro", MUTED)
    # small controls right-aligned over the grid
    bx = RX - 12
    for label in ("Assign sequence (2)", "Add line", "Columns"):
        w = c.tw(label, "micro-b") + 20
        bx -= w
        c.rect(bx, gy - 7, w, 19, fill=PAPER, outline=DIVIDER, r=5)
        c.text(bx + 10, gy + 2.4, label, "micro-b", TEXT, anchor="lm")
        bx -= 7

    # ------------------------------------------------------------- the grid
    ty = gy + 20
    cols = [
        ("#", 16, 22),
        ("TIME (WAT)", 44, 82),
        ("DUR", 132, 44),
        ("ACTIVITY", 182, 388),
        ("SEQUENCE · HOURS LEFT", 578, 168),
        ("LINE ÷ CODE PLAN", 754, 104),
        ("ALLOC", 866, 44),
        ("STATE", 918, 96),
        ("", 1022, 20),
    ]
    c.rect(X0, ty, RX - X0 - 12, H - ty - 44, fill=PAPER, outline=DIVIDER, r=8)
    c.rect(X0, ty, RX - X0 - 12, 28, fill="#F7F9F9", r=8)
    c.rect(X0, ty + 20, RX - X0 - 12, 8, fill="#F7F9F9")
    c.line(X0, ty + 28, RX - 12, ty + 28, fill=DIVIDER)
    for name, dx, _ in cols:
        c.text(X0 + dx, ty + 9, name, "eyebrow", DISABLED)

    ry = ty + 32
    rh = 40
    for i, (seq, tm, dur, act, code, budget, pct, alloc, state) in enumerate(ROWS):
        sel = i == 2
        if sel:
            c.rect(X0 + 2, ry - 2, RX - X0 - 16, rh - 2, fill=SELECTED, r=6)
            c.rect(X0 + 2, ry - 2, 2.5, rh - 2, fill=PRIMARY, r=1)
        elif i % 2 == 1:
            c.rect(X0 + 2, ry - 2, RX - X0 - 16, rh - 2, fill="#FBFCFC", r=6)
        c.text(X0 + 16, ry + 12, seq, "mono", MUTED)
        c.text(X0 + 44, ry + 12, tm, "mono", TEXT)
        c.text(X0 + 132, ry + 12, dur, "mono", TEXT)
        c.text(X0 + 182, ry + 8, fit(c, act, "body-s", 384), "body-s", TEXT)
        # sequence cell = split button showing code + the code's own hours left
        if code == "—":
            c.rect(X0 + 578, ry + 6, 118, 22, fill=PAPER, outline=WARNING_BD, r=5)
            c.text(X0 + 586, ry + 17.4, "Unplanned", "micro-b", WARNING_FG, anchor="lm")
            c.text(X0 + 654, ry + 17.4, "no code", "micro", MUTED, anchor="lm")
        else:
            c.rect(X0 + 578, ry + 6, 118, 22, fill=PAPER, outline=PRIMARY_LINE if code == "12" else DIVIDER, r=5)
            c.rect(X0 + 578, ry + 6, 26, 22, fill=PRIMARY_SOFT, r=5)
            c.text(X0 + 591, ry + 17.4, code, "mono-b", PRIMARY, anchor="mm")
            left = {"12": "1.000", "13": "3.500", "14": "−2.000", "20": "6.000"}[code]
            lcol = ERROR_FG if left.startswith("−") else TEXT
            c.text(X0 + 610, ry + 17.4, f"{left} h left", "mono", lcol, anchor="lm")
            c.icon("down", X0 + 686, ry + 17, 3.2, MUTED, stroke=1)
        # line ÷ code plan
        if code != "—":
            c.text(X0 + 754, ry + 6, f"{dur} ÷", "micro", MUTED)
            plan = {"12": "8.000", "13": "6.000", "14": "4.000", "20": "9.000"}[code]
            c.text(X0 + 754, ry + 19, plan + " h", "micro-b", TEXT)
            c.rect(X0 + 800, ry + 10, 46, 4, fill=DIVIDER, r=2)
            c.rect(X0 + 800, ry + 10, max(1.5, min(1.0, pct) * 46), 4,
                   fill=ERROR_FG if state == "over plan" else BRASS, r=2)
        else:
            c.text(X0 + 754, ry + 12, "—", "mono", DISABLED)
        afg = {"PT": PRIMARY, "NPT": ERROR_FG, "SP": BRASS, "UPA": WARNING_FG}[alloc]
        c.rect(X0 + 862, ry + 6, 36, 18, fill=PAPER, outline=DIVIDER, r=9)
        c.text(X0 + 880, ry + 15.2, alloc, "micro-b", afg, anchor="mm")
        fg, bg, bd = CHIP[state]
        wst = c.tw(state, "micro-b") + 14
        c.rect(X0 + 918, ry + 6, wst, 18, fill=bg, outline=bd, r=9)
        c.text(X0 + 925, ry + 15.2, state, "micro-b", fg, anchor="lm")
        c.text(X0 + 1022, ry + 12, "⋯", "body-m", DISABLED)
        if i < len(ROWS) - 1:
            c.line(X0 + 12, ry + rh - 4, RX - 22, ry + rh - 4, fill="#EDF1F2")
        ry += rh

    # an explicit "unaccounted" row so the 0.250 h gap is data, not a footnote
    c.rect(X0 + 2, ry - 2, RX - X0 - 16, rh - 4, fill="#FDFBF6", r=6)
    c.text(X0 + 16, ry + 12, "—", "mono", WARNING_FG)
    c.text(X0 + 44, ry + 12, "23:45–24:00", "mono", WARNING_FG)
    c.text(X0 + 132, ry + 12, "0.250", "mono", WARNING_FG)
    c.text(X0 + 182, ry + 8, "Unaccounted time · gap in the log", "body-s", WARNING_FG)
    c.text(X0 + 578, ry + 12, "explain or complete", "micro", WARNING_FG)
    ry += rh
    # add-row
    c.rect(X0 + 12, ry + 2, RX - X0 - 36, 26, outline=DIVIDER, r=6)
    c.text(X0 + 24, ry + 15, "+ Add a line manually", "micro-b", PRIMARY, anchor="lm")
    c.text(RX - 34, ry + 15, "or extract from a DDR / DCR / DMR", "micro", DISABLED, anchor="rm")

    # footer totals inside the grid card
    fy = H - 100
    c.line(X0, fy, RX - 12, fy, fill=DIVIDER)
    c.text(X0 + 16, fy + 8, "TOTALS", "eyebrow", DISABLED)
    c.text(X0 + 16, fy + 24, "23.750 h logged", "body-m", TEXT)
    c.text(X0 + 140, fy + 24, "PT 18.250 · SP 2.500 · NPT 3.000 · UPA 0.000", "micro", MUTED)
    c.text(RX - 24, fy + 10, "period 24.000 h · 0.250 h unaccounted (gap 23:45–24:00)", "micro", WARNING_FG, anchor="ra")
    c.text(RX - 24, fy + 24, "one scroll region · the inspector does not scroll", "micro", DISABLED, anchor="ra")

    # ------------------------------------------------------------- inspector
    ix = RX
    iw = X1 - RX
    c.card(ix, 196, iw, H - 196 - 44, r=8)
    c.text(ix + 16, 208, "LINE 3", "eyebrow", DISABLED)
    c.text(ix + 16, 222, "Trip out of hole with 12¼\" BHA", "h3", TEXT)
    c.text(ix + 16, 242, "08:15–09:45 · 1.500 h · allocation PT · Planned", "micro", MUTED)

    # tabs inside the rail
    tabs = ["Line", "Programme", "Source"]
    ttx = ix + 16
    for t in tabs:
        on = t == "Line"
        c.text(ttx, 262, t, "micro-b" if on else "micro", TEXT if on else MUTED)
        if on:
            c.rect(ttx, 275, c.tw(t, "micro-b"), 2, fill=PRIMARY, r=1)
        ttx += c.tw(t, "micro-b") + 18
    c.line(ix + 16, 276, X1 - 16, 276, fill=DIVIDER)

    # the sequence budget block — the heart of the rework
    by = 288
    block_h = 150
    c.rect(ix + 12, by, iw - 24, block_h, fill="#F7FAFA", outline=PRIMARY_LINE, r=8)
    c.text(ix + 24, by + 11, "SEQUENCE 12 · DRILL 12¼\" 2,900–3,050 m", "eyebrow", DISABLED)

    # four figures, evenly spaced, label above the value so nothing can collide
    qw = (iw - 48) / 4
    figures = [
        ("PLANNED", "8.000", TEXT),
        ("LOGGED", "7.000", BRASS),
        ("LEFT BEFORE", "1.000", TEXT),
        ("LEFT AFTER", "−0.500", ERROR_FG),
    ]
    for i, (label, value, colour) in enumerate(figures):
        fx2 = ix + 24 + i * qw
        c.text(fx2, by + 26, label, "eyebrow", DISABLED)
        c.text(fx2, by + 38, value, "kpi-s", colour)
    c.text(ix + 24 + 3 * qw, by + 62, "h · over plan", "micro", ERROR_FG)

    c.budget_bar(ix + 24, by + 78, iw - 60, 9, 8.0, 7.0, assigned=1.5, overrun=True)
    c.text(ix + 24, by + 92, "this line 1.500 h", "micro", PRIMARY)
    c.text(ix + iw - 36, by + 92, "overruns the sequence by 0.500 h", "micro", ERROR_FG, anchor="ra")

    c.text(ix + 24, by + 108, "Assigning this line leaves sequence 12 over plan by 0.500 h. It stays", "micro", MUTED)
    c.text(ix + 24, by + 120, "“over plan, still open” until you mark the sequence finished — never a lead,", "micro", MUTED)
    c.text(ix + 24, by + 132, "and not NPT or UPA unless you allocate the excess that way.", "micro", MUTED)

    # field pairs
    pairs = [
        ("ACTIVITY", "Trip out of hole with BHA", "ALLOCATION", "PT · productive"),
        ("HOLE SECTION", '12¼"', "PHASE", "DRLPRO · drilling ahead"),
        ("SUB-PHASE", "Trip for BHA change", "CAUSE", "— (Planned, no cause needed)"),
        ("AGENCY / VENDOR", "—", "RESPONSIBLE", "Operator"),
        ("FROM MD", "3,010 m", "TO MD", "2,900 m"),
        ("ROTATING h", "1.500", "ROP", "N/A (trip)"),
    ]
    py = 288 + 150 + 16
    for l1, v1, l2, v2 in pairs:
        c.text(ix + 16, py, l1, "eyebrow", DISABLED)
        c.text(ix + 16, py + 12, fit(c, v1, "body-s", (iw - 40) / 2 - 10), "body-s", TEXT)
        c.text(ix + 16 + (iw - 40) / 2 + 8, py, l2, "eyebrow", DISABLED)
        c.text(ix + 16 + (iw - 40) / 2 + 8, py + 12, fit(c, v2, "body-s", (iw - 40) / 2 - 10), "body-s", TEXT)
        py += 40

    # review note
    c.rect(ix + 16, py + 2, iw - 32, 54, fill=PAPER, outline=DIVIDER, r=7)
    c.text(ix + 26, py + 10, "REVIEW NOTE (kept with the line)", "eyebrow", DISABLED)
    c.text(ix + 26, py + 26, "Trip cut short after 1.5 h: bit pulled for a", "micro", MUTED)
    c.text(ix + 26, py + 38, "damaged nozzle. Confirmed with the driller.", "micro", MUTED)

    # more fields disclosure
    c.text(ix + 16, py + 68, "+ 10 more fields · operations code, narrative, TVD, bit depth, mud weight,", "micro", PRIMARY)
    c.text(ix + 16, py + 80, "  footage, printed codes, source page & evidence, classification source", "micro", PRIMARY)

    # close / skip actions live here, never in a second dialog
    c.line(ix + 12, H - 104, X1 - 12, H - 104, fill=DIVIDER)
    c.text(ix + 16, H - 96, "SEQUENCE ACTIONS", "eyebrow", DISABLED)
    c.button(ix + 16, H - 82, "Mark seq 12 finished", primary=False, h=24, f="micro-b", w=132)
    c.button(ix + 156, H - 82, "Skip / re-code", primary=False, h=24, f="micro-b", w=96)
    c.text(ix + 16, H - 66, "Both open in this rail — it replaces the panel, with a back link.", "micro", DISABLED)

    c.save("12-daily-report-page.png")


if __name__ == "__main__":
    figure_report_page()
