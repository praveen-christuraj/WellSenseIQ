# PDF text rendering — why the operation summary printed `submi tted` and `dr i l l ing`

Status: **fixed**. Applies to every PDF this application produces: the operation
summary, the consolidated well bundle, dashboard exports, ad-hoc table exports
and the invoice/VDU sheets.

The reported output was:

```
2026-11-14 · Day 1 · DDR 1 · submi tted · dr i l l ing · 2026-11-14 08:30 !’ 2026-11-15 00:00 MD 0 m !’ 236 m
```

Three defects are visible in that one line, and they share one cause.

## 1. The cause: one non-WinAnsi character switches the whole run

jsPDF draws with the standard 14 PDF fonts, embedded with `WinAnsiEncoding`. A
character inside WinAnsi is written as **one byte** and drawn with the font's own
advance width. A character **outside** WinAnsi — `→`, `≥`, `Ω`, `′`, `℃`, `≡`,
`∅` — makes jsPDF emit a **two-byte UTF-16BE string** and switch the entire text
run to the symbol font. That single decision explains all three symptoms:

| Symptom | Mechanism |
| --- | --- |
| `→` printed as `!’` | The glyph is drawn from a font that does not contain it. `→` is U+2192, which jsPDF's fallback encodes into the symbol font's `!` + `\x92` pair. |
| `submi tted`, `dr i l l ing` | The *whole run* is now measured against symbol-font metrics, so every word's advance width is wrong. The letter-spacing drift shows up as gaps inside words. |
| `—` printed as nothing | An em dash in the same run is swallowed by the same fallback. |

This was proven at the byte level rather than inferred. Rendering the reported
line through jsPDF 4.2.1 and reading the content stream back:

```
(\u00002\u00000\u00002\u00006\u0000-\u00001\u00001 ... \u0000!\u0092\u0000 ...) Tj
```

Every character is a two-byte pair, including the ones that had no business
changing, and the arrow survives only as `!\x92`. After the fix the same line is
a single-byte run:

```
(2026-11-14 · Day 1 · DDR 1 · submitted · drilling · 2026-11-14 08:30 -> 2026-11-15 00:00 ...) Tj
```

with **zero** UTF-16 runs in the document.

## 2. The fix: `frontend/src/lib/printText.ts`

Every PDF text run — headings, KPI labels, KPI values, hints, figure titles and
captions, every autoTable header and cell, footers, invoice sheet lines — passes
through `printable()` before it is **measured or drawn**. Two properties matter:

1. **Guaranteed drawable.** The result contains only WinAnsi characters, so no run
   can trigger the font switch. `isPrintSafe()` is exported so a caller can assert
   it, and `firstUnsafeText()` finds the first offending string in a structure.
2. **Measured and drawn with the same string.** Because the transliteration
   happens before `splitTextToSize()` and before autoTable computes column widths,
   the layout is computed from the text the PDF actually contains. This is the
   part that removes the spacing defect: a width computed from an untransliterated
   string is a width for a different, wider font.

### 2.1 What is preserved, and what is replaced

WinAnsi characters are kept **exactly**, because they render correctly and
replacing them would make the output worse: `·` `°` `—` `–` `…` `“ ” ‘ ’` `•`
`±` `×` `÷` `²` `³` `µ` `¼` `½` `§` `£` `Ø`. Only the characters that cannot be
drawn are transliterated, and each replacement reads the same:

| In | Out | Where it appears |
| --- | --- | --- |
| `→` `⇒` `➜` | `->` | depth and period ranges (`MD 0 m → 236 m`) |
| `←` `⇐` | `<-` | |
| `↔` `⇔` | `<->` | |
| `≥` `≤` `≠` `≈` | `>=` `<=` `!=` `~=` | tolerances, thresholds |
| `Ω` `μ` `µ` `Ø` `∅` | `ohm` `u` `u` `dia` `dia` | |
| `′` `″` | `'` `"` | feet/inches, minutes/seconds |
| `℃` `℉` | `degC` `degF` | |
| `≡` `≅` | `=` `~=` | |
| `∙` `⋅` `‧` | `-` | |
| NBSP, thin space, zero-width | a space, or nothing | |

