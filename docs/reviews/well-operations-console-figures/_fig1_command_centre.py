"""Figure 1 — the Operations command centre.

One page that answers the four questions the module exists for, with each answer
named for its own question (outcome · position · lag provenance · hours still owed)
and the programme strip carrying the state of every sequence.
"""

from _generate_console_mockups import (
    BRASS, BRASS_SOFT, C, CANVAS, DIVIDER, DISABLED, ERROR_BD, ERROR_FG, HOVER,
    INFO_BD, MUTED, PAPER, PRIMARY, PRIMARY_LINE, PRIMARY_SOFT, RAIL, SELECTED,
    SUCCESS_BD, SUCCESS_FG, TEXT, WARNING_BD, WARNING_FG, kpi, rule_note, shell,
)

X0 = 234
X1 = 1580


def fit(c, s, f, w):
    if c.tw(s, f) <= w:
        return s
    while s and c.tw(s + "…", f) > w:
        s = s[:-1]
    return s + "…"


def figure_command_centre():
    W, H = 1600, 990
    c = C(W, H, fill=CANVAS)
    shell(
        c,
        active="Command centre",
        title="Operations command centre",
        subtitle="ACHARA-EAST-4PH · drilling · baseline programme v3 (active) · through 16 Nov 2026 · day 18",
        buttons=[("Programme", False), ("Open today’s report", True)],
    )

    # ---------------------------------------------------------------- KPI row
    cards = [
        ("Sequence outcome", "+1.250", "h", "+0.052 d · lead", "success", "7 of 118 finished", [0.2, 0.5, 0.45, 0.7, 0.75, 0.9]),
        ("Schedule position", "−0.375", "d", "behind", "warning", "18.500 elapsed · 18.125 planned", [0.1, 0.2, 0.35, 0.3, 0.5, 0.22]),
        ("Lag, all sources", "11.500", "h", "−0.479 d", "error", "overrun 4.000 + unplanned 7.500", [0.9, 0.5, 0.65, 0.4, 0.55, 0.8]),
        ("Unplanned time", "7.500", "h", None, "warning", "", None),
        ("Hours still owed", "214.000", "h", "9.000 d", "brand", "14 open · 4 over plan", None),
    ]
    gap = 12
    cw = (X1 - X0 - gap * 4) / 5
    for i, (label, value, unit, delta, tone, note, spark) in enumerate(cards):
        x = X0 + i * (cw + gap)
        cw_ = cw
        kpi(c, x, 136, cw_, 94, label, value, unit, delta, tone, note, spark)
    # the fourth card states its own split on a second line
    c.text(X0 + 3 * (cw + gap) + 14, 136 + 78, "NPT 4.500 · UPA 2.500 · other 0.500", "micro", MUTED)

    # ------------------------------------------------------- programme strip
    px0, py0, pw, ph = X0, 250, 846, 300
    c.card(px0, py0, pw, ph)
    c.text(px0 + 16, py0 + 13, "PROGRAMME STRIP", "eyebrow", DISABLED, )
    c.text(px0 + 16 + c.tw("PROGRAMME STRIP", "eyebrow") + 8, py0 + 13, "· sequences 11–20 of 118", "micro", MUTED)
    c.text(px0 + pw - 16, py0 + 13, "axis · programme days 16.5 to 20.5", "micro", MUTED, anchor="ra")
    c.text(
        px0 + 16, py0 + 28,
        "planned 2,496.000 h · logged 1,412.000 h · 7 finished · 1 skipped · today 18.500 d",
        "body-s", MUTED,
    )

    rows = [
        # seq, label, cum_start, hours, logged, state, started, confirmed
        ("11", 'Drill 12¼" 2,700–2,900 m', 16.50, 40.0, 43.5, "over", True, True),
        ("12", 'Drill 12¼" 2,900–3,050 m', 18.17, 8.0, 7.0, "progress", True, True),
        ("13", 'Run 9⅝" casing', 18.50, 6.0, 2.5, "progress", True, True),
        ("14", "Cement job · slow progress", 18.75, 4.0, 6.0, "slow", True, True),
        ("15", "Trip in hole with BHA", 18.92, 7.0, 2.0, "progress", True, False),
        ("16", "Rig up cement unit", 19.21, 2.5, 0.0, "planned", False, False),
        ("17", "Displace to brine", 19.32, 3.0, 0.0, "planned", False, False),
        ("18", "Skipped · no cement head", 19.44, 3.0, 0.0, "skipped", False, False),
        ("19", "Circulate & condition mud", 19.57, 5.0, 0.0, "planned", False, False),
        ("20", "N/U BOP · function test", 19.78, 9.0, 0.0, "planned", False, False),
    ]
    gx, gw = px0 + 168, pw - 168 - 24
    day0, day1 = 16.5, 20.5
    scale = gw / (day1 - day0)
    y = py0 + 52
    rh = 23
    # today marker behind the bars
    tx = gx + (18.5 - day0) * scale
    c.line(tx, y - 6, tx, y + rh * len(rows) + 2, fill=BRASS, width=1)
    c.rect(tx - 26, py0 + 40, 52, 0, fill=PAPER)
    for seq, label, start, hours, logged, state, started, conf in rows:
        bar_x = gx + (start - day0) * scale
        bar_w = max(2.0, (hours / 24.0) * scale)
        c.text(px0 + 16, y + 6, seq, "mono", MUTED if state == "skipped" else TEXT)
        c.text(px0 + 40, y + 5, fit(c, label, "body-s", 126), "body-s",
               DISABLED if state == "skipped" else (TEXT if started else MUTED))
        # planned bar
        if state == "skipped":
            c.rect(bar_x, y + 3, bar_w, 13, fill=PAPER, outline=DISABLED, r=3)
            step = 4
            xx = bar_x + 1
            while xx < bar_x + bar_w - 1:
                c.line(xx, y + 15, min(xx + 3, bar_x + bar_w - 1), y + 4, fill=DISABLED, width=1)
                xx += step
        else:
            c.rect(bar_x, y + 3, bar_w, 13, fill="#DDE6E8", r=3)
            if logged > 0:
                frac = min(1.0, logged / hours)
                c.rect(bar_x, y + 3, max(2.0, bar_w * frac), 13,
                       fill=ERROR_FG if state == "over" else (BRASS if state == "slow" else PRIMARY), r=3)
                if logged > hours:
                    c.rect(bar_x + bar_w + 2, y + 1, 4, 17, fill=ERROR_FG, r=2)
        # right-hand state chip + figure
        chip_x = px0 + pw - 16
        if state == "over":
            c.text(chip_x, y + 5, "−3.500 h", "mono", ERROR_FG, anchor="ra")
        elif state == "slow":
            c.text(chip_x, y + 5, "−2.000 h", "mono", ERROR_FG, anchor="ra")
        elif state == "skipped":
            c.text(chip_x, y + 5, "3.000 h released", "mono", MUTED, anchor="ra")
        elif state == "progress":
            c.text(chip_x, y + 5, f"{hours - logged:.3f} h left", "mono", BRASS, anchor="ra")
        else:
            c.text(chip_x, y + 5, f"{hours:.3f} h", "mono", DISABLED, anchor="ra")
        y += rh
    # axis
    ay = py0 + ph - 26
    c.line(gx, ay, gx + gw, ay, fill=DIVIDER)
    for d in (16.5, 17.0, 17.5, 18.0, 18.5, 19.0, 19.5, 20.0):
        x = gx + (d - day0) * scale
        c.line(x, ay, x, ay + 4, fill=DIVIDER)
        if d != 20.0:
            c.text(x, ay + 7, f"{d:.1f}".rstrip("0").rstrip("."), "micro", DISABLED, anchor="ma")
    c.rect(gx + gw - 62, ay + 6, 62, 15, fill=BRASS_SOFT, outline="#E6CFA0", r=7)
    c.text(gx + gw - 31, ay + 13.6, "today 18.5 d", "micro-b", BRASS, anchor="mm")

    # ------------------------------------------------------------- today card
    tx0, ty0, tw, th = X0 + 846 + 12, 250, X1 - (X0 + 846 + 12), 300
    c.card(tx0, ty0, tw, th)
    c.text(tx0 + 16, ty0 + 13, "TODAY", "eyebrow", DISABLED)
    c.text(tx0 + 16 + c.tw("TODAY", "eyebrow") + 8, ty0 + 12, "16 Nov 2026 · DDR-55", "micro", MUTED)
    c.chip(tx0 + tw - 16 - 74, ty0 + 10, "Submitted", "success", dot=SUCCESS_FG)
    # hours split
    big = "23.750"
    c.text(tx0 + 16, ty0 + 34, big, "kpi-s", TEXT)
    c.text(tx0 + 16 + c.tw(big, "kpi-s") + 5, ty0 + 50, "h logged of 24.000", "body-s", MUTED)
    splits = [("PT", "18.250", PRIMARY), ("SP", "2.500", BRASS), ("NPT", "3.000", ERROR_FG), ("UPA", "0.000", MUTED)]
    bx = tx0 + 16
    for name, val, colour in splits:
        c.text(bx, ty0 + 70, name, "micro-b", colour)
        c.text(bx + c.tw(name, "micro-b") + 5, ty0 + 70, val, "mono", TEXT)
        bx += 84
    # completeness bar
    c.bar(tx0 + 16, ty0 + 92, tw - 32, 6, 23.75 / 24.0, PRIMARY)
    c.text(tx0 + 16, ty0 + 102, "period 24.000 h · tolerance 2 min · balanced", "micro", MUTED)
    c.text(tx0 + tw - 16, ty0 + 102, "9 lines · 1 uncoded", "micro", MUTED, anchor="ra")

    c.line(tx0 + 16, ty0 + 124, tx0 + tw - 16, ty0 + 124, fill=DIVIDER)
    c.text(tx0 + 16, ty0 + 134, "SUBMISSION READINESS", "eyebrow", DISABLED)
    checks = [
        ("Blocks reviewed", "9 of 9", "check"),
        ("Period balances", "23.750 / 24.000", "check"),
        ("Sequence codes on lines", "8 of 9 — 1 unplanned, reasoned", "warn"),
        ("Sequence over plan", "seq 11 over by 3.500 h · closed on submit", "info"),
    ]
    cy = ty0 + 152
    for label, val, kind in checks:
        if kind == "check":
            c.icon("check", tx0 + 22, cy + 6, 4.2, SUCCESS_FG, stroke=1.4)
        elif kind == "warn":
            c.icon("warn", tx0 + 22, cy + 6, 4.2, WARNING_FG, stroke=1.3)
        else:
            c.icon("clock", tx0 + 22, cy + 6, 4.2, MUTED, stroke=1.1)
        c.text(tx0 + 34, cy, label, "body-s", TEXT)
        c.text(tx0 + tw - 16, cy, fit(c, val, "micro", tw - 150), "micro", MUTED, anchor="ra")
        cy += 22
    c.text(tx0 + 16, ty0 + th - 22, "Approved by 2 of 3 steps · reviewer: J. Okonkwo", "micro", MUTED)

    # ---------------------------------------------------------- ledger table
    lx, ly, lw, lh = X0, 566, 846, 384
    c.card(lx, ly, lw, lh)
    c.text(lx + 16, ly + 13, "LEDGER BY SEQUENCE", "eyebrow", DISABLED)
    c.text(lx + 16 + c.tw("LEDGER BY SEQUENCE", "eyebrow") + 8, ly + 13, "· where the hours went", "micro", MUTED)
    c.text(lx + lw - 16, ly + 12, "Open the ledger", "micro-b", PRIMARY, anchor="ra")

    cols = [
        ("SEQ", 16, 28, "l"),
        ("ACTIVITY", 46, 300, "l"),
        ("PLAN", 356, 62, "r"),
        ("LOGGED", 424, 62, "r"),
        ("LEFT", 492, 62, "r"),
        ("OUTCOME", 560, 74, "r"),
        ("STATE", 640, 186, "l"),
    ]
    hy = ly + 38
    for name, dx, _, _ in cols:
        c.text(lx + dx, hy, name, "eyebrow", DISABLED)
    c.line(lx + 16, hy + 14, lx + lw - 16, hy + 14, fill=DIVIDER)

    ledger = [
        ("11", 'Drill 12¼" 2,700–2,900 m', "40.000", "43.500", "−3.500", "—", "over plan", "error"),
        ("12", 'Drill 12¼" 2,900–3,050 m', "8.000", "7.000", "1.000", "—", "in progress · 88%", "info"),
        ("13", 'Run 9⅝" casing', "6.000", "2.500", "3.500", "—", "in progress · 42%", "info"),
        ("14", "Cement job", "4.000", "6.000", "−2.000", "—", "over plan · slow progress", "warning"),
        ("15", "Trip in hole with BHA", "7.000", "2.000", "5.000", "—", "in progress · 29%", "info"),
        ("16", "Rig up cement unit", "2.500", "—", "2.500", "—", "not started", "muted"),
        ("18", "Skipped · no cement head", "3.000", "—", "released", "—", "skipped · not needed", "muted"),
        ("20", "N/U BOP · function test", "9.000", "3.000", "6.000", "—", "in progress · 33%", "info"),
    ]
    ry = hy + 22
    for i, (seq, label, plan, logged, left, outcome, state, tone) in enumerate(ledger):
        if i == 1:
            c.rect(lx + 8, ry - 3, lw - 16, 25, fill=SELECTED, r=6)
            c.rect(lx + 8, ry - 3, 2.5, 25, fill=PRIMARY, r=1)
        c.text(lx + 16, ry + 5, seq, "mono", TEXT)
        c.text(lx + 46, ry + 5, fit(c, label, "body-s", 300), "body-s", TEXT)
        c.text(lx + 418, ry + 5, plan, "mono", MUTED, anchor="ra")
        c.text(lx + 486, ry + 5, logged, "mono", MUTED, anchor="ra")
        c.text(lx + 554, ry + 5, left, "mono", ERROR_FG if left.startswith("−") else TEXT, anchor="ra")
        c.text(lx + 634, ry + 5, outcome, "mono", MUTED, anchor="ra")
        fg, bg, bd = {
            "error": (ERROR_FG, "#FBECEB", ERROR_BD),
            "warning": (WARNING_FG, "#FAF3E4", WARNING_BD),
            "info": (PRIMARY, PRIMARY_SOFT, PRIMARY_LINE),
            "muted": (MUTED, "#EEF3F4", "#DDE6E8"),
        }[tone]
        c.chip(lx + 640, ry + 1, state, "neutral", h=16)
        fg2 = fg
        # repaint text in the tone's colour over the neutral chip
        c.rect(lx + 640, ry + 1, c.tw(state, "micro-b") + 14, 16, fill=bg, outline=bd, r=8)
        c.text(lx + 647, ry + 9.2, state, "micro-b", fg2, anchor="lm")
        ry += 26

    c.line(lx + 16, ly + lh - 34, lx + lw - 16, ly + lh - 34, fill=DIVIDER)
    c.text(lx + 16, ly + lh - 24, "A finished sequence carries the outcome once. An open one owes hours — it is never a lead.",
           "micro", MUTED)
    c.text(lx + lw - 16, ly + lh - 24, "1,412.000 h logged of 2,496.000 planned", "micro", MUTED, anchor="ra")

    # ------------------------------------------------------------ lag card
    gx0, gy0, gw_, gh = X0 + 846 + 12, 566, X1 - (X0 + 846 + 12), 384
    c.card(gx0, gy0, gw_, gh)
    c.text(gx0 + 16, gy0 + 13, "WHAT THE LAG IS MADE OF", "eyebrow", DISABLED)
    c.text(gx0 + 16, gy0 + 30, "11.500 h = −0.479 d · every hour once", "body-s", MUTED)

    buckets = [
        ("Planned overrun", 4.000, ERROR_FG, "seq 11, 14 finished over plan"),
        ("NPT", 4.500, "#B4433A", "allocated by the engineer"),
        ("UPA", 2.500, BRASS, "allocated by the engineer"),
        ("Other unplanned", 0.500, MUTED, "no allocation chosen"),
    ]
    total = sum(b[1] for b in buckets)
    barw = gw_ - 32
    by = gy0 + 58
    bx = gx0 + 16
    for name, val, colour, _ in buckets:
        seg = barw * val / total
        c.rect(bx, by, max(1.2, seg - 1.5), 16, fill=colour, r=2)
        bx += seg
    ly2 = by + 30
    for name, val, colour, note in buckets:
        c.rect(gx0 + 16, ly2 + 4, 8, 8, fill=colour, r=2)
        c.text(gx0 + 30, ly2, name, "body-s", TEXT)
        c.text(gx0 + gw_ - 16, ly2, f"{val:.3f} h", "mono", TEXT, anchor="ra")
        c.text(gx0 + 30, ly2 + 14, note, "micro", MUTED)
        ly2 += 38

    c.line(gx0 + 16, ly2 + 2, gx0 + gw_ - 16, ly2 + 2, fill=DIVIDER)
    c.text(gx0 + 16, ly2 + 12, "SLOW PROGRESS (a label, not a bucket)", "eyebrow", DISABLED)
    c.text(gx0 + 16, ly2 + 27, "2.500 h of the 4.000 h overrun is flagged SP. The size of the lag does not", "micro", MUTED)
    c.text(gx0 + 16, ly2 + 40, "change; only the reason does. NPT and UPA are never inferred.", "micro", MUTED)
    c.chip(gx0 + 16, ly2 + 58, "planned overrun 4.000 + unplanned 7.500 = 11.500 h", "brand")

    c.save("11-command-centre.png")


if __name__ == "__main__":
    figure_command_centre()
