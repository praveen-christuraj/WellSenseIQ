# Frontend verification at c64d530

## Priority findings

- High · Users cannot finish verification of a recorded advance in the reviewed UI. The Paths view shows only total and effective interval counts (frontend/src/components/WellPathsDialog.tsx 461–464). Repository search under frontend/src finds verifyInterval and withdrawInterval only in lib/drillingPaths.ts 278–287 and no correction control. This matters because sidetracking depends on verified new-hole activity or verified section evidence (394–396). Add interval details, status, evidence, verify/reject, correction and withdrawal actions with the backend grants and audit reasons. Verify the full path from pending advance to verified parent.
- High · A verifier without path administration can open Record advance but cannot submit. WellPathsDialog.tsx 63, 79–80, 328 and 413–416 use the verification capability, while 660 disables submission through canManage, which requires rig-well:paths. Use the same management availability and verify checks in both places. Do not broaden user grants.
- High · The annual wellbore count and engineering metre rollup API clients are unconnected. getAnnualWbCounts and getMeterage in frontend/src/lib/drillingPaths.ts 239–251 have no callers under src. Add a permission-aware and reporting-aware year selector, distinct counts and drill-down to reconciliation by well, path and section. The presence of these clients alone does not deliver management reporting.
- High · WellConfigurationDialog.tsx 384–401 offers PH and PH+MH regardless of workspace mode. An actual owner PUT using path_selection=ph with both switches off returned 409 in a fresh fixture. A conventional mh configuration returned 200 on a fresh fixture. Preserve MH, explain the prerequisite for enhanced choices and block them while unavailable. The ordinary Plan Adjustment entry also needs mode-aware validation.
- High · The Propose Main Hole shortcut opens the generic adjustment editor without passing the MH intention (Wells.tsx 863–868). PlanAdjustmentDialog.tsx 103, 283, 310, 447 starts with the switch off, allowing a revision to omit adds_path_type unless the operator toggles it. Carry explicit intent, show it in the confirmation and open any existing pending revision.
- Medium · On a reporting conflict during a read, WellPathsDialog.tsx 194–203 clears tree data without refreshing rollout settings. The render condition at 512–516 can show progress indefinitely when reporting still appears enabled locally. In-flight de-duplication at 162–179 keys on resource across generations. Invalidate stale requests and refresh settings once. Ensure history tabs are usable when opened without a tree.
- Medium · WellPathsDialog.tsx 208–212 captures tree in load but omits it from the dependency list. Returning to a history tab via load(tab, true) clears the tree and fetches only history. Settings restoration in Wells.tsx 300–318 carries the reopened tab into subsequent unrelated Paths opens because the normal click at 581 does not reset pathsInitialTab. Test fresh dialog, return from settings and save on each history panel separately.

## W01–W18 scenario evidence

The table distinguishes code inspection from execution. The fixture uses an owner, one new drilling MH and synthetic masters in a disposable SQLite database. Browser tests use Playwright and Chromium with local Vite build assets and real loopback FastAPI calls routed by the test driver. They do not reproduce a production network, proxies, HTTP/2 or PostgreSQL concurrency.

| Scenario | Evidence and remaining work |
|---|---|
| W01 | App.tsx 197 and Layout.tsx 67 use rig-well:read. Settings page uses getRollout independently of enhanced routes. |
| W02 | Disabled defaults observed in fresh fixture. Simultaneous first saves untested here. |
| W03 | Settings-first logic at WellPathsDialog 144–162. See browser observations below. |
| W04 | Read-only display and no management based on flags at 79–81 and 162. |
| W05 | History restoration gap described above. Stress switching not completed. |
| W06 | Mode eligibility and action permissions separate except verification issue above. Role combination matrix pending. |
| W07 | Fresh conventional MH fixture PUT returned 200. Full browser configuration wizard untested. |
| W08 | Generic editor opens without requested late MH preselected. Approval not exercised in this browser test. |
| W09 | Separate error codes read by api.ts 154. Conflict recovery path at WellPathsDialog 278–298. Not all denial cases exercised. |
| W10 | Action remains open during gate failure and reload. Cross-session change not simulated. |
| W11 | Static gap. No single settings refresh in read-conflict catch. |
| W12 | Conditional write field in WellboreSettings.tsx 87–91 and stale reload branch 99–105. Concurrent browser saves pending. |
| W13 | Owner edit controls gated on can_manage_rollout. Non-owner PUT and workspace switch not executed here. |
| W14 | Conventional MH initial save works with switches off. Existing edit while read-only pending. |
| W15 | Review prompt and no auto-save in WellboreSettings 172–174. Legacy database state not seeded. |
| W16 | Uncertain writes reconciled in runAction. The current summary lacks individual advance details needed for manual reconciliation. Transport reset untested. |
| W17 | Backend update and audit before commit in api/drilling_paths.py 110–127. Failure injection and cancel audit pending. |
| W18 | Existing mixed-path well with prior costs and Operations history not exercised in browser. |

## Browser and build observations

- Passed build from frontend via npm run build (TypeScript and Vite). Non-blocking warnings include browser externalization of node:fs/promises in matrixWorkbook.ts and chunks above 500 kB. This does not establish that the export function works in a browser.
- W01, W03 and W04 passed the observed owner journey. Opened Wells → Paths against a synthetic configured MH in the default disabled state. There was one GET rollout and zero requests to the four enhanced routes before navigating to settings. Opened Wellbore Settings from the prompt, chose Read-only, confirmed the PUT (200) and returned. Paths and intervals returned 200. Opening Rig history then Policy history produced one successful GET apiece. No POST to paths. The owner could then save Management enabled (200). A pre-login session refresh returned the expected 401.
- W05 partial failure reproduced. On returning via the Policy history tab the policy response arrived (200), and history rendered, yet one progress indicator remained. Only after clicking Paths & advances did the tree and intervals load. Lines 512–516 require a tree for the spinner to clear, while 189–193 fetch history alone and 539/573 render those sections independently. Rig assignment controls also require a loaded tree. Load the necessary prerequisite or scope progress to the selected tab.
- W07 display discrepancy. The 500 m drilling plan in the Wells grid showed one MH-01, one WB-001 and no PH in the dialog. Its card displayed “Planned TD —” (line 434). Confirm the source of terminal planned depth for conventional configuration before release. Keep terminal depth distinct from cumulative drilled length.
- W11 failed in Chromium. The driver delayed the browser-authorized paths read, changed the isolated workspace to disabled using the owner API (200) and released the read. GET paths returned 409. The correct warning appeared, but there was no rollout refetch, tabs stayed open and one progress indicator was still present after three seconds. No accidental POST was observed. Refresh settings once and suppress obsolete panel requests after the conflict.

The browser driver served the compiled local assets and forwarded API traffic to the isolated server. The evidence below omits credentials and generated identifiers. GET dropdown entries are conventional rig and block selectors.

```text
Owner navigation and saves
POST refresh 401
GET dropdown 200
GET dropdown 200
GET wells 200
GET rollout 200
GET rollout 200
PUT rollout 200
GET dropdown 200
GET wells 200
GET dropdown 200
GET rollout 200
GET paths 200
GET intervals 200
GET rig-assignments 200
GET policy-history 200
GET rollout 200
PUT rollout 200
GET dropdown 200
GET dropdown 200
GET wells 200
GET rollout 200
GET policy-history 200
spinner after returning 1
GET paths 200
GET intervals 200
Reporting changed during path read
POST refresh 401
GET dropdown 200
GET dropdown 200
GET wells 200
GET rollout 200
mode off while client expects management 200
GET paths 409
spinner after 3s 1
```
