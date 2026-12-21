# WellSenseIQ | Wellbore Settings and Paths error recovery

**Revision 3.4 · Focused implementation plan**  
Reviewed [main at 763de60, PR #250](https://github.com/praveen-christuraj/WellSenseIQ/tree/763de60a7635d096a266b12aeddefbb00e1e7eb7). This plan supersedes earlier instructions to put these controls in Workspace Settings. It addresses the five reported requests and the earlier HTTP/2 symptom. It does not replace the broader drilling and commercial roadmap.

## 1. Outcome and scope

Add **Rig & Well Management → Wellbore Settings**. The current sidebar names this group **Rigs & wells**. Add the item inside that group, after Wells. Use the existing group, with no new top-level module. The setting applies to the current workspace across all its wells. Never create a separate switch on each well.

An owner must be able to enable reporting, keep the register read-only, or enable management for authorized staff. When reporting is off, opening Paths should explain how to enable it without requesting restricted well data. Opening Paths must never create a new path. No permission, approval or workspace setting should change merely because a user opens a page.

**Scope for the implementation agent.** Change only application code needed for this feature, the related calls, permissions, error messages and approval routing. Reuse existing settings, APIs, audit and UI patterns. Preserve conventional well configuration, historical data, submitted reports, draft visibility, cost sheets and unrelated settings. Leave PostgreSQL 18.6, Docker, Compose, VM, images, network configuration, deployment settings and production flags untouched. No database execution, deploy, GitHub checks, builds, test authoring or test runs during the code-only pass. The acceptance scenarios below are for later verification.

## 2. Findings and limits of the diagnosis

The console shows four GET conflicts and one POST conflict on a well. The previous reporting-disabled message matches the backend reporting guard exactly. The POST response body was not supplied. A status of 409 alone cannot identify which write condition failed. The local repository does not establish the deployed build or the current live flag values.

| Request under /api/v1/rig-well/wells/{well_id} | Existing control | Required behavior |
|---|---|---|
| GET /paths | api/drilling_paths.py:105–110 requires enhanced reporting | Obtain settings first. Request the tree once for an eligible reader. |
| GET /intervals | Same reporting guard around line 231 | Load only after reporting is allowed and advances are needed. Keep failures separate from a legitimate empty interval list. |
| GET /rig-assignments | Same guard around line 399 | Load on the first opening of Rig history. Retain the rest of the register on a tab-specific failure. |
| GET /policy-history | Same guard around line 464 | Load on first opening Policy history. Distinguish denied, unavailable and empty. |
| POST /paths | Path permission, write flag, path origin, duplicate and revision rules | Submit only a valid explicit user action. Distinguish settings, duplicate and approval conflicts. Never retry a creation automatically. |

**Where the behavior originates**

- backend/app/services/drilling_paths.py:90–135 creates or reads a workspace record. Both flags default to false. require_enhanced_reporting rejects the four reads. require_enhanced_writes controls mutations independently. Read-only mode requires reporting on and writes off. The old message suggests a read-only preview that cannot load while reporting is off.
- frontend/src/components/WellPathsDialog.tsx:118–165 launches the four calls and getRollout together. A single rejection aborts assignment of all results. Opening the dialog also requests reference lists. Several requests may already have failed by the time the settings response returns.
- At lines 175–205 the form may close on a settings conflict. Around 390–418 Add Main Hole and Add Pilot Hole can render without a usable tree. Many controls search gateMessage for the English word “writes”. A reporting warning does not reliably disable those actions. This explains how a blocked read can be followed by a blocked POST.
- frontend/src/lib/drillingPaths.ts:204–210 already has getRollout and setRollout. The owner setting API exists. The reviewed frontend has no connected settings editor. isRolloutGate relies on message text. frontend/src/lib/api.ts:125–155 can display one error per failed call before dialog logic handles the error.
- The earlier net::ERR_HTTP2_PROTOCOL_ERROR requires separate attribution. It may have occurred on a different resource. Do not infer a proxy failure from a valid application 409.

## 3. Settings page and operating modes

### 3.1 Navigation and ownership

1. Add the navigation item to frontend/src/components/Layout.tsx and the route /rig-well/wellbore-settings beside the other guarded Rig & Well routes in frontend/src/App.tsx. Create pages/WellboreSettings.tsx following the existing page conventions. Include breadcrumb, page heading and an owner shortcut from RigWellOverview and Wells where useful.
2. Owners may change the setting. Authorized Rig & Well readers may see a read-only status and owner guidance. Hide management controls from everyone else. Use the authenticated owner capability matching backend owner(user), never a role-name comparison or a broad admin guess. If the frontend lacks reliable ownership metadata, return a server-derived can_manage_rollout Boolean for the current caller.
3. The settings page itself must load when both flags are off. It depends on the settings endpoint only. Protect navigation and direct URLs consistently. Preserve the existing server-side owner restriction on PUT. Keep company and workspace identity server-derived.
4. Add an **Open Wellbore Settings** action in the disabled Paths view for owners. Keep the originating well, filters and selected tab in safe local navigation state. On return, refresh settings before reopening the original well. No full browser reload or application restart should be required.

### 3.2 Page layout

| Element | Proposed behavior |
|---|---|
| Title | Wellbore Settings |
| Scope notice | “These settings apply to every well in this workspace.” Show the current workspace name. |
| Current mode | Disabled, Read-only, Management enabled, or Review settings. Show the saved mode separately from unsaved changes. |
| Switch 1 · Enable wellbore reporting | Allows authorized users to view paths, drilling advances, rig assignments, policies and related reports. |
| Switch 2 · Enable wellbore management | Allows authorized users to make permitted changes. Existing permissions, well status and approval rules still apply. |
| Change summary | Before and proposed mode, impact on readers and editors, last saved actor/time where authorized. Show “Default settings” when no saved row exists. |
| Actions | Save changes, Cancel and Return to Wells. Disable Save when unchanged, invalid, loading or submitting. Protect unsaved edits and show inline errors. |

Use the repository's current theme tokens, both themes, keyboard navigation, focus management, responsive layout and confirmation dialogs. Do not label the rollout approval “pilot”. PH means Pilot Hole in this application.

### 3.3 State matrix

| Reporting | Writes | Mode and behavior |
|---|---|---|
| Off | Off | Disabled. Show one explanatory state. No enhanced well GETs, no editing actions, no POST. Conventional workflows continue. |
| On | Off | Read-only. Allow permitted views and histories. Disable all enhanced changes including activation, record, verify, correct, transition, handover and policy edits. Explain who can enable management. |
| On | On | Management enabled. Apply per-action permissions, scope, state, current revision, actual evidence and approval checks before enabling actions. |
| Off | On | Existing inconsistent combination. Display Review settings. Do not silently change stored values or attempt blind writes in the dialog. Owner can explicitly select a valid mode. |
| Unknown, loading or failed | Any | Disable enhanced requests and actions. Show loading or one retryable error. Never present a network error as disabled reporting. |

**Recommended policy for new saves.** Management through this UI requires reporting. Enabling management when reporting is off should offer to enable both with explicit confirmation. Turning reporting off while management is on should offer to turn both off. Cancel preserves the old values. Reject contradictory settings submissions with an actionable validation response. Preserve independent server controls for existing integrations. Do not silently change existing write-only configurations or globally expand read access. Review any existing write-only integration before changing its server behavior.

## 4. Backend implementation

### 4.1 Reuse the existing contract

Relevant files are backend/app/api/drilling_paths.py:50–99, schemas/drilling_paths.py, services/drilling_paths.py, models/drilling_path.py and api/deps.py. Reuse the organization-unique wellbore_rollout_settings row. No additional table is required.

- GET /api/v1/rig-well/rollout must be available to the permitted settings and register audience with both flags off. Preserve required authorized consumers. The GET must not call the enhanced reporting guard. Resolve defaults safely when the workspace has no row. Prefer a non-mutating default read and create the row atomically on the first authorized save. Avoid concurrent first-read insert conflicts.
- PUT /api/v1/rig-well/rollout remains owner-only. The existing schema requires enhanced_writes and permits an omitted enhanced_reporting. The new UI must always send both saved intentions explicitly. For compatible older clients, preserve the current reporting value when omitted and validate the resulting pair. Never accept organization_id or actor identity from the form.
- Serialize conflicting saves. Use the existing updated_at as an opaque concurrency value or equivalent conditional header. If introducing a request field, update the typed schema and client together because extra fields are forbidden. Compare after locking the workspace row. Handle the no-row race atomically. A stale edit returns a distinct conflict and the latest allowed state. Require owner review before resubmission.
- Save flags and audit in one transaction. Record prior mode, new mode, workspace, authenticated actor, time and request context. Leave settings unchanged on failure. Return the canonical saved state. Avoid duplicate change events on identical saves. Restrict editor details to authorized viewers.
- Changing a switch must not create a PH/MH/ST, run historical mapping, reassign wells, approve anything, modify an AFE or alter past amounts. No automatic activation on login, install, upgrade or first visit.

The following are example request bodies for the editor. They are not operational commands.

| Owner chooses | PUT body |
|---|---|
| Disabled | `{"enhanced_reporting":false,"enhanced_writes":false}` |
| Read-only | `{"enhanced_reporting":true,"enhanced_writes":false}` |
| Management enabled | `{"enhanced_reporting":true,"enhanced_writes":true}` |

### 4.2 Return distinguishable errors

Keep current HTTP semantics and existing human-readable detail for older clients. Add a stable machine code via an existing compatible error envelope or a documented response header readable by the same-origin client. Preserve it in ApiError.code. Do not replace meaningful conflicts with HTTP 200 and an empty result. Keep fallback recognition of legacy text narrowly scoped to rollout responses during mixed-client deployment.

| Suggested code | Status | UI handling |
|---|---|---|
| WELLBORE_REPORTING_DISABLED | 409 | Clear enhanced data, refresh settings once, show Disabled and the correct destination. |
| WELLBORE_WRITES_DISABLED | 409 | Preserve typed values safely for the same authorized user. Suspend submit. Switch to read-only if reporting is still enabled. |
| ROLLOUT_STALE | 409 | Show the newer owner change and require review. Do not overwrite it automatically. |
| PATH_ALREADY_EXISTS | 409 | Refresh the tree once, show the existing PH or MH and offer to open it. No replay. |
| PLAN_NOT_APPROVED / PLAN_SUPERSEDED | 409 | Show the current approval or revision problem and a link to the relevant adjustment. |
| PATH_REVISION_REQUIRED / INVALID_SCOPE | 422 | Explain the invalid request at the relevant field and direct the user to the proper workflow. |
| Permission denied | 403 | Preserve the existing permission boundary and identify the required action. Do not suggest enabling reporting as a remedy. |
| Missing or inaccessible well | 404 | Clear stale selection and return to the permitted register. |

Use these messages in both client and server guidance.

- **Disabled** — “Wellbore reporting is off for this workspace. A workspace owner can enable it under Rig & Well Management → Wellbore Settings.”
- **Read-only** — “You can view wellbore records. Management is off for this workspace.”
- **Settings unavailable** — “Wellbore settings could not be loaded. Try again.”
- **Revision required** — “This well already has a drilling path. Use Plan Adjustments to propose a Main Hole.”

### 4.3 Distinguish actual write races from backend failures

The shared _flush helper in backend/app/services/drilling_paths.py around lines 231–246 also converts any exception from db.flush() other than HTTPException into a concurrent-change 409. This is a further possible explanation for a POST conflict. It cannot explain the four reporting checks. For the path creation transaction, distinguish these outcomes before assigning a remedy.

1. Lock the scoped well before checking existing paths, then read the current state again under that lock. Reuse the existing locking pattern. Number allocation by itself does not protect an earlier eligibility check. Keep one lock order with configuration and approval workflows.
2. Map a known path uniqueness collision to PATH_ALREADY_EXISTS only when the constraint and identity match. Map a recognized conflicting concurrent edit to PATH_CONCURRENT_CHANGE with a refresh action. Roll back on failure before any follow-up read.
3. For unrelated persistence failures, use the existing internal error handler with a safe request ID. Preserve the original exception for restricted server diagnostics. Never expose SQL, stack traces or secrets to users. Inspect other callers before changing a shared helper. Keep changes local to path creation if a shared change would affect unrelated workflows.
4. Verify the effective read authorization on the four GETs and settings endpoint, including shared dependencies. Keep the existing organization and well access checks. Match the module's documented read permission and existing authorized owner behavior. Do not assume a visible menu proves an API permission.

**Later verification for W09.** Distinguish a known duplicate, an actual concurrent edit and an unrelated flush failure. Only the first two should receive conflict guidance. All three must leave no partial path or audit entry from the failed transaction.

## 5. Frontend request sequence

### 5.1 One settings decision before any well request

Implement a shared workspace-aware settings reader in frontend/src/lib/drillingPaths.ts or an adjacent hook. Reuse the existing API wrapper. Keep the same data source in the settings editor, Wells and WellPathsDialog.

1. On open, use the stable authenticated workspace, user and well ID. Cancel or invalidate the previous load, clear previous well data and reset transient status. Confirm the user has the existing permission to read the well. Never render well A's tree while selecting well B.
2. Await getRollout() first. Coalesce concurrent reads within the same workspace and session. Do not launch getPathTree, listIntervals, listRigAssignments, listPolicyHistory, meterage, annual reports, mapping preview or write-only form choices in this request group.
3. If settings cannot be obtained, show a single recoverable error with Retry. If reporting is off, stop after the settings response. Hide creation buttons and empty-tree prompts. Render the disabled view. An unavailable tree must never be interpreted as a well without paths.
4. Once reporting is confirmed, request the selected well's path tree. Load advances when needed on the Paths & advances tab. Request rig and policy history only on opening their tabs. Load rig or policy pickers only when an authorized editor opens the relevant action. Keep loading, success, empty, denied and error states per panel.
5. Compute controls from typed flags and successful data, never from message text. Remove every gateMessage.includes('writes') branch, including submitDisabled. Guard the event handler and submission itself as well as the button. Require a valid current tree before acting on its paths.
6. On successful settings save, use the server response, invalidate old scoped data and notify open views in the same workspace. Refetch only the now-eligible active panel once. Invalidate on account/workspace changes and refresh stale permissions on focus or explicit refresh. Clear all cached data on sign-out. Never use a browser-stored flag as server authority.
7. Use an in-flight request key and a generation counter or AbortController. Depend on well.id rather than a recreated well object. Ignore late responses after switching well, closing a dialog, changing workspace or disabling reporting. Cancelled requests produce no user alert. Ensure component remounts, tab switches and parent refreshes cannot start duplicate request loops.

Illustrative client logic follows. Adapt names to the existing auth and React conventions.

```text
onOpen(workspace, user, well):
    clearPreviousWellAndBlockActions()
    if noReadAccess: showDeniedAndStop()
    settings = await loadSettingsOnceForSession()
    if staleOrClosed: return
    if settingsFailed: showSettingsRetryAndStop()
    if reportingOff: showDisabledAndStop()
    tree = await loadCurrentWellTree()
    if staleOrClosed: return
    if treeFailed: showTreeErrorAndStop()
    renderTreeOrConfirmedEmptyState()
    loadOnlyVisiblePanel()

canManage = settingsLoaded AND reportingOn AND writesOn
            AND currentWellLoaded AND treeReady AND eligibleScope
canChangePath = canManage AND hasPathPermission AND allowedTransition
canRecordAdvance = canManage AND hasVerificationPermission AND eligiblePath
```

The server remains authoritative. A settings change between preflight and execution can legitimately produce one conflict. Recover from it without starting an automatic request cycle.

### 5.2 Preserve real errors

The app-wide API wrapper can notify on each HTTP failure before local handling. Use a narrowly scoped managed-error option for requests coordinated by the dialog. The coordinator must handle every failure, deliver one clear notification for an unexpected outage and provide per-panel recovery. Do not globally mute 409s or swallow errors with empty arrays.

If several reads already in flight return the same settings conflict, invalidate the generation, coalesce one settings refresh and stop. If the refresh still contradicts the server, present a synchronization issue with manual Retry. Do not recurse. Keep a genuine duplicate, pending approval, 403 or 422 on its own handling path. Preserve existing authentication renewal behavior.

## 6. Prevent the POST /paths conflict correctly

The supplied console shows HTTP 409 without response detail. Inspect the actual detail or stable code when available. With a conventional request from submitAddPath the payload defaults to original. A disabled write flag is a leading possibility. Where an existing path requires a revision, an invalid original request can instead return 422. Enabling reporting alone does not permit changes.

| Well state | User action | Required command |
|---|---|---|
| Unknown, inaccessible, reporting off, or tree failed | View guidance or Retry | No POST. Do not offer initial creation. |
| Reporting on, writes off | View existing register | No POST. Offer management guidance only. |
| Both on, user lacks path rights | View according to permission | No path mutation. Do not infer edit rights from ownership of a different module. |
| Eligible new drilling well with confirmed empty tree | Select original MH alone, PH alone or PH+MH | Prefer Well Configuration and its ensure_default_paths transaction with path_selection set to mh, ph or ph_mh. Use the standalone original command once only for a permitted single original path. Avoid two independent original POSTs for PH+MH. |
| PH exists, MH absent | Add Main Hole | Open Plan Adjustment with the PH preserved and the MH proposal selected. Create no new original path. |
| MH proposal pending | Review proposal | Open the existing pending revision. Do not issue a duplicate path request. |
| Relevant approved MH revision | See activated MH | Let approval activate the path. Reload the tree. Where explicit activation remains necessary, reference the approved adjustment with origin added_by_revision and the matching plan_adjustment_id. Keep retries idempotent. |
| PH or MH already exists | Open existing record | Disable duplicate type creation. Validate again under the server's transaction lock. |
| Incident on a verified parent | Initiate Sidetrack | Use the field-decision command for that parent. ST cannot be preplanned through POST /paths. Retain evidence, date, ownership, kickoff and lifecycle checks. |
| Completion-only, deleted or closed scope | View permitted history | No new drilling path. Never reopen the well automatically. |

### Submission behavior

- Reuse the server's path guards in services/drilling_paths.py around _resolve_mh_authority and create_path. Preserve owner/role separation, current-approved revision checks and real conflict status codes. Never bypass an approval to eliminate a console message.
- In WellPathsDialog replace generic Add buttons with state-specific actions. Coordinate with Wells.tsx, PlanAdjustmentDialog.tsx, WellConfigurationDialog.tsx and existing services/sow_adjustment.py approval handling. Do not reset PH or the spud date. Do not require PH for direct original MH.
- Record Advance and verification controls must use rig-well:verify consistent with the backend. Path management, transitions, assignments and policies use their existing permissions. Keep import authority independent. Do not grant all actions via rig-well:paths. Eligibility of an ST as a parent or advance target comes from the engineering lifecycle, independent of the rollout toggle.
- Prevent double click and repeated Enter while pending. On success refresh once and select the returned identity. On 409 preserve the proposed data and related scope, show the correct conflict, and offer a safe explicit next action. Current runAction closes the form on a gate error. Preserve the user's work in memory while access remains authorized. Clear it on sign-out or workspace change.
- On timeout, dropped connection or uncertain POST outcome, read the current authorized tree before offering a retry. Do not replay mutations on reconnect. Reuse the same idempotency key if supported. No creation on dialog mount, refresh, tab change or successful settings update.

## 7. Separate HTTP/2 transport investigation

The console also showed net::ERR_HTTP2_PROTOCOL_ERROR earlier. A completed 409 with a JSON body is an application response. A reset or incomplete HTTP/2 transfer can happen on a different request. Fixing rollout behavior cannot guarantee a transport repair.

1. In the later diagnostic phase identify the failed resource, method, time, browser network status, protocol, request ID and whether response headers arrived. Compare its timestamp with the deployed frontend/API revisions, Vercel request logs and Render logs. Redact authorization headers, cookies, tokens, personal data and well identifiers before sharing evidence.
2. If the resource is an asset or unrelated endpoint, track that incident independently. If the API received the request and returned a full response, inspect the proxy or connection path for truncation, timeout, encoding or reset evidence. If it never arrived, isolate the failure before proposing server changes. Preserve the established route and same-origin API convention.
3. In the UI, an aborted obsolete read is silent. A genuine network failure has a clear connection message and safe manual retry for reads. Never report it as a disabled feature, a successful save or an empty history. Treat failed write outcomes as unknown until reconciled.
4. Make no speculative Vercel, Render, HTTP version, reverse-proxy, Docker or PostgreSQL changes as part of this application fix.

## 8. Implementation order and file ownership

| Step | Main files | Output |
|---|---|---|
| 1 | backend/app/services/drilling_paths.py, api/drilling_paths.py, schemas/drilling_paths.py | Correct messages, explicit conflict categories, safe defaults, role protection, atomic save and stale-edit handling. |
| 2 | frontend/src/lib/api.ts, lib/drillingPaths.ts, shared state hook | Typed settings, mode decisions, preserved error reasons, cancellation and scoped cache invalidation. Avoid unrelated API changes. |
| 3 | frontend/src/App.tsx, components/Layout.tsx, pages/WellboreSettings.tsx, RigWellOverview.tsx, Wells.tsx | Navigable owner controls under Rig & Well Management, saved values, read-only status and return navigation. |
| 4 | frontend/src/components/WellPathsDialog.tsx | Settings-first sequence, guarded tabs and actions, no error-string gating, preserved form state. |
| 5 | PlanAdjustmentDialog.tsx, WellConfigurationDialog.tsx, lib/sowAdjustment.ts, backend approval and path services where necessary | Correct initial PH/MH, late MH, duplicate and ST routing. No duplicate path activation. |
| 6 | Other callers of gated endpoints, including annual counts, meterage, historical preview and policy resolution | Consistent settings behavior without changing conventional reports, editing permissions or unrelated workflows. |

Keep changes small and connected. Avoid adding a second settings store, a second owner permission model, or a temporary hardcoded true value. Any broader historical mapping, AFE, cost or annual accounting redesign stays outside this focused task.

## 9. Acceptance scenarios for later verification

These are future observations to collect, not a claim that the code has been exercised.

| ID | Scenario | Required result |
|---|---|---|
| W01 | Open Wellbore Settings as owner while both flags are off | Page loads. Both persisted states are clear. No well history call is needed. |
| W02 | First use with no workspace setting row, including concurrent sessions | Safe defaults. No automatic enablement, duplicate row or initialization conflict. |
| W03 | Click Paths for either reported well with reporting off | At most one settings read per open if uncached. Zero calls to the four gated GET routes and zero POSTs. One actionable message. |
| W04 | Enable reporting only and return to Wells | Paths load without restart. Editing unavailable. No POST. Actual empty history differs from an error. |
| W05 | Open rig and policy tabs, switch quickly and refresh | Only eligible visible panels load. No repeated request loop or stale results. |
| W06 | Owner enables both settings, normal user has read-only rights | Owner change is audited. No user gains extra permissions. |
| W07 | Authorized user creates a conventional MH without PH | One valid original transaction, no placeholder pilot or extra well. |
| W08 | PH active, MH absent, then approval | Add Main Hole opens a revision. Approval creates exactly one MH. PH remains active with history intact. |
| W09 | Duplicate, stale or unauthorized path request | Specific 409, 422 or 403 handling. No silent override, repeated submission or misleading rollout notice. |
| W10 | Owner switches writes off while a form is open | Submit is prevented or handled once. Inputs survive for the authorized session. No automatic replay. |
| W11 | Reporting disabled while reads are in flight | One refresh, one notice, no new restricted requests. Previous data cannot leak into another well. |
| W12 | Two owners save different modes concurrently | Stale owner must review latest state. No silent overwriting. |
| W13 | Non-owner opens route, attempts PUT or changes workspace | Server rejects unauthorized writes. New workspace loads its own flags. |
| W14 | Management off, reporting on, conventional single-MH edit | No loss of ordinary supported legacy functionality. Enhanced changes remain blocked. |
| W15 | Existing reporting-off/writes-on state | Owner sees a review prompt. No automatic changes or blind POST from the dialog. |
| W16 | HTTP/2 reset on GET and uncertain POST | No false 409 or empty-result interpretation. Read retry is safe. POST outcome is reconciled before another action. |
| W17 | Successful settings save, failed settings save and cancel | Correct before/after audit on success, no partial change on failure, no change on cancel. |
| W18 | Reopen a well with prior PH, MH, ST, cost and Operations history | IDs, approvals, histories, quantities, costs and original spud remain intact in every mode. |

## 10. Instruction for the implementation agent

Implement sections 1–8 in the application. Preserve sections 9–10 for later verification and handover. Read current repository conventions and keep existing security and engineering safeguards. Work through the owner UI, settings API, four GETs and write path as one change. Do not solve the error by forcing flags on, hiding all conflicts, swallowing network failures or granting broader rights. The expected outcome is zero avoidable restricted calls during ordinary disabled use, plus precise handling of legitimate conflicts.

Return a concise summary of the exact files and actions changed, how an owner enables reporting and management from Rig & Well Management, and any genuinely unresolved transport or workflow issues. Do not claim the live deployment is fixed. No tests, builds, CI, database activity, deployment or production settings changes during this coding pass.
