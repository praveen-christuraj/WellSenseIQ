"""Figure 5 — the calculation, on one page, with the worked example that produced
the confusion: sequence 12 at 8.000 h, 3.000 h then 4.000 h, 1.000 h carried forward.
"""

from _generate_console_mockups import (
    BRASS, BRASS_SOFT, C, CANVAS, DIVIDER, DISABLED, ERROR_BD, ERROR_FG, HOVER,
    INFO_BD, MUTED, PAPER, PRIMARY, PRIMARY_LINE, PRIMARY_SOFT, SELECTED,
    SUCCESS_BD, SUCCESS_FG, TEXT, WARNING_BD, WARNING_FG, px, shell,
)

X0 = 234
X1 = 1580


def figure_model():
    W, H = 1600, 990
    c = C(W, H, fill=CANVAS)
    shell(
        c,
        active="Timeline & ledger",
        title="How lead and lag are calculated",
        subtitle="Sequence codes · carried-forward budgets · skip dispositions · lag provenance · every figure on this page is produced by one function",
        buttons=[("Export this page", False), ("Read the settings", True)],
    )

    # ------------------------------------------------------- the three rules
    rules = [
        ("1 · THE SEQUENCE IS A BUDGET",
         "balance = planned - sum of every logged hour",
         "The remainder stays on its own sequence until it is finished or skipped. It is never moved to “the next” one."),
        ("2 · ONLY A FINISHED SEQUENCE HAS AN OUTCOME",
         "outcome = planned - logged",
         "positive = lead · negative = lag · days = hours ÷ 24. An open sequence owes hours; it is never 88 h early."),
        ("3 · LAG HAS FOUR SOURCES, AND AN HOUR IS NEVER COUNTED TWICE",
         "overrun + SP + NPT + UPA",
         "SP is a label on hours already in the lag. NPT and UPA exist only where the engineer allocated them."),
    ]
    gap = 12
    rw = (X1 - X0 - gap * 2) / 3
    for i, (title, formula, body) in enumerate(rules):
        x = X0 + i * (rw + gap)
        c.card(x, 132, rw, 116, r=8)
        c.text(x + 14, 144, title, "eyebrow", DISABLED)
        c.text(x + 14, 160, formula, "mono", PRIMARY)
        # wrap body
        words = body.split()
        line, ly = "", 176
        for word in words:
            trial = (line + " " + word).strip()
            if c.tw(trial, "micro") > rw - 28:
                c.text(x + 14, ly, line, "micro", MUTED)
                ly += 12
                line = word
            else:
                line = trial
        c.text(x + 14, ly, line, "micro", MUTED)

    # ---------------------------------------------------- worked example left
    lx, ly0, lw, lh = X0, 264, 836, 268
    c.card(lx, ly0, lw, lh, r=8)
    c.text(lx + 16, ly0 + 14, "WORKED EXAMPLE · THE CASE FROM THE REQUEST", "eyebrow", DISABLED)
    c.text(lx + 16, ly0 + 30, "Sequence 12 has 8.000 h planned. Three lines are logged against it on three days.", "body-s", MUTED)

    steps = [
        ("Day 1", "Drill ahead & ream", "3.000", "5.000", "3.000 of 8.000 spent", 3 / 8, BRASS),
        ("Day 1", "Circulate & condition", "4.000", "1.000", "1.000 h carried forward", 7 / 8, BRASS),
        ("Day 2", "next line goes to sequence 14", "—", "1.000", "stays on seq 12 — nothing moves", 7 / 8, BRASS),
        ("Day 3", "seq 12 marked finished", "—", "+1.000", "lead +1.000 h = +0.042 d", 1.0, SUCCESS_FG),
    ]
    sy = ly0 + 52
    for i, (when, label, hours, bal, note, frac, colour) in enumerate(steps):
        c.text(lx + 16, sy + 3, when, "micro-b", DISABLED)
        c.text(lx + 62, sy, label, "body-s", TEXT)
        if hours != "—":
            c.text(lx + 372, sy, f"{hours} h", "mono", TEXT, anchor="ra")
        c.text(lx + 440, sy, f"{bal} h", "mono-b", colour, anchor="ra")
        c.text(lx + 456, sy, note, "micro", MUTED)
        c.rect(lx + lw - 150, sy + 4, 134, 7, fill=DIVIDER, r=3.5)
        c.rect(lx + lw - 150, sy + 4, max(1.0, 134 * frac), 7, fill=colour, r=3.5)
        sy += 26

    c.line(lx + 16, sy + 4, lx + lw - 16, sy + 4, fill=DIVIDER)
    c.text(lx + 16, sy + 14, "The three numbers this page never mixes", "micro-b", TEXT)
    trio = [
        ("BUDGET (what is left)", "1.000 h", "answers “does this line fit?”", TEXT),
        ("OUTCOME (did the work cost what was allowed)", "+1.000 h · +0.042 d", "one verdict per finished sequence", SUCCESS_FG),
        ("POSITION (where the well is today)", "−0.375 d", "a different question, never added to either", WARNING_FG),
    ]
    tx = lx + 16
    for label, value, note, colour in trio:
        c.text(tx, sy + 30, label, "eyebrow", DISABLED)
        c.text(tx, sy + 44, value, "h4", colour)
        c.text(tx, sy + 62, note, "micro", MUTED)
        tx += lw / 3 - 10

    # ------------------------------------------------ carried-forward right
    rx = lx + lw + 12
    rw2 = X1 - rx
    c.card(rx, ly0, rw2, lh, r=8)
    c.text(rx + 16, ly0 + 14, "WHAT “CARRIED FORWARD” LOOKS LIKE ON SCREEN", "eyebrow", DISABLED)
    c.text(rx + 16, ly0 + 30, "Every sequence shows its own balance, and the picker shows it before you write.", "micro", MUTED)

    bars = [
        ("11", 40.0, 43.5, 0.0, "over plan by 3.500 h"),
        ("12", 8.0, 7.0, 2.0, "1.000 left + this line 2.000 = 1.000 h over"),
        ("13", 6.0, 2.5, 0.0, "3.500 h left"),
        ("14", 4.0, 6.0, 0.0, "over plan by 2.000 h · slow progress"),
    ]
    by = ly0 + 52
    for seq, plan, logged, line, note in bars:
        c.text(rx + 16, by + 2, seq, "mono-b", TEXT)
        status = {"11": "over plan", "12": "in progress", "13": "in progress", "14": "over plan · SP"}[seq]
        c.text(rx + 40, by + 3, status, "micro", DISABLED)
        track_x, track_w = rx + 84, rw2 - 100
        c.rect(track_x, by + 4, track_w, 9, fill=DIVIDER, r=4.5)
        fl = min(1.0, logged / plan)
        c.rect(track_x, by + 4, max(1.0, track_w * fl), 9,
               fill=ERROR_FG if logged > plan else BRASS, r=4.5)
        if line:
            c.rect(track_x + track_w * fl, by + 4,
                   max(1.0, min(track_w * (1 - fl), track_w * line / plan)), 9, fill=PRIMARY, r=4.5)
        c.text(rx + 16, by + 18, note, "micro", ERROR_FG if "over" in note else MUTED)
        by += 40

    c.line(rx + 16, by + 6, rx + rw2 - 16, by + 6, fill=DIVIDER)
    c.text(rx + 16, by + 16, "KEY", "eyebrow", DISABLED)
    for i, (label, colour) in enumerate([("logged, inside plan", BRASS), ("this line", PRIMARY), ("over plan", ERROR_FG)]):
        c.rect(rx + 16 + i * 132, by + 32, 8, 8, fill=colour, r=2)
        c.text(rx + 28 + i * 132, by + 31, label, "micro", MUTED)

    # ---------------------------------------------- four sources of lag row
    fy = 552
    c.text(X0, fy, "WHERE THE LAG COMES FROM — FOUR SOURCES, EACH WITH ITS OWN OWNER", "eyebrow", DISABLED)
    src = [
        ("Planned overrun", "inferred from hours", "A 10.000 h activity closed at 12.000 h. No NPT, no UPA, no cause — the work simply took longer.",
         "−2.000 h", ERROR_FG, "error"),
        ("Slow progress (SP)", "allocated by the engineer", "The same 2.000 h, flagged SP. The lag stays 2.000 h; the reason becomes “slow progress”.",
         "2.000 h of it", BRASS, "brass"),
        ("NPT", "allocated by the engineer", "Rig repair, wait on weather, third-party delay. Never inferred from a narrative.",
         "user statement", ERROR_FG, "error"),
        ("UPA / other unplanned", "allocated by the engineer", "Work with no sequence code. It raises actual hours while planned hours stay put, so it can only lag.",
         "7.500 h", WARNING_FG, "warning"),
    ]
    gap = 12
    cw = (X1 - X0 - gap * 3) / 4
    for i, (title, owner, body, figure, colour, tone) in enumerate(src):
        x = X0 + i * (cw + gap)
        c.card(x, fy + 16, cw, 150, r=8)
        c.text(x + 14, fy + 28, title.upper(), "eyebrow", DISABLED)
        c.chip(x + 14, fy + 42, owner, "brand" if "engineer" in owner else "neutral", h=16)
        words = body.split()
        line, ly = "", fy + 70
        for word in words:
            trial = (line + " " + word).strip()
            if c.tw(trial, "micro") > cw - 28:
                c.text(x + 14, ly, line, "micro", MUTED)
                ly += 12
                line = word
            else:
                line = trial
        c.text(x + 14, ly, line, "micro", MUTED)
        c.text(x + 14, fy + 136, figure, "mono-b", colour)

    # ------------------------------------------------------ decomposition
    dy = 730
    c.card(X0, dy, X1 - X0, 212, r=8)
    c.text(X0 + 16, dy + 14, "THE DECOMPOSITION — ONE ARITHMETIC, PRINTED EVERYWHERE", "eyebrow", DISABLED)
    c.text(X0 + 16, dy + 30, "Every logged hour belongs to exactly one line, one allocation and one sequence (or none).", "micro", MUTED)

    # equation
    eq_y = dy + 54
    terms = [
        ("realised", "outcome", TEXT, 130),
        ("=", "", DISABLED, 24),
        ("lead", "finished under plan", SUCCESS_FG, 96),
        ("−", "", DISABLED, 20),
        ("planned overrun", "finished over plan", ERROR_FG, 132),
        ("−", "", DISABLED, 20),
        ("unplanned", "NPT + UPA + other", WARNING_FG, 152),
    ]
    ex = X0 + 16
    for label, note, colour, w in terms:
        if label in ("=", "−"):
            c.text(ex, eq_y + 4, label, "kpi-s", DISABLED)
        else:
            c.text(ex, eq_y, label, "h3", colour)
            if note:
                c.text(ex, eq_y + 20, note, "micro", MUTED)
        ex += w

    c.line(X0 + 16, dy + 108, X1 - 16, dy + 108, fill=DIVIDER)

    # numbers belong to the live example
    cols = [
        ("REALISED OUTCOME", "+1.250 h", "+0.052 d", "7 finished sequences", SUCCESS_FG),
        ("PLANNED OVERRUN", "4.000 h", "−0.167 d", "seq 11 and 14", ERROR_FG),
        ("UNPLANNED", "7.500 h", "−0.313 d", "NPT 4.500 · UPA 2.500 · other 0.500", WARNING_FG),
        ("OF WHICH SP", "2.500 h", "a label only", "inside the 4.000 h overrun", BRASS),
    ]
    cw2 = (X1 - X0 - 32) / 4
    for i, (label, value, unit, note, colour) in enumerate(cols):
        x = X0 + 16 + i * cw2
        c.text(x, dy + 120, label, "eyebrow", DISABLED)
        c.text(x, dy + 136, value, "kpi-s", colour)
        c.text(x + c.tw(value, "kpi-s") + 6, dy + 152, unit, "body-s", MUTED)
        c.text(x, dy + 172, note, "micro", MUTED)
        if i:
            c.line(x - 12, dy + 118, x - 12, dy + 182, fill=DIVIDER)

    c.text(X0 + 16, dy + 194,
           "±0.001 h is the stored precision: three decimals everywhere, so two screens can never disagree about the same hour.",
           "micro", DISABLED)

    c.save("15-calculation-model.png")


if __name__ == "__main__":
    figure_model()
