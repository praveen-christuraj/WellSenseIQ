# Well Operations — the console rework

**Plan for approval before any code changes**
**Date:** 29 November 2026 · **Branch:** `arena/545a47fd-wellsenseiq` · **Base:** `162f85d` · **API:** 0.26.0 · **Schema head:** `d5b3e8a71f42`

**Read with:** [`docs/operations/daily-workflow.md`](../operations/daily-workflow.md) (what ships today) · [`docs/reviews/well-operations-daily-report-rework-plan.md`](well-operations-daily-report-rework-plan.md) (the previous rework, P0–P5) · [`.agent/memory/design-system.md`](../../.agent/memory/design-system.md) (tokens and conventions)

> **Status.** This is a plan and a set of rendered mock-ups. No product code, schema, migration, page or test was changed to produce it. Pytest, `gh` checks and the UI-check suite were **not** run, on your instruction. The seven figures are **rendered interface mock-ups** (Pillow, the app's own tokens, the bundled Inter and IBM Plex Mono), not screenshots of a running build.

| Figure | Page it defines | What you should look at first |
| --- | --- | --- |
| [11 · command-centre.png](well-operations-console-figures/11-command-centre.png) | **Command centre** — replaces the Operations dashboard | Four questions, four answers, each named for its own question; programme strip with every sequence's state |
| [12 · daily-report-page.png](well-operations-console-figures/12-daily-report-page.png) | **Daily report, as a full page** | Nine columns, one scroll region; sequence cell carries the code's hours left; the rail carries *left after this line* |
| [13 · assignment-budget.png](well-operations-console-figures/13-assignment-budget.png) | **Assigning a line to a sequence** | Budget · logged · left before · this line · left after, for every candidate row, before anything is written |
| [14 · skip-decision.png](well-operations-console-figures/14-skip-decision.png) | **Programme — the skip decision** | The three meanings of “skipped”, each printing its own effect on plan, outcome and curve |
| [15 · calculation-model.png](well-operations-console-figures/15-calculation-model.png) | **The calculation, on one page** | Your 8 h / 3 h / 4 h / 1 h example worked through; the four sources of lag and who owns each |
| [16 · extraction-review.png](well-operations-console-figures/16-extraction-review.png) | **Reading a DDR / DCR** | The source page beside the lines read from it, with the box and the reason each line is flagged |
| [17 · sequence-ledger.png](well-operations-console-figures/17-sequence-ledger.png) | **Sequence ledger** — sequence vs actual activity | Every sequence, the lines that spend it, the balance it carries, the outcome it earned |

---

## 1. Your words, restated as a contract

| # | What you said | What it becomes |
| --- | --- | --- |
| **R1** | “The user does not know how many hours left with that particular sequence.” | A sequence is a **budget that carries forward**, and its balance is printed *everywhere a sequence is named* — grid, rail, picker, ledger, programme. Never inferred by the reader. |
| **R2** | “8 hours … 3 hours consumed … next activity 4 hours … balance of 1 hour … if assigned to another sequence the 1 hour is saved and taken into account for lead or lag.” | `balance = planned − Σ logged`, always on its own sequence until that sequence is **finished** or **skipped**. Nothing is silently moved to “the next” one. |
| **R3** | “If hours saved, it is lead and if consumed more from the planned, then it is lag.” | `outcome = planned − logged`, hours and `÷ 24` days. **Only a finished sequence carries one.** |
| **R4** | “4 sequences planned, 3 done, the 4th skipped … skipping means 2 things: not done and counts in lead; or skipped but the time still counts.” | **Skipped** is an explicit state with **three** dispositions (A *not needed*, B *done elsewhere*, C *time still counts*), each printing its own effect before the write. There are three, not two — B is the case your second sentence describes when the work was actually done under another sequence. |
| **R5** | “Lag will not come only from NPT and UPA … 10 h planned may take 12 h … the lag is because of Slow Progress … NPT and UPA will be clearly allocated by the user.” | Lag has **four provenance buckets** — planned overrun, SP, NPT, UPA/other. Only the last three are statements a person makes; planned overrun is inferred from hours. SP changes the *reason*, never the size. |
| **R6** | “Rework the complete UI … best enterprise model … think SAP or any other best ERP … full page, not dialog pop-ups.” | A separate **Operations console** design layer, used **only** by this module. Full-page surfaces, one scroll region per page, an inspector rail instead of modals, and a table language borrowed from ERP workbenches (pinned budget columns, in-row editing, drill-through, no nested scrollers). |
| **R7** | “Data extraction from PDFs like DDR, DCR is good, but needs to be properly displayed.” | Extraction becomes a **verification surface**: source page on the left, the lines read from it on the right, the matched box and the reason each line needs you, per line. |
| **R8** | “Fonts, sizes, table designs are also allowed to be reworked.” | New typographic scale and table density for this module, added to the design system as tokens (not hardcoded), with the rest of the application untouched. |

---

## 2. What the code does today, measured

I read the module end to end. This section is deliberately blunt about **what the previous rework already fixed**, because most of R1–R5's arithmetic is already in the code and what remains is mostly *presentation and two small gaps*.

### 2.1 The arithmetic already shipped — keep it

`backend/app/domain/operations/sequence.py` is a pure ledger (no session, no clock). It already implements R1–R5:

| Fact | Where | State |
| --- | --- | --- |
| Carried-forward balance `planned − logged`, signed, per sequence | `CodeRow.balance_hours` (line ~265), set in `build_ledger` ~line 548 | **done** |
| Overrun `max(0, logged − planned)` exposed separately from the verdict | `CodeRow.overrun_hours` | **done** |
| Outcome only on a finished sequence, `÷ 24` for days | `_state()` ~line 378; `variance` only when `state == COMPLETE` | **done** |
| Five states `not_started / in_progress / overrun_open / complete / skipped` | `_state()` | **done** |
| Three skip dispositions + relief sequence, audited | `set_item_state()` ~line 760; `SKIP_*` constants | **done** |
| Released plan is never netted twice; curve shifts once | `effective_cum_days()`; `planned_saved` / `planned_released` | **done** |
| SP is a label, not a second subtraction | `CodeRow.slow_progress_hours`; `Totals.slow_progress_hours` | **done** |
| Four-bucket lag decomposition | `Totals.total_lag_hours`, `UnplannedRow.{npt,upa,other,sp}_hours` | **done** |
| The picker's five numbers (`planned`, `logged`, `left_before`, `left_after`, `overrun`) | `seq_codes._budget_out()` ~line 111; `preview()` ~line 376 | **done server-side** |
| One verdict per sequence, never copied onto each line | `reports._recompute_baseline()` ~line 549 writes `timeline_contribution_hours`, leaves `timeline_variance_hours` empty on a coded line | **done** |
| A draft never moves a confirmed month | `confirmed_only` ledgers; `provisional_actual_hours` | **done** |

So the *model* you asked for in (a), (b) and (c) exists. That is why the complaint is now about the **interface** — and that reading is confirmed by where the numbers do not appear.

### 2.2 What is still wrong — the gaps this rework closes

| # | Gap | Evidence in the code | Effect on the user |
| --- | --- | --- | --- |
| **H1** | **The report is still a dialog over the register.** 1,614 lines of `ReportDetail.tsx` render inside `<PanelDialog open maxWidth={false}>` at 94 vh, with a 3-tab shell, opened from `/operations/reports/:id`. | `ReportDetail.tsx:597`; `Reports.tsx:416` renders it beside the register | The page is never actually full: the register sits behind it, the header is a dialog title, and the third tab is a second scroller. This is R6's core complaint. |
| **H2** | **The picker is a modal and prints five numbers for the *chosen* row only.** Candidate rows print `planned · logged · left · state` as a caption; `left_after` arrives only from a separate **Preview** round-trip. | `AssignmentPopover.tsx:432` (caption) and `:450` (preview box only after `previewTimelineCodes`) | “Does this line fit in sequence 13?” still cannot be answered by scanning the list — the reader must choose first, then preview. This is R1's root cause. |
| **H3** | **Skip is a `FormDialog` of 3 radios in a stack of prose.** All three meanings exist, but the effects are written as paragraphs, not as numbers, and the two extra decisions (credit vs write-off) are not on it. | `Plans.tsx:975–1145` (`FormDialog`, `RadioGroup`, two nested `Alert`s) | Your second skipping case (“add that skipped time to take account in lead”) needs `sequence_skipped_credit = net` or a credit decision — neither is on the form, so it reads as unrecordable. R4. |
| **H4** | **The Operation summary is 29 columns / 3,964 px of declared `minWidth`.** | `Summary.tsx:171–215`, measured: 29 headers, Σ`minWidth` = 3,964 px | At 1,440 px the user sees seven of twenty-eight fields and scrolls sideways for the rest. Nothing about this is a data problem. |
| **H5** | **The Activity grid is good but does not state the balance of *other* sequences.** It shows the row's own code's hours-left and the inspector shows “left after this line”; there is no surface where a sequence is a first-class row (the ledger page renders code rows, but buried in `Plans`). | `ActivityGrid.tsx:445`; `RowInspector.tsx:449`; `Plans.tsx:905` | The 1 h left on sequence 12 is visible *if* you look at a line coded to 12 and read a sub-caption. R1 wants it on a row of its own. |
| **H6** | **Two numbers still share a name in one place.** `Overview` says “Schedule position” (fixed), but `Analytics` prints a column headed “Lag (days)” from the same `lag_days` key. | `Analytics.tsx:555` vs `Overview.tsx:203` | A reader comparing the analytics table with the programme sees “lag” meaning schedule position in one and sequence outcome in the other. |
| **H7** | **Slow progress is computed but reaches almost no screen.** `sp_minutes` is written per day (`reports._compute_metrics()` ~line 786) and `slow_progress_hours` per sequence, but the daily page shows neither, and no line is ever *suggested* as SP when it overruns its sequence share. | `reports.py:785`; `sequence.py:539`; `ActivityGrid` has no SP column | R5's “10 h became 12 h, that is SP, not NPT” is arithmetically right but invisible: the engineer has no place where the reason is captured in one action. |
| **H8** | **Extraction is a good engine with a thin screen.** The blocks carry `source_page`, `source_bbox`, `classification_evidence` and `confidence`; the report rail shows them as text fields in a *More fields* disclosure. | `api/operations.py:_block_out` ~line 408; `RowInspector` “More fields” | R7: the reader cannot see the row in the PDF beside the line read from it, so verification is reading numbers twice. |
| **H9** | **37 dialogs across the operations pages** (13 in `Plans`, 11 in `ReportDetail`, 5 in `Reports`, 5 in `Library`, 3 in `Documents`). | `grep -c 'PanelDialog\|FormDialog'` | Every act — assign, skip, close, split, import — interrupts with a modal. R6 asks for the work to happen on the page. |

### 2.3 What is deliberately *not* re-opened

The ledger's rules, `hours ÷ 24` as the only conversion, three-decimal storage, the purity of `domain/operations/sequence.py`, the submit checklist (`submit_refusals`), permissions and tenant scoping all stay exactly as they are. Nothing in this rework rewrites a submitted month.

---

## 3. The model this plan adopts

One page of it, drawn: **figure 15**. In words:

**Three numbers, three questions, never mixed.**

| Question | Figure | Printed where |
| --- | --- | --- |
| Does this line fit in that sequence? | **budget** — planned · logged · left before · this line · left after | grid cell, rail, picker, ledger row |
| Did the work we finished cost the hours allowed? | **sequence outcome** — lead / lag, hours and days, once per finished sequence | programme register, ledger, rail |
| Where is the well against the curve today? | **schedule position** — days, from elapsed vs planned cumulative | command centre, programme, analytics (renamed) |

**The budget carries forward.** Nothing is transferred. `1.000 h` left on sequence 12 stays on sequence 12 — visible, countable, and it becomes `+1.000 h` of lead the moment sequence 12 is marked finished. That is your scenario (a), and it is why H2/H5 matter: the carry-forward is only trustworthy if the reader can see it without arithmetic.

**Skipped has three dispositions, and the third one is yours.**

| Disposition | Planned hours | The coded lines | Outcome |
| --- | --- | --- | --- |
| **A · Not needed** | leave the plan, reported once as released | none may exist | unchanged, or credited if the workspace nets releases |
| **B · Done inside another sequence** | released | re-coded to the receiving sequence, whose logged rises | the receiver may go over plan legally |
| **C · Skipped, time still counts** | released | become unplanned activity | their hours ÷ 24 read as lag; NPT/UPA only where allocated |

“Skipped but the time should count in lead” is **A plus a credit decision**. That decision is not on the form today (H3); it becomes an explicit choice on the board, and the workspace switch `sequence_skipped_credit` remains the default that the board starts from.

**Lag has four sources — and only one is inferred.**

| Source | Owner | How it enters the arithmetic |
| --- | --- | --- |
| Planned overrun | inferred from hours | a finished sequence logged over plan. A 10 h activity closed at 12 h is `−2.000 h` with **no NPT, no UPA and no cause required**. |
| Slow progress (SP) | the engineer, as an allocation | a *label on hours already in the sum*. Flagging the 2.000 h changes the reason, never the size. |
| NPT | the engineer, as an allocation | never inferred from a narrative, ever. |
| UPA / other unplanned | the engineer, by leaving hours uncoded or allocating UPA | raises actual while planned stays put, so it can only lag. |

The decomposition is printed once, per programme, and always states its own basis:

```
realised outcome = lead − planned overrun − unplanned (NPT + UPA + other)
```

SP appears beside that line as *“2.500 h of which is flagged slow progress”* — never as a fifth subtraction.

---

## 4. The interface — seven pages

The direction, in one sentence: **an ERP operations workbench, not a form**. Ink rail, dense white work surfaces, hairline rules, figures in tabular mono, state carried by a single small chip and a bar — never by colour alone. It borrows SAP Fiori's object-page discipline (header facts, one work area, an inspector), the workbench table language of a drilling operations summary workbook, and the app's own petrol/brass palette so it is still unmistakably WellSenseIQ.

### 4.1 Navigation — the console shell (all figures)

| Today | After |
| --- | --- |
| Ten flat links in the module's nav group, no object context | The rail is scoped to **one well and scope** once you open one: *Command centre · Daily reports · Programme · Timeline & ledger · Documents · Well path · Analytics · Code library · Settings*, with the baseline programme pinned at the foot. |
| Page title block + tabs | A **page header** with one title, one fact line (well · scope · programme · day), and the page's own actions right-aligned. No tab bar except where two views of the same data genuinely exist (register: *By day* / *By sequence*). |
| Everything the same weight | Three type sizes on a page: 21 px title, 13 px figure, 11 px label; mono for every number. Nothing below 8.6 px. |

### 4.2 Command centre — figure 11

Replaces the current Operations dashboard, which mixes a recent-report list with KPIs. Five question-shaped cards, then three panels:

- **Programme strip**: sequences 11–20 as bars on a programme-day axis, with logged hours inside the planned bar, overrun drawn as a red overshoot, a hatched bar for a skipped sequence, and a brass “today” marker. Every bar is clickable into the ledger row.
- **Today**: hours logged of 24, split PT/SP/NPT/UPA, the completeness bar, and the **submission readiness checklist** — the same `submit_refusals` list the report shows, so the two cannot disagree.
- **Ledger by sequence**: eight rows, with budget bars and one outcome each.
- **What the lag is made of**: the four-bucket bar and its legend, with the SP caveat printed underneath.

Nothing on this page is new arithmetic; it is the ledger's `totals`, `unplanned` and per-code rows, laid out so the four questions are answered in one screen.

### 4.3 Daily report as a page — figure 12

| Today | After |
| --- | --- |
| `PanelDialog` at 94 vh over the register (H1) | The **route owns the page**: `/operations/reports/:id` renders a real page. The dialog is kept only for a read-only peek from a folder. |
| 3-tab shell: log / measurements / sources | One work area: **activity log**; measurements, wellbore data and sources are **sections of the inspector** and of a collapsible band under the header — not tabs that hide the grid. |
| Nine columns already, but the sequence cell shows `12 · 1.000 h left` in a picker button | Nine columns kept; the sequence cell becomes a **split button**: the code on the left half, the code's own balance on the right, a chevron opening the picker (figure 13). The `line ÷ code plan` cell shows this row's hours against the code's plan, never a verdict. |
| Totals as chips above the grid | A pinned footer: totals split by allocation, the period balance, and — new — an **unaccounted-time row in the grid** instead of a footnote, so a 0.250 h gap is data the engineer can act on. |
| Assignment, skip, close each open a modal | Assignment opens the **picker page** (figure 13); skip and close **replace the inspector content** with a decision board and a back link. One scroll region per surface, verified at 1440 × 900. |

The inspector is seven field pairs plus a note, with the ten remaining fields one disclosure down (`+ 10 more fields`) in place — the field-by-field accounting in the previous rework's Appendix C still holds, and this plan does not retire a single field.

### 4.4 Assigning a line — figure 13

This is the figure that answers R1 directly. A **full page**, not a popover:

1. The line being assigned, in plain words, with its hours, allocation and current code.
2. Open / finished / skipped segmented filter, search, and programme-order sort.
3. One row per candidate sequence with **six figures**: planned · logged · left before · this line · left after · a spend bar (logged in brass, this line's share in brand, overrun in red). `left after` and the spend bar respond to the focused row, so scanning is enough.
4. A row states its own trouble in words: *“under the pointer — assigning would overrun this sequence by 0.500 h”*, *“already over plan — a further line deepens it, it does not create it”*, *“this would leave under an hour”*.
5. Skipped and finished sequences are visible and disabled **with a reason** (*“skipped · 3.000 h released to the curve”*, *“finished 16 Nov · reopen it first”*).
6. `BEFORE YOU APPLY` restates the arithmetic in one sentence, including the lines you are not touching.
7. Footer: *“Nothing is written until you apply.”* Enter applies, Esc cancels.

Technically this needs **no new endpoint**: `report_codes()` already returns each code's `left_hours`, and the client knows the selection's hours, so `left_after = left_hours − selectionHours`. The separate Preview round-trip stays for the write preview and for multi-line selections across baselines.

### 4.5 Programme and the skip decision — figure 14

The programme page becomes a two-pane workbench: strip + register on the left, **decision board** on the right. Selecting a sequence loads its arithmetic there; nothing opens a modal.

The skip board shows three cards (A/B/C), each with its own three effects printed as figures (*plan in scope*, *outcome*, *curve*), the reason field, and — for A — the **credit / write-off** choice that today does not exist on the form. Below, a strip shows *the three numbers if you skip with option A*: before → after, per number. The button repeats the choice (*“Skip sequence 18 · option A”*), so the act is never anonymous.

Closing gets the same treatment: *“Finish sequence 12 · planned 8.000 h · logged 7.000 h → outcome +1.000 h = +0.042 d”*, printed before the press.

### 4.6 The calculation page — figure 15

A first-class page, linked from the rail and from every “how is this calculated?” link. It carries your worked example, the four sources of lag, the decomposition with live figures for the open well, and the three-decimal rule. This page exists because **the confusion has been about the model, not the data**: a page that states the model once, with the well's own numbers in it, retires a class of question.

### 4.7 Reading a DDR / DCR — figure 16

Left: the **source page**, rendered with the extracted region shaded (a page-image endpoint, or a PDF.js canvas with the stored box drawn over it). Right: the lines read from it, in the same nine-column language as the report, each with confidence as a bar, the resolved criteria, and **the reason it needs you** (*“no activity matched — choose one”*) with `Choose activity · Accept anyway · Reject` inline. Under it: the evidence panel (page, box, which rule fired, what is missing, what is kept) and the **printed-mark → allocation rules** for this workspace, so the “system memory” you describe is visible and editable rather than implied.

Confirming states exactly what will be created — *9 lines · 23.750 h of 24.000 · the 0.250 h gap recorded as unaccounted, not invented* — and that submit remains blocked until the flagged line has an activity and a code.

### 4.8 Sequence ledger — figure 17

The page that answers “sequence vs actual activity mapping”: one row per sequence with plan, logged, left, a spend bar, line count and outcome; and on the right, the selected sequence's **four lines that spend it**, each with its report and day, drafts marked and excluded, plus the provenance block *“if this sequence runs over, where would the lag come from?”*. A `READING THIS ROW` card states the three interpretations in plain words, because this is the page where the three numbers are closest together.

The existing **By day / By programme activity** switch on the register is kept and becomes this page's `By day` sibling.

---

## 5. The design layer

### 5.1 Scope — this module only

A new **operations console** layer, mounted only under `/operations/*`:

| Layer | File | What it adds |
| --- | --- | --- |
| Tokens | `frontend/src/designSystem.ts` | `ops` group: page header heights, rail width 214, workbench row 40/44, mono figure sizes, the spend-bar ramp. **Reuses** every existing colour, radius, shadow and motion token — no new colour is introduced. |
| CSS mirror | `frontend/src/styles.css` | `--wcp-ops-*` for the rail, workbench tables and print, kept in sync with the token file as the design system requires. |
| Primitives | `frontend/src/components/operations/console/` | `OpsShell`, `OpsPageHeader`, `OpsRail`, `Workbench` (table), `BudgetBar`, `SpendCell`, `SplitCodeButton`, `DecisionBoard`, `KpiCard`, `MoneyNumber`/`HourNumber` (tabular mono), `SourcePane`. |
| Theme | `frontend/src/theme.ts` | One override block mounted under `.ops-console` so the rest of the application's components keep their current density and type. |

Nothing outside `/operations/*` changes: same tokens, same components, same pages, same tests. Rollback is deleting one route wrapper and one directory — smaller, and safer, than the previous `make ui-rollback` (which stays available and untouched).

### 5.2 Typography and table rules for the workbench

| Role | Size / weight | Note |
| --- | --- | --- |
| Page title | 21 / 800, −0.028 em | one per page; the fact line under it is 9.8 / 400 muted |
| Section eyebrow | 8.8 / 700, +1.1 px tracking, uppercase | labels a panel, never a page |
| Body | 11 / 400 | 9.8 for secondary facts |
| Figure | 9.6 IBM Plex Mono, tabular | every hour, day, depth, confidence |
| KPI | 25 / 800 (19 for rail figures) | always with its unit and its note |
| Table header | 8.8 / 700 uppercase, 40 px | right-aligned when the column is a number |
| Table row | 40 px standard, 46 px where a row carries a state chip under its name | 44 px hit area on coarse pointers |

Rules: **no number is ever printed without its unit**; **no more than two type sizes differ within a row**; **no more than one accent per row** (brand for the line's own share, brass for logged, red for overrun); state is always word + chip, never chip alone.

### 5.3 Density and page behaviour

- Working pages use the full width; no centred maximum.
- **One scroll region per page**, always the work area. Header, filters, decision board and footer are pinned.
- Tables scroll inside their card, never the page; a wide table must declare a **column budget** and offer a `Columns` control (figure 12) rather than 3,964 px of silent overflow.
- Print: the daily report PDF keeps its current layout; only the figure labels change (§8, decision D4).

---

## 6. Backend changes — small, additive, no rewrite

Everything in §2.1 stays. Six deltas:

| # | Change | File | Why |
| --- | --- | --- | --- |
| **B1** | `report_codes()` also returns, per code, `selection_hours` and `left_after` for the *current selection* (already computed in `preview()`), so the picker needs no second round-trip. | `services/operations/seq_codes.py` | H2. Response is additive; `preview()` stays. |
| **B2** | `GET /operations/ledger?plan_id=` — one call for figure 17: codes + their lines (report, date, hours, confirmed/draft) + provenance + totals. Reuses `_ledger()` and `_scope_blocks()`; read-only. | `api/operations.py`, `seq_codes.py` | H5, R6. The data exists; it is currently only reachable per-line. |
| **B3** | `Totals` gains `lag_basis` breakdown per bucket (already computed as `planned_overrun`, `subtractable`, `slow_progress_total`) exposed as `provenance: {overrun, sp, npt, upa, other}` on the rollup and the summary. | `domain/operations/sequence.py` (pure, no I/O), `seq_codes.timeline_rollup()` | R5 — the command centre's bucket bar. No new arithmetic, only naming what is already summed. |
| **B4** | `GET /operations/documents/{id}/page/{n}` — a page image (PNG, cached, 25 MB cap unchanged) for the source pane. If imaging is unavailable, the pane falls back to the existing text evidence and says so. | `api/operations.py`, `services/operations/documents.py` | R7. Read-only, permission `ops-doc:read`, audited like a download. |
| **B5** | `OpsSettingsIn` gains `sequence_skip_credit_default` (`'separate' | 'net'`) — the value the skip board starts from — surfaced in Settings next to the existing switch. | `schemas/operations.py`, `Settings.tsx` | H3, R4. Existing `sequence_skipped_credit` behaviour unchanged. |
| **B6** | `analytics` keeps `lag_days` for API stability but its payload adds `label: "schedule position"`; the frontend column is renamed. | `services/operations/analytics.py`, `Analytics.tsx` | H6. Display-only. |

No migration is required for B1–B6. If B5 is implemented as a stored column rather than a derived default, it is **one additive column** in a separate migration, downgradable by dropping it.

---

## 7. Frontend file plan

| File | Now | Work |
| --- | --- | --- |
| `pages/operations/Overview.tsx` | 346 | **Replaced** by `CommandCentre.tsx` on the same route + permission. Keeps the recent-report list as a fourth panel. |
| `pages/operations/ReportDetail.tsx` | 1,614 | **Split**: keeps load / guard / save / submit (~450). Grid, inspector, picker, rails and boards move to `components/operations/console/`. The `PanelDialog` wrapper becomes the page frame. |
| `components/operations/report/*` | 2,346 | `ActivityGrid`, `RowInspector`, `ProgrammeRail`, `ReportSequenceSummary` are **re-skinned onto the console primitives**; `sequenceBudget.ts` vocabulary is kept verbatim (it is the reason three names cannot drift). |
| `components/operations/AssignmentPopover.tsx` | 22.7 KB | **Becomes `AssignSequencePage.tsx`** (figure 13), keeping `preview` / `apply` / `split` / `clear` semantics and its warnings. |
| `pages/operations/Plans.tsx` | 1,149 | **Split**: `ProgrammePage.tsx` (strip + register) + `SkipBoard.tsx` + `CloseBoard.tsx` + `TimelineEditorPage.tsx`. Thirteen `FormDialog`s become three full-page boards and in-place editors. |
| `pages/operations/Summary.tsx` | 737 | **Rebuilt** as the ledger page (figure 17): grouped by sequence by default, `By day` as the second view, 29 columns split into a pinned identity group + a scrollable detail group with a `Columns` control. |
| `pages/operations/Reports.tsx` | 430 | Register re-skinned; five dialogs → two pages (import, reopen) + in-row actions. |
| `pages/operations/Documents.tsx` + `SourceDialog.tsx` | 195 + 7.7 KB | Becomes the extraction review page (figure 16). |
| `pages/operations/Analytics.tsx` | 564 | Column renamed; charts re-skinned onto `InteractiveChart` (unchanged renderer). |
| `pages/operations/CalculatorPage.tsx` | new | Figure 15, driven by the live ledger payload. |
| `components/operations/console/*` | new | The primitives in §5.1. |
| `App.tsx`, `Layout.tsx` | — | New routes (`/operations/reports/:id/assign`, `/operations/programme/:planId/skip/:itemId`, `/operations/calculation`), one nav entry change, pointer from the console to the shell. **No permission changes.** |

Rough size: ~7,200 lines today; the console lands at ~7,800 with the same features — the growth is the new pages, the shrinkage is nine dialogs' worth of nesting.

---

## 8. Phases

Each phase is independently shippable and leaves the module working.

| Phase | Content | Exit condition |
| --- | --- | --- |
| **P0 — foundation** (no visible change) | Console tokens, CSS mirror, `ops-console` theme mount, primitives (`Workbench`, `BudgetBar`, `KpiCard`, `HourNumber`, `OpsPageHeader`). Backend B1, B3. | `npm run build` clean; every existing page still renders; no route, permission or API key removed. |
| **P1 — run the arithmetic where it is read** | B2 ledger endpoint; `AssignSequencePage` (figure 13); the split-button sequence cell and the rail's *left after this line*. | A line cannot be assigned without `left before` / `left after` on screen; two lines of one sequence never both print the code's verdict. |
| **P2 — the report becomes a page** | `ReportDetail` split; grid + inspector + pinned footer + unaccounted row; the skip/close boards inside the rail; `AssignSequencePage` route. | One scroll region at 1440 × 900 with nine lines; all 25 fields and every action reachable; keyboard and both themes pass. |
| **P3 — programme** | `ProgrammePage`, `SkipBoard` with the three dispositions **and** credit/write-off, `CloseBoard`, `TimelineEditorPage`. | All three dispositions demonstrable on a draft plan; the credit case demonstrably in the outcome. |
| **P4 — command centre** | `CommandCentre` on the dashboard route with the programme strip, today panel, ledger panel, lag buckets; `CalculatorPage`. | The four questions answer on one screen for a live well; the calculation page's worked example matches the domain tests. |
| **P5 — ledger and register** | `Summary` rebuilt (figure 17); `Reports` re-skin; `Analytics` rename. | Month readable without opening a report; exports byte-identical in shape. |
| **P6 — extraction** | B4 page-image endpoint; source pane; per-line evidence and inline actions; rules panel. | A DDR reaches a draft with the source beside the lines; a re-read never resets a review. |

Review points after **P2** and **P4** — those are the two where taste matters most and a course correction is cheapest.

---

## 9. Acceptance criteria

Each will become a test in the phase that lands it. None has been run.

1. **Carry-forward.** Sequence 12 at 8.000 h: a 3.000 h line leaves 5.000; a 4.000 h line leaves 1.000; assigning the next line to sequence 14 leaves 12 at **1.000 h left** and nothing moves.
2. **Lead on finish.** Sequence 12 finished at 7.000 h prints **+1.000 h = +0.042 d**, once, on the register, the ledger and the rail.
3. **Lag with no event.** A 10.000 h sequence finished at 12.000 h with allocation PT prints **−2.000 h = −0.083 d**, with no NPT, no UPA and no cause requested. Flagging the excess SP changes the label to *slow progress* and leaves the size unchanged.
4. **Buckets sum.** In every fixture, `planned overrun + unplanned (NPT + UPA + other) = total lag`, and `slow progress ⊆ overrun ∪ unplanned`. No hour counted twice.
5. **Skip A** (not needed): 3.000 h released; `planned_in_scope` −3.000; `planned_saved` +3.000; later sequences' effective cumulative days move 0.125 d earlier; the saved curve unchanged; the outcome unchanged unless credit is chosen.
6. **Skip A + credit** (your second skipping case): the same release, and the outcome rises by 3.000 h = 0.125 d, recorded as a decision in the audit log, not as a policy side effect.
7. **Skip B**: release + the receiver's logged rises by the transferred hours; the receiver may become `overrun_open` from a legal transfer.
8. **Skip C**: release + the chosen lines become unplanned; the outcome falls by their hours ÷ 24; NPT/UPA only where allocated.
9. **Picker arithmetic.** Every candidate row prints `left before`, `this line`, `left after`; an overrun is red and worded; skipped and finished rows are disabled with their reason; no second round-trip is needed to see them.
10. **One verdict.** Two lines of one finished sequence print *“of this sequence's +3.500 h”* each and never a verdict of their own.
11. **Nothing signed moves.** Drafts never enter the confirmed total; reopening withdraws a verdict and keeps the hours; submitting a report closes only what the policy says it may, with `close_source` recorded.
12. **Full page.** At 1440 × 900 the report page shows at most one scrollable region, no page-level horizontal scroll, and every field and action reachable by keyboard.
13. **Column budget.** No workbench table exceeds its declared column budget; `Summary` shows all 29 fields through a pinned identity group plus a `Columns` control, with no silent overflow.
14. **Extraction.** Each extracted line links to its page and box; the source pane renders the page or says it cannot; a re-read preserves every review decision.
15. **Nothing else moves.** No route, permission, filter, pagination option, import/export path or dialog rule changes outside `/operations/*`; `make ui-check` and the light/dark pass hold.

---

## 10. Decisions I need from you

| # | Decision | Options | My recommendation |
| --- | --- | --- | --- |
| **D1** | Is the console **module-only**? | (a) module-only layer, rest untouched; (b) adopt the console tokens app-wide later | **(a) now**, and treat (b) as a separate proposal once this module is proven. Only this module is in scope. |
| **D2** | Report surface | (a) **route page**, dialog only for a read-only peek; (b) keep the dialog and compact inside it | **(a)**. A dialog cannot be “full” while the register is behind it. |
| **D3** | Assignment surface | (a) **full page** (figure 13); (b) a wide popover anchored to the row | **(a)** for the first assignment of a line and bulk; a compact in-cell menu for re-coding one line within the grid, so the common case stays fast. |
| **D4** | Printed report | (a) keep the existing PDF layout, change only labels; (b) re-typeset the PDF in the console language | **(a)** now; (b) as a follow-up with its own review, because a signed report's layout is a controlled document. |
| **D5** | Skip credit default | (a) start the board on **write-off**, credit offered; (b) start on **credit**; (c) per workspace setting, default write-off | **(c)** with (a)'s default — the honest default is not to claim a saving nobody chose. |
| **D6** | Source pane | (a) server-rendered page images (B4); (b) client-side PDF.js canvas | **(a)** — deterministic, cacheable, works for XLSX-derived pages too, and needs no new dependency. |

If you approve D1–D6 as recommended, P0 and P1 can start on this branch immediately, and P2 lands for your review before P3 begins.

---

## 11. Risks and their controls

| Risk | Control |
| --- | --- |
| A visual layer quietly loses a field or an action | Every phase's exit condition names the field counts; Appendix C of the previous plan is carried into the new pages as a checklist; the diff is reviewed page by page. |
| Historical months read differently | Nothing recomputed for submitted or approved reports; the console reads the same ledger functions; only labels and layout change. |
| Two implementations of the arithmetic | All figures still come from `domain/operations/sequence.py`. The console renders payloads; it never sums hours in the browser except `left_after = left_hours − selection`, which B1 also supplies from the server. |
| A new design layer drifts from the design system | The console subtoken group is additive and references existing colours and radii only; `.agent/memory/design-system.md` gains a short console section; the check is that no literal colour appears in a console component. |
| The rail-scoped navigation confuses users who work across wells | The well selector stays in the top bar; the rail's well context is a link back to the rig folder. |
| Performance of the ledger page on a real programme | One aggregate per well/scope; the cached `timeline_*` columns remain the fallback; pagination at 25/50/100 rows as today. |
| Scope creep into costing | Untouched. No `ops_*` FK changes, no cost figure on any console page. |

## 12. Deliberately not in this scope

Costing integration in either direction · rewriting the saved baseline curve · new permissions or tenancy rules · the Assistant/Ollama surfaces · Well path drawing (already reworked and good) · the report PDF's layout (D4) · changing `hours ÷ 24`, three-decimal storage or any ledger rule.

---

## Appendix A — where each gap lives

`H1` `ReportDetail.tsx:597` · `H2` `AssignmentPopover.tsx:432,450` + `seq_codes.py:111,376` · `H3` `Plans.tsx:975–1145` · `H4` `Summary.tsx:171–215` (29 columns, Σ minWidth 3,964) · `H5` `ActivityGrid.tsx:445`, `RowInspector.tsx:449`, `Plans.tsx:905` · `H6` `Analytics.tsx:555` vs `Overview.tsx:203` · `H7` `reports.py:785`, `sequence.py:539` · `H8` `api/operations.py:408`, `RowInspector` *More fields* · `H9` dialog counts per page.

## Appendix B — how the figures were made

`docs/reviews/well-operations-console-figures/_generate_console_mockups.py` (Pillow) holds the tokens, type and primitives; `_fig1…_fig7*.py` render each page. Fonts are bundled in `fonts/` (Inter 400–800 instanced from the variable font the app already loads; IBM Plex Mono 400/500/600), so the rendering does not depend on the machine. Run from the repository root:

```sh
python3 docs/reviews/well-operations-console-figures/_generate_console_mockups.py   # primitives / smoke
for f in docs/reviews/well-operations-console-figures/_fig*.py; do python3 "$f"; done
```

They contain layout and the worked arithmetic only — no product logic — and they are **not** screenshots: the plan is judged from them, then built.

## Appendix C — the module's own reference material, and what mapped to what

The drilling-operations workbooks in `MODEL REPORTS/operation reports/` are the functional language this console borrows:

| Workbook sheet | What the console borrows |
| --- | --- |
| `Input-lookahead` (plan · actual · lag/lead per activity, cumulative) | The ledger's shape: one row per activity, plan and actual side by side, a signed figure with its own column. We fix the sheet's known defect: its `Plan Days` sums the whole file while `Actual Days` is one activity, so the printed lag can never be trusted. Our cumulative is per-sequence and effective. |
| `Summary` (block rows with Plan / Agency / Cause / NPT / PT / ROP) | The daily report grid and the inspector's field order. |
| `PT-NPT Datasheet` + `PT-NPT Dashboard` pivot | The four-bucket lag bar and the PT/SP/NPT/UPA split on the command centre. |
| `Time Vs Depth Graph` / `Data for Graph` | Unchanged: the analytics and well-path surfaces already draw these. |
| `Codes` sheet (activity, programme phase, operation, plan/trouble and cause codes) | The printed-mark → allocation rules panel on the extraction page; still user-editable, still never an approval. |
| `OpenWellsCodes/*.xlsx` (phase, operation, opcode families) | Read as reference families only — a printed token is evidence, never a decision. |
