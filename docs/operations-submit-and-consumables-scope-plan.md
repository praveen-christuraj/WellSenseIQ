# Daily report submit error + Daily cost consumables: bulk scope and set-to-scope prompt — plan

**Status: implemented 2026-11-30** (all three defaults approved as written; outcome and verification recorded in `.agent/memory/project.md`). The text below is the approved plan.

Scope of this plan (nothing implemented yet; awaiting approval):

1. **Well Operations → Daily report → Submit** answers `GET …/submit` "not offered" (browser shows 500).
2. **Daily cost sheet → Consumables**: bulk assign Activity / sub activity / section / phase / depth for selected lines (parity with Services).
3. **Daily cost sheet → Consumables → Add from set**: after usage quantities are entered, prompt for Activity / sub activity / section / phase / depth before the lines are added.

Per instruction: no pytest and no `gh` checks are run for this work.

---

## 1. Submit error — root cause

### What was observed

```
:8081/api/v1/operations/reports/<id>/submit   → 500 (Internal Server Error)      [browser console]
{"detail":"This action (GET) is not offered at /api/v1/operations/reports/<id>/submit. …"}   [body / pop-up]
```

### What the code does (verified, not inferred)

| # | Check | Result |
|---|---|---|
| 1 | Where the message comes from | Only the **405** branch of `http_error` in `backend/app/main.py:234-240`. It quotes the method the **API actually received** → the API received a **GET**. |
| 2 | The route | `POST /api/v1/operations/reports/{report_id}/submit` exists (`backend/app/api/operations.py:820`, capability `ops-report:submit`). |
| 3 | The caller | The only caller is `submitReport()` in `frontend/src/lib/operations.ts:1767` → `{ method: 'POST', action: 'Submit report' }`. |
| 4 | History | `submitReport()` has sent `POST` since it was introduced (commit `9d0427b`, 2026-11-17). `api()` has forwarded `method` since `45e3922` (2026-10-30). Checked `main` **and** the recent Arena branches (`a7b29203`, `9e9daf92`, `1e37ea21`, `17de86b7`, `deed9d94`, `ce91c61f`) — all `POST`. |
| 5 | Other GET paths to that URL | None: no `<form>`, `<a href>`, `window.location`, service worker or `<Link>` targets `/submit`. |
| 6 | Reproduction on this code | `GET …/submit` → **405 Method Not Allowed**, `Allow: POST`, exactly the observed message — under uvicorn directly, under the FastAPI test client, and through a Vite dev proxy on `:8081`. `POST …/submit` reaches the handler (404 "Report not found" for a fake id, i.e. routing + auth work). The API **never** answers 500 on that path. |

### Conclusion

The request that reached the API was a **GET the application never sends**, and the status the browser displayed (**500**) is **not** what the API returns (**405**). Both the method and the status were rewritten between Chrome and FastAPI. That points at an intermediary on the path to `192.168.101.63:8081` (reverse proxy / web security filter — one that re-issues bodyless POSTs is the usual culprit), a browser extension, or a page build that is not from this repository. It is **not** a defect in the submit route, its authorization or its refusal chain (the 422/409 gates documented in `docs/daily-cost-register-errors-plan.md`).

### Proposed changes (small, no behaviour change)

**A1. `backend/app/main.py` — 405 branch of `http_error`**

- Log the event at WARNING (today only 404s are logged): method, path, `Allow`, `User-Agent`, `X-Forwarded-For`, `Referer`. After deploy, the API log shows what the intermediary did.
- Message rewritten to be actionable and honest about direction:
  > "A {method} request reached {path}; this action only accepts {allowed}. The page always sends it as {allowed}, so a {method} here means a proxy, security filter or browser extension rewrote the request. Try another browser or network; if it repeats, report it with the time and the API version {API_VERSION}."
  `{allowed}` is read from the `Allow` header Starlette already attaches.
