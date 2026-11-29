"""Figure 7 — the sequence ledger: every sequence, every line that spends it,
the balance it carries, and the outcome it has earned (or not).
"""

from _generate_console_mockups import (
    BRASS, BRASS_SOFT, C, CANVAS, DIVIDER, DISABLED, ERROR_BD, ERROR_FG, HOVER,
    INFO_BD, MUTED, PAPER, PRIMARY, PRIMARY_LINE, PRIMARY_SOFT, SELECTED,
    SUCCESS_BD, SUCCESS_FG, TEXT, WARNING_BD, WARNING_FG, px, shell,
)

X0 = 234
X1 = 1580
LX = 1010  # detail panel


def fit(c, s, f, w):
    if c.tw(s, f) <= w:
        return s
    while s and c.tw(s + "…", f) > w:
        s = s[:-1]
    return s + "…"


def figure_ledger():
    W, H = 1600, 990
    c = C(W, H, fill=CANVAS)
    shell(
        c,
        active="Timeline & ledger",
        title="Sequence ledger · where every hour went",
        subtitle="ACHARA-EAST-4PH · drilling · programme v3 · confirmed hours only · 118 sequences · 42 lines on 9 reports",
        buttons=[("Export CSV", False), ("By day", False), ("By sequence", True)],
    )

    # ------------------------------------------------------------- filter row
    fy = 132
    c.card(X0, fy, X1 - X0, 44, r=8)
    c.text(X0 + 16, fy + 22, "Filter", "micro", MUTED, anchor="lm")
    c.rect(X0 + 56, fy + 9, 220, 26, fill=PAPER, outline=DIVIDER, r=5)
    c.text(X0 + 66, fy + 22, "All hole sections", "micro", DISABLED, anchor="lm")
    c.rect(X0 + 284, fy + 9, 180, 26, fill=PAPER, outline=DIVIDER, r=5)
    c.text(X0 + 294, fy + 22, "Any state", "micro", DISABLED, anchor="lm")
    chipx = X0 + 472
    for label in ("Has a balance left", "Over plan", "Finished", "Skipped"):
        w = c.tw(label, "micro-b") + 20
        c.rect(chipx, fy + 9, w, 26, fill=PAPER, outline=DIVIDER, r=6)
        c.text(chipx + 10, fy + 22, label, "micro-b", MUTED, anchor="lm")
        chipx += w + 6
    c.text(X1 - 16, fy + 22, "42 lines · 9 reports · 1,412.000 h logged · 2,496.000 h planned",
           "micro", MUTED, anchor="rm")

    # ------------------------------------------------------- table header/foot
    ty = 186
    c.card(X0, ty, LX - X0 - 12, H - ty - 30, r=8)
    c.text(X0 + 16, ty + 13, "SEQ · ACTIVITY · STATE", "eyebrow", DISABLED)
    c.text(X0 + 364, ty + 13, "PLANNED", "eyebrow", DISABLED, anchor="ra")
    c.text(X0 + 424, ty + 13, "LOGGED", "eyebrow", DISABLED, anchor="ra")
    c.text(X0 + 484, ty + 13, "LEFT", "eyebrow", DISABLED, anchor="ra")
    c.text(X0 + 498, ty + 13, "BUDGET SPENT", "eyebrow", DISABLED)
    c.text(X0 + 638, ty + 13, "LINES", "eyebrow", DISABLED, anchor="ra")
    c.text(X0 + 652, ty + 13, "OUTCOME", "eyebrow", DISABLED)
    c.line(X0 + 16, ty + 28, LX - 28, ty + 28, fill=DIVIDER)

    rows = [
        # seq, desc, plan, logged, state, tone, lines, outcome, selected
        ("07", 'Make up 16" directional BHA', "5.500", "5.500", "finished", "success", 2, "+0.000", False),
        ("11", 'Drill 12¼" 2,700–2,900 m', "40.000", "43.500", "finished", "error", 6, "−3.500", False),
        ("12", 'Drill 12¼" 2,900–3,050 m', "8.000", "7.000", "in progress", "brand", 4, "—", True),
        ("13", 'Run 9-5/8" casing', "6.000", "2.500", "in progress", "brand", 3, "—", False),
        ("14", "Cement job", "4.000", "6.000", "finished", "error", 3, "−2.000", False),
        ("15", "Trip in hole with BHA", "7.000", "7.000", "awaiting close", "warning", 2, "—", False),
        ("16", "Displace to brine", "3.000", "2.500", "finished", "success", 1, "+0.500", False),
        ("18", "No cement head available", "3.000", "—", "skipped", "muted", 0, "released", False),
        ("20", "N/U BOP · function test", "9.000", "3.000", "in progress", "brand", 2, "—", False),
    ]
    ry = ty + 36
    for seq, desc, plan, logged, state, tone, lines, outcome, sel in rows:
        if sel:
            c.rect(X0 + 8, ry - 4, LX - X0 - 28, 42, fill=SELECTED, r=6)
            c.rect(X0 + 8, ry - 4, 2.5, 42, fill=PRIMARY, r=1)
        c.text(X0 + 16, ry + 4, seq, "mono-b", TEXT)
        c.text(X0 + 42, ry + 4, fit(c, desc, "body-s", 300), "body-s", TEXT)
        # state chip under the description
        fg, bg, bd = {
            "success": (SUCCESS_FG, "#E8F3EC", SUCCESS_BD), "error": (ERROR_FG, "#FBECEB", ERROR_BD),
            "brand": (PRIMARY, PRIMARY_SOFT, PRIMARY_LINE), "warning": (WARNING_FG, "#FAF3E4", WARNING_BD),
            "muted": (MUTED, "#EEF3F4", "#DDE6E8"),
        }[tone]
        wt = c.tw(state, "micro-b") + 12
        c.rect(X0 + 42, ry + 20, wt, 15, fill=bg, outline=bd, r=7.5)
        c.text(X0 + 48, ry + 27.6, state, "micro-b", fg, anchor="lm")
        c.text(X0 + 364, ry + 10, plan, "mono", MUTED, anchor="ra")
        c.text(X0 + 424, ry + 10, logged, "mono", MUTED, anchor="ra")
        left = "—" if logged == "—" else f"{float(plan) - float(logged):.3f}"
        if state == "skipped":
            left = "released"
        c.text(X0 + 484, ry + 10, left, "mono", ERROR_FG if left.startswith("−") else TEXT, anchor="ra")
        # budget bar
        if logged != "—":
            c.budget_bar(X0 + 498, ry + 8, 132, 8, float(plan), float(logged),
                         overrun=float(logged) > float(plan))
        else:
            c.text(X0 + 498, ry + 6, "released to the curve", "micro", MUTED)
        c.text(X0 + 638, ry + 10, str(lines), "mono", MUTED, anchor="ra")
        c.text(X0 + 652, ry + 4, outcome, "mono-b" if outcome != "—" else "mono",
               SUCCESS_FG if outcome.startswith("+") else (ERROR_FG if outcome.startswith("−") else MUTED))
        if outcome not in ("—", "released"):
            c.text(X0 + 652, ry + 20, f"{float(outcome.replace('+', '').replace('−', '-')) / 24:+.3f} d",
                   "micro", MUTED)
        ry += 46

    c.line(X0 + 16, H - 62, LX - 28, H - 62, fill=DIVIDER)
    c.text(X0 + 16, H - 52, "The outcome is printed once per finished sequence. An open sequence shows what it still owes.",
           "micro", MUTED)
    c.text(X0 + 16, H - 38, "Totals: outcome +1.250 h · +0.052 d · overrun 4.000 h · unplanned 7.500 h · released 3.000 h",
           "micro", DISABLED)

    # ------------------------------------------------------------- detail panel
    dx = LX
    dw = X1 - LX
    c.card(dx, ty, dw, H - ty - 30, r=8)
    c.text(dx + 16, ty + 13, "SEQUENCE 12 · THE FOUR LINES THAT SPEND IT", "eyebrow", DISABLED)
    c.text(dx + 16, ty + 30, 'Drill 12¼" 2,900–3,050 m', "h3", TEXT)
    c.text(dx + 16, ty + 48, 'hole section 12¼" · phase DRLPRO · planned 8.000 h · target 3,050 m', "micro", MUTED)

    # budget strip
    by = ty + 64
    c.rect(dx + 12, by, dw - 24, 62, fill="#F7FAFA", outline=DIVIDER, r=8)
    figures = [("PLANNED", "8.000"), ("LOGGED", "7.000"), ("LEFT", "1.000"), ("OVER PLAN", "0.000")]
    for i, (label, value) in enumerate(figures):
        fx = dx + 24 + i * ((dw - 40) / 4)
        c.text(fx, by + 12, label, "eyebrow", DISABLED)
        c.text(fx, by + 26, value, "h4", BRASS if label == "LOGGED" else TEXT)
    c.text(dx + dw - 24, by + 44, "88% spent · 1.000 h still owed, not a lead", "micro", MUTED, anchor="ra")

    # lines
    ly = by + 76
    c.text(dx + 16, ly, "LOGGED LINES", "eyebrow", DISABLED)
    c.text(dx + dw - 16, ly, "ALLOCATION · HOURS", "eyebrow", DISABLED, anchor="ra")
    lines = [
        ("Drill ahead, wash & ream", "3.000", "DDR-53 · 1.000 h · day 16", "PT", "confirmed"),
        ("Circulate hole clean", "1.500", "DDR-53 · 0.500 h · day 16", "PT", "confirmed"),
        ("Drill ahead 2,960–3,010 m", "2.000", "DDR-54 · 2.000 h · day 17", "PT", "confirmed"),
        ("Trip out of hole (cut short)", "0.500", "DDR-55 · 0.500 h · day 18", "PT", "draft"),
    ]
    yy = ly + 18
    for label, hrs, meta, alloc, state in lines:
        c.text(dx + 16, yy + 4, label, "body-s", TEXT)
        c.text(dx + 16, yy + 18, meta, "micro", MUTED)
        c.text(dx + dw - 16, yy + 4, f"{hrs} h", "mono-b", TEXT, anchor="ra")
        chipw = c.tw(state, "micro-b") + 12
        c.rect(dx + dw - 16 - chipw, yy + 15, chipw, 15,
               fill=SUCCESS_BD if state == "confirmed" else WARNING_BD, r=7.5)
        c.text(dx + dw - 16 - chipw + 6, yy + 22.6, state, "micro-b",
               SUCCESS_FG if state == "confirmed" else WARNING_FG, anchor="lm")
        yy += 38
    c.line(dx + 16, yy + 2, dx + dw - 16, yy + 2, fill=DIVIDER)
    c.text(dx + 16, yy + 10, "Drafts are shown on their own line and never enter the confirmed total.",
           "micro", DISABLED)

    # provenance
    py = yy + 34
    c.text(dx + 16, py, "IF THIS SEQUENCE RUNS OVER, WHERE WOULD THE LAG COME FROM?", "eyebrow", DISABLED)
    prov = [("planned overrun", "0.000 h", MUTED), ("slow progress (SP)", "0.000 h", BRASS),
            ("NPT", "0.000 h", ERROR_FG), ("UPA", "0.000 h", WARNING_FG)]
    for i, (label, value, colour) in enumerate(prov):
        c.rect(dx + 16, py + 18 + i * 22, 6, 6, fill=colour, r=1.5)
        c.text(dx + 28, py + 16 + i * 22, label, "micro", TEXT)
        c.text(dx + dw - 16, py + 16 + i * 22, value, "mono", MUTED, anchor="ra")
    c.text(dx + 28, py + 108, "Nothing here is inferred. NPT and UPA appear only when a line is allocated so.",
           "micro", MUTED)

    # what this row is telling you
    ry2 = py + 136
    c.rect(dx + 12, ry2, dw - 24, 96, fill=PRIMARY_SOFT, outline=PRIMARY_LINE, r=8)
    c.text(dx + 26, ry2 + 12, "READING THIS ROW", "eyebrow", PRIMARY)
    c.text(dx + 26, ry2 + 28, "1.000 h left  =  hours still owed on this sequence, not hours saved.", "micro", TEXT)
    c.text(dx + 26, ry2 + 42, "88% spent  =  burn. It is not a verdict and is never called a lead.", "micro", TEXT)
    c.text(dx + 26, ry2 + 56, "Finishing it at 7.000 h  =  outcome +1.000 h = +0.042 d, printed once, here.", "micro", TEXT)
    c.text(dx + 26, ry2 + 74, "The 0.500 h draft line is shown but excluded until the report is submitted.", "micro", MUTED)

    # actions
    c.line(dx + 12, H - 96, X1 - 12, H - 96, fill=DIVIDER)
    c.button(dx + 16, H - 84, "Mark finished", primary=True, h=26, f="micro-b", w=104)
    c.button(dx + 128, H - 84, "Skip", h=26, f="micro-b", w=56)
    c.button(dx + 192, H - 84, "Reopen a line's code", h=26, f="micro-b", w=136)
    c.text(dx + 16, H - 52, "Finishing asks for the confirmed actual hours, then prints the outcome in hours and days.",
           "micro", DISABLED)
    c.text(dx + 16, H - 40, "Closing needs ops-plan:update plus ops-report:review — unchanged by this rework.",
           "micro", DISABLED)

    c.save("17-sequence-ledger.png")


if __name__ == "__main__":
    figure_ledger()