Letters above U+00FF are decomposed and stripped of combining marks (`é` → `e`),
and anything still unrepresentable becomes `?` — visibly wrong in a proof rather
than invisibly corrupt in a run.

`printable()` is **idempotent** and has defined edges: `null`/`undefined` → `-`
(the register convention for "not recorded", and a visible hyphen rather than a
blank that looks like a rendering fault), `''` → `''` so a deliberately blank
cell stays blank, and runs of spaces are collapsed to at most two.

## 3. The layout defects, separately

Transliteration fixes the corruption. Two layout problems made the output
unreadable even for valid text, and both are fixed in `frontend/src/lib/reportPdf.ts`.

### 3.1 Crushed table columns

autoTable sizes columns from header text and then compresses until the row fits
the page. On a 16-column activity log that compression produced cells a few
characters wide, so each word wrapped onto its own line. The table now:

* measures a **floor width per column** (the longest *word* of its header plus
  padding; numeric columns reserve `000,000.000`);
* only reduces the font while the summed floor still exceeds the content width,
  and never below 6.4 pt;
* lets the designated wide prose column take the remainder rather than shrinking
  every column to nothing;
* wraps on word boundaries (`overflow: 'linebreak'`), so a word is never pulled
  apart to fill a line.

### 3.2 The day-by-day narrative

The old code packed a whole operating day — window, figures, status, operations,
forecast, HSE — into a single `notes` string, which the renderer then set at 7.4 pt
in one block. That was the wall of text in the report. It is now a **hanging-indent
paragraph**: the `lead` (the date, or `Status`/`Operations`/`Forecast`/`HSE`) sits
in a narrow left margin in muted semi-bold, and the prose wraps at 8.1 pt body
size. A reader can find "what did the night shift record" without reading every
line.

The summary line itself was rewritten from a `·`-separated run into labelled
groups, because `·` was doing three jobs at once:

```
Day 1 | DDR 1 | submitted | drilling | 08:30 to 00:00
MD 0 m to 236 m | TVD - | Footage 236 m | Logged 15.5 h | PT 15.5 h | UPA 0 h | NPT 0 h
```

## 4. Where the rule is enforced

| File | What goes through `printable()` |
| --- | --- |
| `frontend/src/lib/reportPdf.ts` | title, subtitle, scope, generated timestamp, notices, KPI label/value/hint, figure title/caption, table title/head/body/foot, section notes (lead and body), running footer |
| `frontend/src/lib/operationsPdf.ts` | the day-by-day narrative structure (lead/body) |
| `frontend/src/lib/wellBundlePdf.ts` | module notices, including the new "not printed" lines |
| `frontend/src/lib/invoiceExport.ts` | sheet title, header, info lines, footer, VDU dashboard, every cell |
| `frontend/src/lib/export.ts` | generic table export: title, generated line, headers, cells |

CSV and XLSX deliberately do **not** transliterate: a spreadsheet holds Unicode
correctly, and stripping it there would lose data. (`export.ts` still guards
formula injection and control characters for those formats, which is a different
concern.)

## 5. Verification performed

Without running pytest, as instructed:

* **Byte-level proof.** The reported line was rendered through jsPDF 4.2.1 before
  and after the fix and the content stream read back: before, every character was
  a two-byte pair with `!\x92` for the arrow; after, one single-byte run and no
  UTF-16 sequence anywhere.
* **Whole-document check.** A three-page landscape report was built through the
  real engine with the reported line, a long technical narrative, a 14-column
  table and a 16-column activity log. Result: **583 text runs, 0 containing a
  UTF-16 sequence, 0 with crushed word spacing.** (The 11 runs with non-ASCII
  bytes are WinAnsi characters encoded single-byte — `·` and `—` — which is
  correct.)
* **Transliteration table.** 36 characters exercised individually; every one
  produced a run the standard fonts can draw with their own metrics, and the
  document selected a single font throughout.
* **Idempotence and edges.** `printable(printable(x)) == printable(x)`; `null` →
  `-`; `''` → `''`; `'  x  '` → `'x'`.
