"""Figure 3 — assigning a line to a sequence, with the budget on screen.

Not a dialog: the picker takes the full width of the report page, keeps the selected
line in view on the left, and prints the five figures per candidate sequence —
planned, logged, left before, this line, left after — plus a sentence that says the
result in words before anything is written.
"""

from _generate_console_mockups import (
    BRASS, BRASS_SOFT, C, CANVAS, DIVIDER, DISABLED, ERROR_BD, ERROR_FG, HOVER,
    INFO_BD, MUTED, PAPER, PRIMARY, PRIMARY_LINE, PRIMARY_SOFT, SELECTED,
    SUCCESS_BD, SUCCESS_FG, TEXT, WARNING_BD, WARNING_FG, shell,
)

X0 = 234
X1 = 1580


def fit(c, s, f, w):
    if c.tw(s, f) <= w:
        return s
    while s and c.tw(s + "…", f) > w:
        s = s[:-1]
    return s + "…"


CODES = [
    # seq, description, hole, plan, logged, state, disabled_reason
    ("11", 'Drill 12¼" 2,700–2,900 m', '12¼"', 40.0, 43.5, "over plan", None),
    ("12", 'Drill 12¼" 2,900–3,050 m', '12¼"', 8.0, 7.0, "in progress", None),
    ("13", 'Run 9-5/8" casing to 2,960 m', "9-5/8\"", 6.0, 2.5, "in progress", None),
    ("14", "Cement job · lead & tail slurry", "9-5/8\"", 4.0, 6.0, "over plan · slow progress", None),
    ("15", "Trip in hole with 12¼\" BHA", '12¼"', 7.0, 2.0, "in progress", None),
    ("16", "Rig up cement unit", "9-5/8\"", 2.5, 0.0, "not started", None),
    ("17", "Displace to brine", "9-5/8\"", 3.0, 0.0, "not started", None),
    ("18", "No cement head available", "9-5/8\"", 3.0, 0.0, "skipped", "skipped · 3.000 h released to the curve"),
    ("19", "Circulate & condition mud", "9-5/8\"", 5.0, 0.0, "not started", None),
    ("20", "N/U BOP · function test", "9-5/8\"", 9.0, 3.0, "in progress", None),
    ("07", "Make up 16\" directional BHA", '16"', 5.5, 5.5, "finished", "finished 16 Nov · reopen it first"),
]


