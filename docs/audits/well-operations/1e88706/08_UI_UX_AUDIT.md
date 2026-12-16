# Ui Ux Audit

## Observed interface
Chromium headless loaded the built app with a disposable Sample Energy workspace and a local FastAPI database. Browser routing supplied dist and forwarded only local API calls. [Browser evidence](evidence/browser.csv) has 14 routes × 7 viewport sizes × light/dark. No positive document overflow in 196 samples. No assertion about internal scrolling or all fonts having loaded at measurement. The unnamed-buttons column is a DOM heuristic and does not compute accessible names. First attempts used an unsuitable local proxy route and disabled bootstrap during fixture creation. Both were corrected in the isolated harness.

|Page|Evidence or next check|
|---|---|
|Daily reports|[Desktop](evidence/operations-reports1366.png) · [Mobile](evidence/operations-reports390.png). Mobile navigation wraps, title and actions take roughly half the first screen. Zero rigs prompts filter advice. Show first-use direction before filtering advice.|
|Library|[Desktop](evidence/operations-library1366.png) · [Mobile](evidence/operations-library390.png). Verify agreement and ambiguous mappings using the rule table alongside its schematic. Test semantic guidance independently of exact wording.|
|Operations Dashboard|[Desktop](evidence/operations-dashboard1366.png) · [Mobile](evidence/operations-dashboard390.png). For populated charts require MD unit, baseline version, signed lead convention, current filter and accessible tabular counterpart.|
|Plans and timeline|Rig then well then version. Preserve scope and row on return. Test sticky sequence and target-depth columns at 200% zoom.|
|Documents|Separate upload from extraction. Show original, date, supplemental source and review state together.|
|Command centre|Verify jump links preserve well/scope, including a completed scope.|
|Summary|Cross-check group labels and report totals for mixed allocations before export.|
|Elapsed days|Name precedence and day origin in headings. Distinguish elapsed from logged hours.|
|Analytics|Pair the confirmed checkpoint with the actual-date source. Unknown points should remain gaps.|
|Well path|Identify survey vs casing marker, display units and tie-on method. jsdom geometry checks passed with canvas warnings.|
|Settings|Keep conditional NPT/UPA requirements visible at point of entry.|
|Guide|Guide adds well-path content. Check discoverability beside calculation explanations.|
|Calculation|Display numerator, denominator and missing-input explanation for ROP.|
|Report import|Preview headers and date conflict decisions before submission.|
|Programme editor, report editor, assign, extraction review, reopen|Report editor tested on a disposable draft. The other four routes had static review only. Verify dirty-state navigation, row focus after validation, assign preview, original vs proposed values and mandatory reason. See [navigation guard](evidence/dirty.png) and [completion chart](evidence/completion.png).|

## Review layout proposal
Keep the current design tokens, compact typography and theme switch. In the report editor prioritize well, date, scope, dirty state, missing minutes and one primary action. Follow with a keyboard-navigable activity table and source evidence beside the selected row, stacked on narrow screens. Put explanations beside cells. Keep Save separate from Confirm and Submit. ReportDetail.tsx:356–363 hides stale readiness while dirty, :583 uses the unsaved guard. Browser Back, focus return, zoom, contrast, print and populated grids remain manual gates. The design lint finding at AdvisoryPanel.tsx:137 concerns shared typography, outside Operations.
