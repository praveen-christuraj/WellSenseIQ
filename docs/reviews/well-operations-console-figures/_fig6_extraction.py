"""Figure 6 — reading the DDR: extracted lines beside the page they came from.

Extraction is already good; this is the presentation. The source page renders with
the extracted region highlighted, and the extracted table is the same nine-column
grid the report uses, so the engineer verifies instead of re-typing.
"""

from _generate_console_mockups import (
    BRASS, BRASS_SOFT, C, CANVAS, DIVIDER, DISABLED, ERROR_BD, ERROR_FG, HOVER,
    INFO_BD, MUTED, PAPER, PRIMARY, PRIMARY_LINE, PRIMARY_SOFT, SELECTED,
    SUCCESS_BD, SUCCESS_FG, TEXT, WARNING_BD, WARNING_FG, px, shell,
)

X0 = 234
X1 = 1580


def figure_extraction():
    W, H = 1600, 990
    c = C(W, H, fill=CANVAS)
    shell(
        c,
        active="Documents",
        title="Review extraction · DDR-55 · 16 Nov 2026",
        subtitle="oppl-2005_ddr_55_achara-east-4ph.pdf · 4 pages · 3 blocks read · 91% mean confidence · nothing is saved until you confirm",
        buttons=[("Reject & re-read", False), ("Open in report", False), ("Confirm 3 lines", True)],
    )

    # ------------------------------------------------------------- left: page
    lx, lw = X0, 600
    c.card(lx, 132, lw, 812, r=8)
    c.text(lx + 16, 144, "SOURCE PAGE 2 OF 4", "eyebrow", DISABLED)
    c.text(lx + 16, 160, "DRDLY-OPERS · time log", "micro", MUTED)
    # page-turner
    c.button(lx + lw - 16 - 86, 140, "Page 2 / 4", h=22, f="micro-b", w=86)

    # a paper-like page
    px0, py0, pw, ph = lx + 16, 186, lw - 32, 560
    c.rect(px0, py0, pw, ph, fill="#FCFCFB", outline=DIVIDER, r=3)
    # document header lines
    c.text(px0 + 18, py0 + 14, "DAILY DRILLING REPORT", "micro-b", TEXT)
    c.text(px0 + 18, py0 + 26, "Well: ACHARA-EAST-4PH     Rig: RIG-9     Report: DDR-55", "micro", MUTED)
    c.text(px0 + 18, py0 + 38, "Date: 16-Nov-2026     Period: 00:00 – 24:00     Depth: 3,010 m MD", "micro", MUTED)
    c.line(px0 + 18, py0 + 52, px0 + pw - 18, py0 + 52, fill=DIVIDER)

    # time-log column headers
    hx, hy = px0 + 18, py0 + 60
    for label, dx in [("FROM", 0), ("TO", 44), ("DUR", 92), ("OPERATION", 128), ("D1", 380), ("D2", 416), ("CODE", 452)]:
        c.text(hx + dx, hy, label, "micro-b", MUTED)
    c.line(hx, hy + 12, px0 + pw - 18, hy + 12, fill="#E8EDEE")

    log = [
        ("00:00", "07:30", "7.50", 'Drill 12-1/4" hole 2900-3010m, W&R last 2 stands', "2900", "3010", "P"),
        ("07:30", "08:15", "0.75", "Circ hole clean, pump tandem pill", "3010", "3010", "P"),
        ("08:15", "09:45", "1.50", 'POOH with 12-1/4" BHA to surface', "3010", "2900", "P"),
        ("09:45", "11:00", "1.25", 'LD BHA, PU 9-5/8" casing string', "2900", "2900", "P"),
        ("11:00", "13:30", "2.50", 'RIH 9-5/8" casing to 2960m MD', "2900", "2960", "P"),
        ("13:30", "15:00", "1.50", "WOCU - third party cement unit late", "2960", "2960", "U"),
        ("15:00", "18:30", "3.50", "Cement job, lead & tail, bump plug", "2960", "2960", "P"),
        ("18:30", "21:00", "2.50", "WOC, PT casing head housing", "2960", "2960", "P"),
        ("21:00", "23:45", "2.75", "N/U BOP, function test", "2960", "2960", "P"),
        ("23:45", "00:00", "0.25", "-", "", "", ""),
    ]
    ty = hy + 20
    for i in range(len(log)):
        if i in (1, 5):
            c.rect(px0 + 12, ty - 4, pw - 24, 22, fill="#FFF6DC", r=3)
            c.line(px0 + 12, ty + 18, px0 + pw - 12, ty + 18, fill="#E8CFA0")
        ty += 22
    ty = hy + 20
    for frm, to, dur, op, d1, d2, code in log:
        c.text(hx, ty + 4, frm, "mono", TEXT)
        c.text(hx + 44, ty + 4, to, "mono", TEXT)
        c.text(hx + 92, ty + 4, dur, "mono", TEXT)
        c.text(hx + 128, ty + 4, op[:38], "micro", TEXT)
        c.text(hx + 380, ty + 4, d1, "mono", MUTED)
        c.text(hx + 416, ty + 4, d2, "mono", MUTED)
        c.text(hx + 452, ty + 4, code, "mono", MUTED)
        ty += 22

    c.text(px0 + 18, py0 + ph - 20, "The two shaded rows are the ones the reader flagged for review.",
           "micro", MUTED)

    # why-flagged panel
    c.rect(lx + 16, 760, lw - 32, 80, fill="#FAF3E4", outline=WARNING_BD, r=8)
    c.text(lx + 30, 772, "WHY THESE TWO ROWS NEED YOU", "eyebrow", WARNING_FG)
    c.text(lx + 30, 788, "Row 2: “pump tandem pill” matches no activity in the code library.", "micro", MUTED)
    c.text(lx + 30, 802, "Row 6: printed mark U with a wait reason — NPT candidate, not yet allocated.", "micro", MUTED)
    c.text(lx + 30, 816, "Neither is guessed. Each stays unallocated until you choose.", "micro", MUTED)

    c.text(lx + 16, 862, "Page 2 carries the whole time log; pages 3–4 hold surveys and mud data.",
           "micro", DISABLED)
    c.text(lx + 16, 878, "Zoom, rotate and full-screen are on the page — the log is never re-typed by hand.",
           "micro", DISABLED)

    # -------------------------------------------------------- right: extracted
    rx = lx + lw + 12
    rw = X1 - rx
    c.card(rx, 132, rw, 812, r=8)
    c.text(rx + 16, 144, "WHAT WAS READ — 3 LINES, READY TO REVIEW", "eyebrow", DISABLED)
    c.text(rx + 16, 160, "Same nine columns as the report. Accept, edit or reject each line; nothing enters a report unresolved.",
           "micro", MUTED)

    # header
    hdr = [
        ("TIME (WAT)", 16, "l"), ("DUR", 112, "l"), ("ACTIVITY", 152, "l"),
        ("SEQUENCE", 470, "l"), ("ALLOC", 530, "l"), ("CONFIDENCE", 584, "l"),
    ]
    hy2 = 184
    for label, dx, anchor in hdr:
        c.text(rx + dx, hy2, label, "eyebrow", DISABLED)
    c.line(rx + 16, hy2 + 14, X1 - 16, hy2 + 14, fill=DIVIDER)

    rows = [
        ("00:00–07:30", "7.500", 'Drill 12¼" directional 2,900–3,010 m', "12", "PT", "94%", "accepted", "activity 22 · hole section 12¼\""),
        ("07:30–08:15", "0.750", "Circulate hole clean · pump tandem pill", "12", "PT", "61%", "needs you", "no activity matched — choose one"),
        ("08:15–09:45", "1.500", 'Trip out of hole with 12¼" BHA', "12", "PT", "92%", "accepted", "activity 04 · cause —"),
    ]
    ry = hy2 + 22
    for i, (tm, dur, act, code, alloc, conf, state, detail) in enumerate(rows):
        rh = 62
        if state == "needs you":
            c.rect(rx + 8, ry - 6, rw - 16, rh - 4, fill="#FDFAF3", outline=WARNING_BD, r=7)
        c.text(rx + 16, ry + 2, tm, "mono", TEXT)
        c.text(rx + 112, ry + 2, dur, "mono", TEXT)
        c.text(rx + 152, ry + 2, act[:44], "body-s", TEXT)
        c.rect(rx + 470, ry - 1, 42, 20, fill=PRIMARY_SOFT, outline=PRIMARY_LINE, r=5)
        c.text(rx + 491, ry + 9.4, code, "mono-b", PRIMARY, anchor="mm")
        c.rect(rx + 530, ry - 1, 38, 20, fill=PAPER, outline=DIVIDER, r=9)
        c.text(rx + 549, ry + 9.4, alloc, "micro-b", PRIMARY, anchor="mm")
        val = int(conf.rstrip("%"))
        c.rect(rx + 584, ry + 6, 48, 5, fill=DIVIDER, r=2.5)
        c.rect(rx + 584, ry + 6, 48 * val / 100, 5,
               fill=SUCCESS_FG if val >= 85 else (BRASS if val >= 70 else WARNING_FG), r=2.5)
        c.text(rx + 640, ry + 2, conf, "mono", MUTED)
        c.text(rx + 152, ry + 18, detail, "micro", MUTED)
        # per-line actions
        if state == "needs you":
            bx = rx + 152
            for label, primary in [("Choose activity", True), ("Accept anyway", False), ("Reject", False)]:
                w = c.tw(label, "micro-b") + 18
                c.rect(bx, ry + 32, w, 21, fill=PRIMARY if primary else PAPER,
                       outline=None if primary else DIVIDER, r=5)
                c.text(bx + w / 2, ry + 42.6, label, "micro-b", "#FFFFFF" if primary else TEXT, anchor="mm")
                bx += w + 6
        else:
            c.chip(rx + 152, ry + 32, "accepted", "success", h=18)
            c.text(rx + 224, ry + 41, "by you · 14:02", "micro", DISABLED)
            c.text(rx + 470, ry + 36, "page 2 · box kept", "micro", DISABLED)
        ry += rh

    c.line(rx + 16, ry, X1 - 16, ry, fill=DIVIDER)

    # evidence panel for the selected line
    c.text(rx + 16, ry + 12, "EVIDENCE FOR THE SELECTED LINE", "eyebrow", DISABLED)
    ev = [
        ("read from", "page 2, row 2 · box (124, 312) — (588, 334)"),
        ("matched by", "no rule fired · 0 of 3 criteria suggested"),
        ("what is missing", "Activity (required) · Hole Section (required) · Allocation"),
        ("what is kept", "printed tokens, source box, page, confidence, reader version"),
        ("correction source", "your choice is stored as a correlation for the next DDR"),
    ]
    ey = ry + 28
    for label, value in ev:
        c.text(rx + 16, ey, label, "micro-b", MUTED)
        c.text(rx + 140, ey, value, "micro", TEXT)
        ey += 17

    # printed mark → allocation rules (this is the "system memory" that learns)
    ry2 = 512
    c.text(rx + 16, ry2, "PRINTED MARK TO ALLOCATION — THIS WORKSPACE’S RULES", "eyebrow", DISABLED)
    c.text(rx + 16, ry2 + 14, "Configured in Code Library, under Correlations. A rule suggests; it never approves a line.", "micro", MUTED)
    rules = [("P", "PT", "productive time", PRIMARY), ("U", "UPA", "unplanned, reasoned", WARNING_FG),
             ("SP", "SP", "slow progress — lag, not NPT", BRASS), ("D", "—", "downtime narrative: ask, never infer", ERROR_FG)]
    ry3 = ry2 + 32
    for mark, alloc, note, colour in rules:
        c.rect(rx + 16, ry3, 34, 20, fill=PAPER, outline=DIVIDER, r=4)
        c.text(rx + 33, ry3 + 10.5, mark, "mono-b", colour, anchor="mm")
        c.text(rx + 58, ry3 + 9, "to", "micro", DISABLED, anchor="lm")
        c.text(rx + 86, ry3 + 9, alloc, "mono-b", TEXT, anchor="lm")
        c.text(rx + 126, ry3 + 9, note, "micro", MUTED, anchor="lm")
        ry3 += 26

    # what confirming does
    ry4 = ry3 + 12
    c.rect(rx + 16, ry4, rw - 32, 92, fill=PRIMARY_SOFT, outline=PRIMARY_LINE, r=8)
    c.text(rx + 30, ry4 + 12, "IF YOU CONFIRM THESE 3 LINES", "eyebrow", PRIMARY)
    c.text(rx + 30, ry4 + 28, "A draft report is created: DDR-55 · 16 Nov 2026 · 9 time lines · 23.750 h of 24.000.", "micro", TEXT)
    c.text(rx + 30, ry4 + 42, "The 0.250 h gap is recorded as unaccounted time, not invented as a line.", "micro", TEXT)
    c.text(rx + 30, ry4 + 56, "Submit stays blocked until line 2 has an activity and a sequence code.", "micro", TEXT)
    c.text(rx + 30, ry4 + 72, "Your correction on line 2 is stored as a rule for the next DDR of this well.", "micro", MUTED)

    # actions row
    c.line(rx + 16, 862, X1 - 16, 862, fill=DIVIDER)
    c.text(rx + 16, 874, "Confidence is a reading aid, never an approval: a 94% line still waits for you.",
           "micro", DISABLED)
    c.text(rx + 16, 890, "Re-reading the same source keeps your review — a retry never resets a decision.",
           "micro", DISABLED)

    c.save("16-extraction-review.png")


if __name__ == "__main__":
    figure_extraction()