def figure_assignment():
    W, H = 1600, 990
    c = C(W, H, fill=CANVAS)
    shell(
        c,
        active="Daily reports",
        title="Assign a sequence · 1 line · 1.500 h",
        subtitle="Daily report DDR-55 · 16 Nov 2026 · the sequence is a budget: every line spends it, and what is left stays on the sequence",
        buttons=[("Cancel", False), ("Assign 1.500 h to sequence 12", True)],
    )

    # ---------------------------------------------------------- context strip
    cy = 132
    c.card(X0, cy, X1 - X0, 66, r=8)
    c.text(X0 + 16, cy + 10, "THE LINE THIS APPLIES TO", "eyebrow", DISABLED)
    c.text(X0 + 16, cy + 26, 'Trip out of hole with 12¼" BHA', "h3", TEXT)
    c.text(X0 + 16, cy + 46, "08:15–09:45 · 1.500 h · allocation PT · currently coded to sequence 12", "micro", MUTED)
    c.line(X0 + 440, cy + 12, X0 + 440, cy + 54, fill=DIVIDER)
    facts = [("THIS LINE", "1.500 h"), ("AFTER ASSIGNING", "sequence 12 at 8.000 h"), ("CHANGES", "nothing until you apply")]
    fx = X0 + 464
    for label, value in facts:
        c.text(fx, cy + 16, label, "eyebrow", DISABLED)
        c.text(fx, cy + 32, value, "body-s", TEXT)
        fx += 250

    # ----------------------------------------------------------- left: filter
    ly = 212
    c.card(X0, ly, X1 - X0, 700, r=8)

    # filter row
    c.rect(X0 + 16, ly + 14, 300, 28, fill=PAPER, outline=PRIMARY_LINE, r=6)
    c.icon("search", X0 + 32, ly + 28, 4.4, DISABLED, stroke=1.2)
    c.text(X0 + 44, ly + 28, "Search 12, casing, cement…", "body-s", DISABLED, anchor="lm")
    # segmented control: open / finished / skipped
    segs = [("Open · 14", True), ("Finished · 7", False), ("Skipped · 1", False)]
    sx = X0 + 328
    for label, on in segs:
        w = c.tw(label, "micro-b") + 22
        c.rect(sx, ly + 14, w, 28, fill=PRIMARY_SOFT if on else PAPER, outline=PRIMARY_LINE if on else DIVIDER, r=6)
        c.text(sx + w / 2, ly + 28, label, "micro-b", PRIMARY if on else MUTED, anchor="mm")
        sx += w + 6
    c.text(X0 + 720, ly + 28, "Grouped by hole section · phase", "micro", MUTED, anchor="lm")
    c.text(X1 - 32, ly + 22, "SORT", "eyebrow", DISABLED, anchor="ra")
    c.text(X1 - 32, ly + 34, "programme order", "micro-b", TEXT, anchor="ra")

    # header
    hy = ly + 56
    heads = [
        ("SEQ", 16, "l"), ("ACTIVITY", 52, "l"), ("PLANNED", 640, "r"),
        ("LOGGED", 716, "r"), ("LEFT BEFORE", 806, "r"), ("THIS LINE", 900, "r"),
        ("LEFT AFTER", 1000, "r"), ("SPEND", 1040, "l"),
    ]
    for name, dx, anchor in heads:
        if anchor == "r":
            c.text(X0 + dx, hy, name, "eyebrow", DISABLED, anchor="ra")
        else:
            c.text(X0 + dx, hy, name, "eyebrow", DISABLED)
    c.line(X0 + 16, hy + 15, X1 - 16, hy + 15, fill=DIVIDER)

    ry = hy + 22
    rh = 40
    for i, (seq, desc, hole, plan, logged, state, disabled) in enumerate(CODES):
        sel = seq == "12"
        if sel:
            c.rect(X0 + 8, ry - 4, X1 - X0 - 16, rh - 2, fill=SELECTED, r=7)
            c.rect(X0 + 8, ry - 4, 3, rh - 2, fill=PRIMARY, r=1.5)
        disabled_row = disabled is not None
        base = DISABLED if disabled_row else TEXT
        c.text(X0 + 16, ry + 12, seq, "mono-b", base)
        c.text(X0 + 52, ry + 4, fit(c, desc, "body-s", 470), "body-s", base)
        note, note_fg = "", DISABLED
        if sel:
            note, note_fg = "under the pointer — assigning would overrun this sequence by 0.500 h", ERROR_FG
        elif not disabled_row and seq in ("11", "14"):
            note, note_fg = "already over plan — a further line deepens it, it does not create it", ERROR_FG
        elif not disabled_row and seq in ("13", "15", "20", "16") and 0 <= plan - logged - 1.5 < 1.0:
            note, note_fg = "this would leave under an hour on the sequence", BRASS
        elif disabled:
            note, note_fg = disabled, (WARNING_FG if "skipped" in disabled else DISABLED)
        c.text(X0 + 52, ry + 20, note or hole, "micro", note_fg)
        c.text(X0 + 640, ry + 8, f"{plan:.3f}", "mono", MUTED, anchor="ra")
        c.text(X0 + 716, ry + 8, f"{logged:.3f}" if logged else "—", "mono", MUTED, anchor="ra")

        if state == "skipped":
            c.text(X0 + 806, ry + 8, "released", "mono", MUTED, anchor="ra")
            c.text(X0 + 1000, ry + 8, "—", "mono", DISABLED, anchor="ra")
        else:
            left = plan - logged
            c.text(X0 + 806, ry + 8, f"{left:.3f}", "mono", ERROR_FG if left < 0 else TEXT, anchor="ra")

        this_line = sel or (not disabled_row and state != "skipped")
        if not this_line:
            c.text(X0 + 900, ry + 8, "—", "mono", DISABLED, anchor="ra")
        elif sel:
            c.rect(X0 + 868, ry + 3, 64, 22, fill=PAPER, outline=PRIMARY, r=5)
            c.text(X0 + 900, ry + 14.4, "1.500", "mono-b", PRIMARY, anchor="mm")
        else:
            c.text(X0 + 900, ry + 8, "1.500", "mono", MUTED, anchor="ra")

        # left after, only for the row in focus
        if sel:
            after = plan - logged - 1.5
            c.text(X0 + 1000, ry + 8, f"{after:.3f}", "mono-b", ERROR_FG, anchor="ra")
        elif not disabled_row and seq in ("11", "14"):
            after = plan - logged - 1.5
            c.text(X0 + 1000, ry + 8, f"{after:.3f}", "mono", ERROR_FG if after < 0 else MUTED, anchor="ra")
        elif not disabled_row and seq in ("13", "15", "20", "16"):
            after = plan - logged - 1.5
            c.text(X0 + 1000, ry + 8, f"{after:.3f}", "mono", MUTED, anchor="ra")
            if after < 1.0 and after >= 0:
                c.text(X0 + 1044, ry + 8, "nearly spent", "micro", BRASS)
        else:
            c.text(X0 + 1000, ry + 8, "—", "mono", DISABLED, anchor="ra")

        # spend bar: logged in brass, this line's share in brand, overrun in red
        if state != "skipped":
            over = (plan - logged - (1.5 if this_line else 0.0)) < 0
            c.budget_bar(X0 + 1040, ry + 9, 168, 7, plan, logged,
                         assigned=1.5 if this_line else 0.0, overrun=over)
            if plan and logged > plan:
                c.text(X0 + 1216, ry + 8, f"{100 * (logged - plan) / plan:.0f}% over", "micro", ERROR_FG)
            elif plan:
                c.text(X0 + 1216, ry + 8, f"{100 * logged / plan:.0f}% logged", "micro",
                       ERROR_FG if sel else MUTED)
        else:
            c.text(X0 + 1040, ry + 8, "hours already released to the schedule curve", "micro", MUTED)
        if i < len(CODES) - 1:
            c.line(X0 + 16, ry + rh - 6, X1 - 16, ry + rh - 6, fill="#EDF1F2")
        ry += rh

    # ------------------------------------------------- before-you-write card
    py = ry + 6
    c.rect(X0 + 16, py, X1 - X0 - 32, 74, fill=PRIMARY_SOFT, outline=PRIMARY_LINE, r=8)
    c.text(X0 + 30, py + 10, "BEFORE YOU APPLY", "eyebrow", PRIMARY)
    c.text(X0 + 30, py + 24,
           "Sequence 12 · 8.000 h planned · 7.000 h logged · this line 1.500 h gives 8.500 h logged, 0.500 h over plan.",
           "body-m", TEXT)
    c.text(X0 + 30, py + 42,
           "The overrun stays “over plan, still open” until you mark the sequence finished. It is never a lead, and it is not",
           "micro", MUTED)
    c.text(X0 + 30, py + 54,
           "NPT or UPA unless you allocate the excess that way on the line — slow progress is a reason, not a second number.",
           "micro", MUTED)

    c.text(X0 + 16, py + 88, "Nothing is written until you apply. A skipped or finished sequence is disabled with its reason.",
           "micro", DISABLED)
    c.text(X1 - 16, py + 88, "Enter applies to the focused row · Esc cancels", "micro", DISABLED, anchor="ra")

    c.save("13-assignment-budget.png")


if __name__ == "__main__":
    figure_assignment()
