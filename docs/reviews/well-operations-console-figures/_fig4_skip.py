"""Figure 4 — the programme page: marking a sequence skipped, with all three
meanings of *skipped* and their arithmetic printed before anything is written.
"""

from _generate_console_mockups import (
    BRASS, BRASS_SOFT, C, CANVAS, DIVIDER, DISABLED, ERROR_BD, ERROR_FG, HOVER,
    INFO_BD, MUTED, PAPER, PRIMARY, PRIMARY_LINE, PRIMARY_SOFT, SELECTED,
    SUCCESS_BD, SUCCESS_FG, TEXT, WARNING_BD, WARNING_FG, px, shell,
)

X0 = 234
X1 = 1580
MX = 1000  # decision board origin


def fit(c, s, f, w):
    if c.tw(s, f) <= w:
        return s
    while s and c.tw(s + "…", f) > w:
        s = s[:-1]
    return s + "…"


def figure_skip():
    W, H = 1600, 990
    c = C(W, H, fill=CANVAS)
    shell(
        c,
        active="Programme",
        title="Programme v3 · sequence register",
        subtitle="ACHARA-EAST-4PH · drilling · active · 118 activities · 2,496.000 planned hours · 104.000 days",
        buttons=[("Export CSV", False), ("New version", True)],
    )

    # ------------------------------------------------------------ left: strip
    c.card(X0, 132, MX - X0 - 12, 300, r=8)
    c.text(X0 + 16, 144, "THE LAST FOUR SEQUENCES", "eyebrow", DISABLED)
    c.text(X0 + 16, 160, "planned 15.500 h · logged 12.500 h · 3 done · 1 not done", "micro", MUTED)
    c.text(MX - 28, 144, "today 18.5 d", "micro-b", BRASS, anchor="ra")

    rows = [
        ("15", "Trip in hole with 12¼\" BHA", "done", "7.000 h planned · 7.000 h logged · 0.000 h", SUCCESS_FG, SUCCESS_BD),
        ("16", "Displace to brine", "done", "3.000 h planned · 2.500 h logged · +0.500 h lead", SUCCESS_FG, SUCCESS_BD),
        ("17", "Rig up cement unit", "done", "2.500 h planned · 3.000 h logged · −0.500 h lag", ERROR_FG, ERROR_BD),
        ("18", "No cement head available", "now deciding", "3.000 h planned · 0.000 h logged · skipped?", WARNING_FG, WARNING_BD),
    ]
    y = 186
    for seq, label, state, detail, fg, bd in rows:
        active = state == "now deciding"
        if active:
            c.rect(X0 + 8, y - 6, MX - X0 - 28, 58, fill=WARNING_BG if False else "#FDFAF3", outline=bd, r=7)
        c.text(X0 + 20, y + 4, seq, "mono-b", TEXT)
        c.text(X0 + 44, y + 4, fit(c, label, "body-s", 320), "body-s", TEXT)
        c.chip(X0 + 44, y + 20, state, "success" if state == "done" else "warning", h=16)
        c.text(MX - 40, y + 4, detail, "micro", fg, anchor="ra")
        # bar
        bx, bw = X0 + 44, MX - X0 - 110
        if state == "done":
            c.rect(bx, y + 40, bw, 5, fill=DIVIDER, r=2.5)
            frac = {"15": 1.0, "16": 2.5 / 3.0, "17": 1.0}[seq]
            c.rect(bx, y + 40, bw * frac, 5, fill=SUCCESS_FG if seq != "17" else ERROR_FG, r=2.5)
        else:
            for k in range(int(bw // 6)):
                c.line(bx + k * 6, y + 45, bx + k * 6 + 3.4, y + 39, fill=DISABLED, width=1)
            c.line(bx, y + 45, bx + bw, y + 45, fill=DISABLED)
        y += 62


    # ------------------------------------------------------- left: register
    c.card(X0, 444, MX - X0 - 12, 500, r=8)
    c.text(X0 + 16, 456, "SEQUENCE REGISTER", "eyebrow", DISABLED)
    c.text(X0 + 16, 472, "one row per programme activity · the outcome appears once, when it is finished",
           "micro", MUTED)

    heads = [("SEQ", 16, "la"), ("ACTIVITY", 46, "la"), ("PLAN", 372, "ra"),
             ("LOGGED", 428, "ra"), ("LEFT", 482, "ra"), ("STATE", 496, "la")]
    hy = 494
    for name, dx, anchor in heads:
        c.text(X0 + dx, hy, name, "eyebrow", DISABLED, anchor=anchor)
    c.line(X0 + 16, hy + 14, MX - 28, hy + 14, fill=DIVIDER)

    reg = [
        ("11", 'Drill 12¼" 2,700–2,900 m', "40.000", "43.500", "−3.500", "finished · over plan", "error"),
        ("12", 'Drill 12¼" 2,900–3,050 m', "8.000", "7.000", "1.000", "in progress · 88%", "brand"),
        ("13", 'Run 9-5/8" casing', "6.000", "2.500", "3.500", "in progress · 42%", "brand"),
        ("14", "Cement job", "4.000", "6.000", "−2.000", "finished · over plan · SP", "error"),
        ("15", "Trip in hole with BHA", "7.000", "7.000", "0.000", "finished · awaiting close", "warning"),
        ("16", "Displace to brine", "3.000", "2.500", "0.500", "finished · lead 0.500", "success"),
        ("17", "Rig up cement unit", "2.500", "3.000", "−0.500", "finished · lag 0.500", "error"),
        ("18", "No cement head available", "3.000", "—", "released", "skipping now · option A", "warning"),
        ("19", "Circulate & condition mud", "5.000", "—", "5.000", "not started", "muted"),
        ("20", "N/U BOP · function test", "9.000", "3.000", "6.000", "in progress · 33%", "brand"),
    ]
    ry = hy + 22
    for i, (seq, label, plan, logged, left, state, tone) in enumerate(reg):
        if seq == "18":
            c.rect(X0 + 8, ry - 4, MX - X0 - 28, 34, fill="#FDFAF3", outline=WARNING_BD, r=7)
        c.text(X0 + 16, ry + 6, seq, "mono", TEXT if seq != "18" else WARNING_FG)
        c.text(X0 + 46, ry + 6, fit(c, label, "body-s", 316), "body-s", TEXT)
        c.text(X0 + 372, ry + 6, plan, "mono", MUTED, anchor="ra")
        c.text(X0 + 428, ry + 6, logged, "mono", MUTED, anchor="ra")
        c.text(X0 + 482, ry + 6, left, "mono", ERROR_FG if left.startswith("−") else TEXT, anchor="ra")
        fg, bg, bd = {
            "error": (ERROR_FG, "#FBECEB", ERROR_BD), "warning": (WARNING_FG, "#FAF3E4", WARNING_BD),
            "success": (SUCCESS_FG, "#E8F3EC", SUCCESS_BD), "brand": (PRIMARY, PRIMARY_SOFT, PRIMARY_LINE),
            "muted": (MUTED, "#EEF3F4", "#DDE6E8"),
        }[tone]
        wt = c.tw(state, "micro-b") + 14
        c.rect(X0 + 496, ry + 1, wt, 17, fill=bg, outline=bd, r=8)
        c.text(X0 + 503, ry + 9.8, state, "micro-b", fg, anchor="lm")
        ry += 34

    c.line(X0 + 16, 880, MX - 28, 880, fill=DIVIDER)
    c.text(X0 + 16, 890, "PLAN IN SCOPE", "eyebrow", DISABLED)
    c.text(X0 + 16, 903, "2,496.000 h · 104.000 d", "body-m", TEXT)
    c.text(X0 + 176, 890, "RELEASED BY SKIPS", "eyebrow", DISABLED)
    c.text(X0 + 176, 903, "3.000 h · 0.125 d", "body-m", MUTED)
    c.text(X0 + 312, 890, "OUTCOME (7 FINISHED)", "eyebrow", DISABLED)
    c.text(X0 + 312, 903, "+1.250 h · +0.052 d", "body-m", SUCCESS_FG)
    c.text(X0 + 16, 926, "Selecting a row shows its arithmetic in the board on the right — never a second dialog.",
           "micro", DISABLED)

    # ------------------------------------------------------ right: the board
    c.card(MX, 132, X1 - MX, 812, r=8)
    c.text(MX + 20, 146, "SKIP SEQUENCE 18 · 3.000 h PLANNED", "eyebrow", DISABLED)
    c.text(MX + 20, 164, "“Skipped” has three meanings and they move the numbers differently.", "h3", TEXT)
    c.text(MX + 20, 182, "Say which one this is. The reason is kept in the audit log either way.", "micro", MUTED)

    options = [
        (
            "A", "The work was not needed", True,
            "Nothing was done and nothing replaces it. The 3.000 h leave the plan and are released to the schedule.",
            [("plan in scope", "−3.000 h"), ("outcome", "0.000 h · unchanged"), ("curve", "0.125 d earlier from seq 19")],
            "A needs no coded line. The 3.000 h can be credited to the outcome or written off — your choice.",
            [("Credit 3.000 h to the outcome", False), ("Write off", True)],
        ),
        (
            "B", "The work was done inside another sequence", False,
            "The time was spent under another activity. Name it: the hours move there and this one releases its plan.",
            [("plan in scope", "−3.000 h"), ("receiver’s logged", "+2.000 h · may overrun it"), ("outcome", "depends on the receiver")],
            "The receiving sequence may go over plan from a legal transfer; that is not an error.",
            [("Sequence 20 · N/U BOP", False)],
        ),
        (
            "C", "Skipped, but the time still counts", False,
            "The sequence will not be done, but the shift time was spent and stays on the record.",
            [("plan in scope", "−3.000 h"), ("unplanned time", "+1.500 h · reads as lag"), ("outcome", "−0.063 d")],
            "Hours stay as unplanned activity. They are NPT or UPA only if you allocate them that way.",
            [],
        ),
    ]
    oy = 204
    for letter, title, chosen, body, effects, foot, extras in options:
        oh = 172 if chosen else 148
        fill = "#F7FAFA" if chosen else PAPER
        outline = PRIMARY if chosen else DIVIDER
        c.rect(MX + 16, oy, X1 - MX - 32, oh, fill=fill, outline=outline, r=8)
        # radio
        c.d.ellipse([px(MX + 30), px(oy + 16), px(MX + 44), px(oy + 30)],
                    outline=PRIMARY if chosen else DISABLED, width=max(1, px(1.6 if not chosen else 2.4)))
        if chosen:
            c.rect(MX + 33.5, oy + 19.5, 7, 7, fill=PRIMARY, r=3.5)
        c.text(MX + 52, oy + 12, f"{letter} · {title}", "h4", TEXT)
        c.text(MX + 52, oy + 30, fit(c, body, "micro", X1 - MX - 110), "micro", MUTED)
        ex = MX + 52
        for label, value in effects:
            c.text(ex, oy + 52, label, "eyebrow", DISABLED)
            colour = ERROR_FG if value.startswith("−") else (SUCCESS_FG if value.startswith("+") else TEXT)
            c.text(ex, oy + 64, value, "mono", colour)
            ex += (X1 - MX - 96) / 3
        c.text(MX + 52, oy + 88, fit(c, foot, "micro", X1 - MX - 110), "micro", DISABLED)
        if chosen:
            c.text(MX + 52, oy + 108, "REASON (KEPT IN THE AUDIT LOG)", "eyebrow", DISABLED)
            c.rect(MX + 52, oy + 120, 250, 26, fill=PAPER, outline=PRIMARY_LINE, r=5)
            c.text(MX + 62, oy + 133, "Cement head never arrived on location", "micro", TEXT, anchor="lm")
            bx = MX + 314
            for label, primary in extras:
                w = c.tw(label, "micro-b") + 20
                c.rect(bx, oy + 120, w, 26, fill=PRIMARY if primary else PAPER,
                       outline=None if primary else DIVIDER, r=5)
                c.text(bx + w / 2, oy + 133, label, "micro-b", "#FFFFFF" if primary else TEXT, anchor="mm")
                bx += w + 6
        elif extras:
            for label, _ in extras:
                c.text(MX + 52, oy + 108, ("Receiver · " + label) if "Sequence" in label else label, "micro-b", PRIMARY)
        oy += oh + 10

    # what the choice does to the three numbers, side by side, before the write
    sy = 664
    c.text(MX + 20, sy, "THE THREE NUMBERS IF YOU SKIP WITH OPTION A", "eyebrow", DISABLED)
    cards = [
        ("Sequence outcome", "+1.250 h", "+1.250 h", "unchanged · A is not netted by default"),
        ("Plan in scope", "2,499.000 h", "2,496.000 h", "−3.000 h released"),
        ("Curve position", "today 18.500 d", "18.500 d", "seq 19+ start 0.125 d earlier"),
    ]
    cwid = (X1 - MX - 56) / 3
    for i, (label, before, after, note) in enumerate(cards):
        cx = MX + 20 + i * (cwid + 8)
        c.rect(cx, sy + 14, cwid, 82, fill=PAPER, outline=DIVIDER, r=8)
        c.text(cx + 12, sy + 24, label.upper(), "eyebrow", DISABLED)
        bw_ = c.tw(before, "mono")
        c.text(cx + 12, sy + 38, before, "mono", MUTED)
        c.text(cx + 18 + bw_, sy + 38, "to", "micro", DISABLED)
        c.text(cx + 34 + bw_, sy + 38, after, "mono-b", TEXT)
        c.text(cx + 12, sy + 56, fit(c, note, "micro", cwid - 24), "micro", MUTED)
        c.line(cx + 12, sy + 70, cx + cwid - 12, sy + 70, fill="#EDF1F2")

    # footer of the board
    c.line(MX + 16, 892, X1 - 16, 892, fill=DIVIDER)
    c.text(MX + 20, 904, "Nothing is written until you press the button.", "micro", MUTED)
    c.text(MX + 20, 916, "A skip is reversible: restoring it returns the 3.000 h and moves the curve back.", "micro", MUTED)
    c.button(X1 - 20 - 214, 900, "Skip sequence 18 · option A", primary=True, h=28, w=214)

    c.save("14-skip-decision.png")


if __name__ == "__main__":
    figure_skip()