- Status stays **405** with `Allow: POST`. No route, permission, or validation change. No `API_VERSION` bump (no surface change).

**A2. `frontend/src/lib/operations.ts` — optional defensive mitigation**

- `submitReport()` and `approveReport()` are the only bodyless POSTs on the report page. Send `body({})` (→ `Content-Type: application/json`, 2-byte body) so an intermediary that mishandles bodyless POSTs is sidestepped. Verified: the handler ignores the body (the request still routes to `submit_report`). Zero functional impact; recommend yes.

**A3. Diagnostic the user can run in one minute (confirms A1's log)**

DevTools → Network → press Submit → on the `/submit` row read **Request Method**, **Status**, and response headers `server`, `via`, `allow`. Repeat in a private window and from another machine / phone hotspot. If Chrome shows `POST` but the API log (after A1) shows `GET`, the proxy is confirmed.

---

## 2. Consumables — bulk assign Activity / scope / depth (parity with Services)

### Current state

- Services `LineGroup` gets `onBulkEdit` → `DailyCostBulkScopeDialog` (service-specific: AFE rates, charging basis, allocation rows).
- Consumables `LineGroup` has selection + **Delete selected** only (`frontend/src/pages/DailyCostSheet.tsx:1583-1593`).
- Consumable input type: `DailyCostConsumableInput` (`frontend/src/lib/dailyCost.ts:189`) — `activity_id`, `sub_activity_id`, `hole_section_id`, `phase_id`, `actual_depth`, `actual_depth_unit`, `quantity`, `vendor_id`, `party_name`, `override_rate/reason`, `remarks`, `category`, `item_kind`, `item_id`.
- Backend rules the dialog must mirror (`backend/app/services/daily_cost.py`): sub activity **required**, must belong to the well + Activity + sheet scope (`_get_sub_activity`, :1356); hole section **required** for consumables (`_normalise_catalogue_line` → `require_section=not tangible`, :1983); phase must belong to the section; UPA/NPT need a vendor or party; Planned → party "Not Applicable".

### Changes — frontend only (no API, schema, migration or permission change)

**B1. New `frontend/src/components/daily-cost/DailyCostConsumableScopeDialog.tsx`**

- Props: `open`, `title`, `subtitle`, `mode: 'bulk' | 'new'`, `count`, `baseline`, `reference`, `wellId`, `scope`, `initial?` (pre-filled values), `onClose`, `onApply(assignment)`.
- Fields:
  - **Activity** (required) → drives the sub-activity list and the Planned/UPA/NPT classification.
  - **Well sub activity** (required; filtered by well + scope + Activity; shows the responsible party).
  - **Hole section and phase** — bulk mode: radio *Keep each line's scope* / *Set one section and phase for all*; new mode: section required, phase optional. No-phase = whole section.
  - **Actual depth** — radio *Keep* / *Set one depth for all* (not offered in new mode: new lines have none), number ≥ 0, unit m/ft.
  - **Quantity** — bulk mode only: radio *Keep* / *Set one quantity for all* (default keep — usage is item-specific).
  - Read-only line: *Responsible party* — Planned → "Not Applicable"; UPA/NPT → the sub activity's responsible party (error if empty).
- Validation mirrors the backend sentences; errors in `role="alert"`; `FormDialog` (Cancel-only close, dirty guard); tokens only; both themes.
- Returns `ConsumableScopeAssignment = { activity_id, sub_activity_id, section: 'keep' | id | null, phase: 'keep' | id | null, depth: 'keep' | { value, unit }, quantity?: 'keep' | string, party_name, vendor_id }`.

**B2. `frontend/src/pages/DailyCostSheet.tsx`**

- `selectedConsumableLines` memo (same shape as `selectedServiceLines`).
- `consumableBulkOpen` state; Consumables `LineGroup` receives `onBulkEdit={() => setConsumableBulkOpen(true)}` and `bulkEditLabel="Assign activity / scope / depth"` (button appears only with ≥ 1 selected, exactly like Services).
- `applyBulkConsumableScope(assignment)`: maps the selected indices through the assignment honouring the keep modes, sets `vendor_id`/`party_name` per classification, then clears the selection, closes, resets the preview and shows "N consumable line(s) updated in the draft. Preview will validate the changes; save to commit them."
- Renders the dialog (open only while `editable`).

**B3. `frontend/src/lib/dailyCost.ts`** — export the `ConsumableScopeAssignment` type next to the consumable input type.

---

## 3. Consumables — Add from set prompts for scope before adding

### Current state

`Add from set` → `CostingSetPickerDialog` → `pendingConsumableSet` → `AdvancedSelectorDialog` (`quantityEntryOnly`) → `onAdd={addConsumableSetUsage}` pushes the lines **immediately** with an auto-picked Activity (first Planned activity, or the first service line's), its sub activity, `baseline.sections[0]` and its first phase (`DailyCostSheet.tsx:829-870`). Every line then needs an individual edit.

### Changes — frontend only

**C1. `DailyCostSheet.tsx` — two-step flow (quantities → scope → add)**

- New state: `pendingConsumableUsage: { set: CostingSet; rows: AdvancedSelectorSelection[]; quantities: Record<string, string> } | null`.
- `AdvancedSelectorDialog.onAdd` becomes step 1: apply today's skip rules (unavailable / no locked price / already on the sheet), stash the accepted rows, return `null` → the selector closes.
- Step 2 opens automatically: `<DailyCostConsumableScopeDialog mode="new" …>` titled *"Place N consumable usage line(s) from “<set name>”"*, subtitle listing the accepted items (`code · name · qty`) and the skipped count. Fields pre-filled from the sheet's context (last consumable line's Activity/sub activity/section/phase if any, else first Planned activity + its sub activity + first section/phase), so the common case is one click.
- **Apply** → build the lines exactly as today (category by kind, currency and rate from the locked snapshot, party per classification) but with the chosen scope, push to `payload.consumables`, reset the preview, notice "N line(s) added from “<set>” under <Activity> · <section>. Review, then save."
- **Cancel on the scope step** → returns to the quantity selector with the entered quantities intact (not a silent loss). **Cancel on the selector** → discards both.
- `addConsumableSetUsage` (auto-placement) is removed — replaced by the two-step flow.

**C2. `frontend/src/components/AdvancedItemSelector.tsx`** — add optional `initialQuantities?: Record<string, string>`, consumed by the open-effect (`setQuantities(initialQuantities ?? {})`). Backward compatible; the AFE estimate and tangible picker are untouched.

### Out of scope (not changed)

Tangibles (bulk edit and set flow), the Services bulk dialog, every API/schema/permission surface, the submit refusal chain (422/409 gates).

---

## Verification (per instruction: no pytest, no `gh` checks)

- `cd frontend && npx tsc -b --noEmit && npm run build`.
- `make ui-check` (design-layer assertions, both themes).
- `make daily-cost-check` (existing jsdom regression check for the daily sheet — confirms nothing it covers regresses).
- Service-level script against a throwaway SQLite DB for A1 (GET → 405 + new message + log line; POST with `{}` body → reaches the handler). Not pytest.
- Browser pass on the dev server, light and dark: (1) select ≥ 2 consumables → *Assign activity / scope / depth* → grid, preview and save; (2) *Add from set* → quantities → scope prompt → lines carry the chosen scope; (3) Cancel on the scope step returns to the quantities.
- Update `.agent/memory/project.md` (durable decisions) and run `make graph` (one new component file).

## Decisions to confirm (defaults in brackets)

1. Bulk **quantity** keep/assign for consumables, like Services? **[yes, default keep]**
2. "Add from set" scope step applies **one scope to the whole batch** (per-item allocation stays a Services-only feature)? **[yes]**
3. Apply the optional A2 (`{}` body on submit/approve POSTs)? **[yes]**
