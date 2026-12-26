# WellSenseIQ for Android

**Read-only first release · Decision paper and implementation plan**

Prepared for product, engineering and IT review against WellSenseIQ main, commit `f2cfb52`. The supplied proposal informed the platform and release strategy. The route inventory below comes from source inspection. No live API or Android device was tested. All new controls and targets are proposals.

## The first outcome to prove

A manager opens the app, sees which wells are behind plan or over budget, selects a rig, opens a well, follows the variance to its contributing dates and downloads an authorized report. The same user, filters and reporting cutoff must produce the same figures on the web.

**Build this first:** sign in → Business dashboard → rig → well → AFE and daily trend → back to the same filtered dashboard. Deliver an installable internal pilot before expanding the feature list. This single journey validates authentication, permissions, mobile charting, filter continuity and financial accuracy together.

## Release boundaries

| Milestone | Deliverable | Approval evidence |
|---|---|---|
| 0.1 · Technical proof | Android shell, session handling, a real staging dashboard and one well | Compare two permission profiles and a cold restart |
| 0.2 · Management pilot | Business dashboard, drill-downs, well cost summary and report viewer | Signed comparator worksheet and device walkthrough |
| 0.3 · Operations pilot | Operations dashboard, well summary, time–depth and links to authorized daily reports | Drilling, Completion and multi-path examples |
| 1.0 · Internal release | Published reports, CSV and filed document downloads, policy enforcement and support pack | Download audits, revocation, performance and rollback evidence |
| Later read-only releases | Advanced Cost Intelligence, usage matrices, generated PDFs and XLSX where required | Separate parity and data-distribution approval |

## Decisions proposed for approval

- **Flutter and Dart**, Android first. Keep the existing React application and FastAPI backend. One database, one set of business rules. Keep iOS possible without committing to it.
- **Online-first.** No persistent database of company data on the phone. Authorized downloads are a deliberate exception. Internal managed distribution first.
- **Submitted data by default** where supported. Include Drafts stays available only where the source permits it. Clearly identify dashboards with fixed status rules.
- **No business writes**, including for owners. No approvals, form edits, AI actions, report design, configuration, account administration or write-enabled WebViews. Session and approved audit events remain necessary.

> Release only when IT can demonstrate that a mobile session cannot change business data, including through a direct API request. Keep existing infrastructure and web behavior intact.

# 01 · Architecture and code ownership

## Repository decision and folder creation

**Use the existing [WellSenseIQ repository](https://github.com/praveen-christuraj/WellSenseIQ).** Arena.ai creates the project files on its own feature branch during stage B. This plan is committed first so the agent can read it from GitHub. No separate repository, submodule or developer workstation is needed.

```text
WellSenseIQ/
├── backend/                Existing FastAPI service
├── frontend/               Existing web app
├── mobile/                 New standalone Flutter project
│   ├── android/            Android runner and Gradle files
│   ├── ios/                Optional generated runner for future use
│   ├── lib/
│   │   ├── main.dart
│   │   ├── app/
│   │   ├── core/
│   │   ├── features/
│   │   └── shared/
│   ├── assets/
│   ├── test/
│   ├── integration_test/
│   ├── .gitignore
│   ├── README.md
│   ├── pubspec.yaml
│   └── pubspec.lock
├── docs/mobile/            Plan, Arena prompt and pilot evidence
└── docker-compose.yml      Unchanged
```

### Stage B setup in Arena’s cloud workspace

1. Confirm the Arena branch, repository root and clean starting state. Inspect `mobile/` for existing or untracked files. If a project exists, extend it in place after reviewing its structure. For a partial scaffold reconcile files individually. Never run a generator over existing work.
2. Check `flutter --version`, `dart --version`, `flutter doctor -v`, Java and Android SDK availability. Record tool versions. If the directory is absent, run the following from the **repository root** using the approved organization identifier. The example uses a development namespace pending confirmation of the permanent package name.

```sh
flutter create --platforms=android,ios --org com.wellsenseiq.pilot --project-name wellsenseiq_mobile mobile
```

3. Replace the sample counter and sample tests. Set the display name to WellSenseIQ Mobile. Keep Android as the only pilot build target. The iOS runner is preparation only. Add real source, test, documentation or asset files as needed since Git does not track empty folders. Keep the app lockfile and required Gradle wrapper files. Exclude SDK caches, build products, IDE metadata, local properties, signing keys and secret environment files.
4. If Flutter cannot run in Arena, hand-author the portable Dart source, pubspec, fixtures, tests and setup documentation. Record missing runner generation and dependency resolution explicitly. Generate the remaining files in a separate temporary scaffold when tooling becomes available and review the differences. Never fabricate a lockfile or claim build readiness.
5. Document the supported SDK, build modes, fixture startup, permitted staging settings and verification commands in `mobile/README.md`. For the default synthetic pilot, run these inside `mobile/` when tooling is available.

```sh
flutter pub get
dart format --output=none --set-exit-if-changed lib test integration_test
flutter analyze
flutter test
flutter build apk --debug
# Run with a provisioned Android device or emulator
flutter test integration_test
```

6. Verify the diff contains only the new app and pilot documents. Review existing CI and hosting path filters for unintended mobile-triggered deployments. Report any conflicts for separate review. Folder separation alone does not guarantee deployment isolation.

## What the repository supports today

The web app uses React and TypeScript. FastAPI exposes versioned endpoints under `/api/v1`. Existing services already calculate costs, report permissions and operational KPIs. The reviewed root contains no mobile project. Several web reports are rendered in the browser. A mobile export cannot be inferred from a web Print button.

**Proposed connection:** managed Android app → approved HTTPS gateway → existing FastAPI application → existing domain services → existing PostgreSQL 18 database. Keep the database private. No new public ports, database replica, Compose changes or parallel calculation service.

## Technology choice

Flutter fits dense tables, mobile-specific charts, Android navigation and later cross-platform expansion. React Native is a reasonable alternative if the team will support TypeScript exclusively. React web components, browser print CSS and browser cookies would still require adaptation. Use one framework. Confirm the support owner, Flutter SDK, Android SDK, JDK and device fleet during the first sprint. Pin approved versions in the build instructions and commit the app lockfile.

| Proposed location | Responsibility |
|---|---|
| `mobile/pubspec.yaml`, `mobile/android/` | App dependencies, package ID, environments and Android configuration |
| `mobile/lib/app/` | Startup, routing, session gate, theme and permissions |
| `mobile/lib/core/` | HTTP, rotating credentials, errors, decimal formatting, dates, filters and safe file handling |
| `mobile/lib/features/` | Auth, business, wells, costs, operations, reports and downloads as separate folders |
| `mobile/lib/shared/` | KPI, chart with accessible table, filter summary, report row, empty/error states |
| `mobile/test/`, `mobile/integration_test/` | Sanitized contract fixtures, widget tests, device journeys and isolation tests |
| `docs/mobile/` | Endpoint matrix, permission matrix, release steps, parity ledger and decisions |

Use feature repositories with typed response models and immutable screen state. A single state library such as Riverpod, one router and one HTTP client are sufficient. Keep widgets free of API calls and financial formulas. Prefer platform APIs for file selection and secure storage. Review library maintenance, commercial licensing, accessibility and Android support before adding packages.

## Backend change policy

Reuse existing responses when correct and bounded. For a missing contract, document the gap, payload size and client need before adding a narrow adapter. Adapter code must call the same services and authorization checks as the web route. Keep old response shapes working. Add API tests and update route inventory for each addition. Keep server work in separate commits.

**Build isolation:** run the mobile pipeline only for mobile or relevant contract changes. No Flutter tools in the API or web production images. No signing keys, workspace tokens, production files or real reports in Git.

# 02 · Read-only security and sessions

## The highest-priority engineering decision

The existing sign-in flow issues a bearer token and sets an HTTP-only refresh cookie scoped to `/api/v1/auth`. The same user may have editing rights on the web. Hiding edit controls cannot reduce a bearer token’s authority. Before issuing pilot credentials, establish a server-enforced read-only boundary.

1. **Prototype safely.** Use a dedicated read-only staging account and synthetic data. Check whether its permissions already enforce every negative test below. This is sufficient for an isolated demonstration.
2. **Production recommendation.** Add a server-issued mobile session purpose, distinct token audience and a session binding that survives refresh. Reuse the existing identity, password, lockout, expiry and audit logic. Enforce the mobile method-and-route allowlist centrally, including copied tokens reaching regular API hosts. Keep mobile refresh credentials from minting ordinary web tokens. Never trust a user-agent, app header or client-side role.
3. **Alternative if server changes are deferred.** Restrict the pilot to dedicated read-only identities with independently verified effective rights and controlled distribution. Do not sign in with ordinary privileged accounts until the server boundary is proven.
4. **Effective access** is the intersection of tenant membership, current user permissions, resource visibility, app policy, build support and enabled features. Even an owner cannot bypass the mobile write restriction. Evaluate every request on the server. Deny unknown routes and unsupported methods.

## Allowlist and state changes

Approve individual read routes in section 04. Permit login, refresh, current-device logout, reviewed published-report runs and truly required export audit operations only. For a report run, enforce bounded pages and `all_rows=false`. Reject generic create/update/delete, uploads, submissions, approvals, password changes, exports without rights, finding-state writes and AI actions. Review GET handlers for side effects before inclusion. Audit/security bookkeeping may occur on permitted reads. Do not admit every GET or POST under a prefix.

## Android session lifecycle

- On sign-in, use organization, email and password over the approved HTTPS origin. Fetch `/auth/me` for identity, organization, permission keys, owner status and password flags. Route required password changes to the existing trusted web flow, then require fresh sign-in.
- Keep access tokens in memory. Protect the cookie jar with Android Keystore-backed encryption, preserve cookie path and Secure rules, exclude credentials from backups and never log request bodies or cookies.
- Serialize refresh requests. Persist the rotated cookie atomically before releasing waiting reads. Retry an eligible read once. Ambiguous refresh timeout, process interruption or replay requires sign-in. The current server can revoke all sessions on reuse of a rotated cookie.
- On logout or revocation, cancel requests, clear credentials, temporary files, screen history and caches. Recheck rights on resume and on permission errors. An offline logout clears local state immediately and must not claim successful server revocation. Define the server-side revocation target with IT and test it.

# 03 · Navigation and screen specifications

## Navigation model

Use four destinations when authorized: **Home · Wells · Operations · Reports**. Put Downloads inside Reports and account controls in the top bar. Analytics open from the corresponding KPI. A user with only report access lands directly on Reports. An account with no eligible screens receives an access explanation and Sign out.

| Screen | First visible content | Tap destination and limits |
|---|---|---|
| Home | Workspace, date range, currency, draft status, freshness, active wells, effective AFE, actual, balance, time loss and alerts where available | Well count opens matching wells. Cost opens contributing AFEs. Trend point opens that date with scope shown. |
| Wells | Search by code/name, rig and status filters. Each row shows well, rig, scope and permitted metrics | Open the stable well ID. Never identify a well solely by display text. |
| Well detail | Summary, Cost and Operations tabs when authorized. Show AFE list, trend, activity and sections | AFE opens the relevant daily comparison. PH, MH and ST remain identifiable beneath one well. |
| Cost report | Effective budget, recorded actual, reconciled comparison, variance, service and consumable categories | Expand a category to its authorized breakdown. A dated line opens a read-only detail when an entry ID exists. |
| Operations | Rig and well KPIs, time split, daily trend, status, time–depth chart where applicable | Open the well summary, then the contributing day and activity list with appropriate rights. |
| Reports | Well Cost Summary, Well Operations Summary and published My Reports. Show last run and applicable filters. | Open a report, page through results, expand a row or download an eligible file. |
| Downloads | In-progress, failed and completed actions for this session | Cancel a stream, retry after reauthorization, open a validated file or remove the private copy. |

## Mobile design contract

Follow WellSenseIQ’s navy and white visual identity, light/dark schemes and familiar business labels. In portrait, use two KPI columns that collapse to one with large text. Put the selected period, scope and currency above data. A chart must have an accessible list or table with exact numbers. Avoid hover-only interactions and color-only alerts.

Use 48 dp touch targets. Keep the identifier column visible in wide tables. Show a compact set of columns first and expand a row for the rest. Support portrait, landscape, system back, Android font scaling, TalkBack and tablet layouts. Preserve scroll, filters and selected chart point when returning to a parent page.

**Every screen needs** loading, empty, unavailable, forbidden, stale, offline and retry states. A restricted value has no placeholder suggesting zero. A failed child panel must not remove valid panels. Show the source timestamp when provided and a separately labelled fetch time otherwise.

# 04 · API inventory and authorization

All paths below are relative to `/api/v1`. These are existing routes, not a blanket approval for mobile access. Reconfirm the current OpenAPI contracts, service filters, object-level permissions and response sizes at implementation time.

| Existing route | Use and constraints |
|---|---|
| POST `/auth/login`, `/auth/refresh`, `/auth/logout` and GET `/auth/me` | Current session semantics. Introduce a protected mobile issuance path or approved read-only accounts before reuse. |
| GET `/dashboard/business` | Business KPIs, filters, trends, rigs, wells and AFEs. Respect returned capabilities. Plan, budget and actuals reflect rig-well, AFE and daily-cost source rights. |
| GET `/dashboard/business/wells/{well_id}` | One well’s AFEs, trend, activities and sections. Supports dates, currency, draft flag and scope. It does not accept every portfolio filter. |
| GET `/daily-cost/wells/{well_id}/cost-summary` | Well cost report. Requires `daily-cost:read`. Pass dates, scope and explicit draft preference. |
| GET `/daily-cost/entries` and `/daily-cost/entries/{entry_id}` | Daily register and detail with `daily-cost:read`. Verify bounded access. Avoid loading the full register just to locate an ID. |
| GET `/operations/dashboard` | `ops-dashboard:read` or `dashboard:operations`. Preserve the API’s restricted report list. |
| GET `/operations/summary` | `ops-report:read` or `dashboard:operations`. Requires a well. Supports scope, date range, draft flag, path and section occurrence. |
| GET `/operations/analytics/time-depth` | `ops-analytics:read` or `dashboard:operations`. Well and scope only. Do not imply an unsupported date range. |
| GET `/operations/reports/{report_id}` | `ops-report:read` independently required. Do not open report detail with dashboard-only permission. |
| GET `/report-builder/my-reports`, GET `/report-builder/my-reports/{id}`, POST `/report-builder/my-reports/{id}/run` | Published audience and `custom-reports:read`. Revalidate source access. Paged rows, totals, warnings, grouping and matrix metadata. |
| GET `/report-builder/my-reports/{id}/export.csv` | Requires authorized published report, source access and export rights. See the exact filter mapping in section 06. |
| GET `/operations/documents`, GET `/operations/documents/{id}/download` | Library read and separate `ops-doc:download` rights. Server audits file delivery. |
| Later: GET `/cost-intelligence/overview`, `/cost-intelligence/wells/{well_id}`, `/usage-reports/npt-upa` | First two use `cost-intelligence:read`. Usage reports use `daily-cost:read`. Recheck status, scope and payload contract before enabling. |

**Source map:** review `backend/app/api/` modules auth, business_dashboard, daily_cost, operations, report_builder, usage_reports and cost_intelligence, their matching schemas and services, and `api/deps.py`. Compare the web pages BusinessDashboard, OperationsDashboard, DailyCostSheet, CustomReports and CustomReportViewer under `frontend/src/pages/`.

# 05 · Drill-downs and engineering accuracy

## One filter context, explicit mapping per screen

Maintain one immutable context containing the authenticated workspace, reporting period, rig, well, scope, AFE, path, section occurrence, currency, draft preference and source timestamp when available. Never accept an organization ID as authority from navigation or external links. Use stable IDs. Changing a parent clears invalid descendants. Cancel obsolete requests and discard late responses from a different filter or session.

| Source | Contract and behavior |
|---|---|
| Business dashboard | Send `from`, `to`, `rig_id`, `well_id`, `afe_id`, `afe_type`, `well_status`, `currency` and `include_draft` only when applicable. Default drafts explicitly off. Its date window applies to actuals. Plan and AFE figures retain their own basis. |
| Well cost summary | Send the selected well, dates, scope and singular `include_draft`. When arriving from a selected AFE, highlight its returned position. Label the overall number as whole-well if the API cannot return an AFE-specific total. |
| Operations dashboard and summary | Dashboard supports rig, well, scope and dates. Summary uses plural `include_drafts`. Pass `path_id` and `section_instance_id` only where supported. A whole-scope plan must not be presented as the plan for a single path. |
| Published reports | Read filter definitions before navigation. Pass only supported filter IDs and values. Explain unsupported or reset filters above results. Return to the previous state on Back. |

## Business rules to prove against the web

- **Time:** use the existing backend allocation. For 10 planned, 10 UPA and 4 NPT hours the total is one day. For 10, 11 and 4 hours, flag the 25-hour source inconsistency for review. Do not normalize, double count or silently repair it. Keep slow progress classifications separate. Sum unrounded hours before formatting. Preserve elapsed versus recorded day labels and `actual_days_basis`.
- **Well identity:** one PH + MH + two ST paths still counts as one well. Test MH-only and MH added after PH. AFE changes must not duplicate the well. Use stable section occurrences for drilling and the Complete section for Completion. Do not create fictitious bores.
- **Depth:** display canonical metres. Verify 1,000 ft equals 304.8 m. Keep planned and actual meterage distinct. Do not convert already normalized API fields a second time.
- **Cost:** distinguish effective AFE after adjustments, raw actuals, technical mud cost, finalized commercial adjustment and final comparison. A raw 1,000, technical 100 and agreed 80 must yield 80. WBM and Brine retain actual technical cost. Never reprice saved usage from the current catalogue.
- **Precision:** retain server decimal strings and use decimal arithmetic where display aggregation is unavoidable. Use workspace currency, sign, rounding and reporting timezone. Surface excluded AFEs and incompatible currencies. A zero denominator shows unavailable. A missing or unauthorized value is never zero.

**Drill-down contract:** each actionable KPI specifies source measure, destination, exact filter transfer, required rights and expected subtotal. If an authoritative contributor list is unavailable, show the breakdown that exists and disable deeper navigation. Never infer an ID by matching a name.

# 06 · Reports and downloads

## Three report experiences for the initial release

1. **Well Cost Summary.** AFE positions, recorded and reconciled amounts, daily breakdown and permitted factors. Read-only details retain their source labels. This is a mobile viewer. Keep the existing A4 web report and Completion layout unchanged.
2. **Well Operations Summary.** Scope, path, elapsed time, productive and nonproductive activity, section progress and accessible trend data. A dashboard-only user sees the authorized summary without access to the underlying daily report register.
3. **My Reports.** Show only currently published reports visible to the caller. Support date prompts, approved lookup filters, search and paged results. Display server totals, warnings, grouping and matrix metadata. For a report type the phone cannot faithfully represent, display an explicit unsupported state and offer an authorized file only when available.

## First working download

Use the existing server-generated CSV for a published report. Run the report with `date_from`, `date_to`, `filters`, `search`, `page`, `page_size` and `all_rows=false`. Offer pages of 20, 50 or 100. For CSV use the same date fields, search and serialized filter object. The export covers all matching rows. Show that distinction before saving. Never export just the loaded page as the complete report.

The CSV route uses query parameters. Redact queries from access logs and diagnostics. For sensitive filters or oversized requests, use a reviewed server-side export request instead of truncating values. Verify spreadsheet-safe escaping for user-controlled text.

| Artifact | V1 action |
|---|---|
| Authorized published report CSV | Stream the existing CSV response. Verify content, column order, active filters and audit. |
| Existing filed Operations document | Require list and download permissions. The current server returns a generic binary MIME type. Sanitize the filename and validate the actual file type before opening. Start with approved PDFs. |
| New Daily Cost, Operations or dashboard PDF | Separate follow-up. Existing web print components and export-audit endpoints do not by themselves supply a PDF. Reuse a trusted server renderer if available or design a permission-checked rendering service with web parity tests. |
| Custom XLSX and generated PDF packs | Defer until receipt rules, row limits, layout fidelity, authorization and support are verified. Never fabricate a receipt or mark an incomplete export successful. |

## File-handling policy

Default to temporary app-private storage. Use bounded streaming, an agreed byte limit, available-space checks, cancellation and atomic completion. Reject unexpected HTML login responses, malformed files, redirects to unapproved hosts and incomplete transfers. Delete partial files. Recheck rights before retry or reopening protected content.

Where IT permits permanent export, use Android’s system file picker and a user-selected destination. No broad storage permission, automatic cloud backup or unrestricted sharing. A user-saved external copy cannot reliably be revoked on logout. Explain this before export. Keep private files out of backups, purge them on logout and expiry, and distinguish server download audit from confirmed device save.

# 07 · Delivery sequence and work estimates

**Planning range:** 7–11 engineering weeks for a focused internal release with one experienced mobile engineer, part-time backend/security support and available QA devices. This is a planning estimate. Re-estimate after the first technical proof. It excludes new PDF rendering, enterprise provisioning delays and public store review.

| Stage | Effort | Work and exit condition |
|---|---|---|
| A · Assess | 2–4 days | Review current main, API, mobile policy, existing app conventions, devices and signing ownership. Capture sanitized web reference cases. Produce an endpoint/permission matrix and gap list. |
| B · Foundation | 5–8 days | Create the root-level `mobile/` project per section 01, build flavors, session state, approved host policy, secure cookie handling, permissions, shell and error states. Demonstrate a safe staging login, refresh and logout. |
| C · First useful pilot | 5–8 days | Business dashboard, selectors, two charts, matching well list and well detail. Verify restricted and finance users. Deliver a test APK and walkthrough. Hold a management review here. |
| D · Cost journey | 4–7 days | Well summary, AFE positions, raw/reconciled labels, date drill-down, currency exceptions and source links. Reconcile each fixture with web and API. |
| E · Operations journey | 5–8 days | Dashboard, summary, time–depth and authorized daily details. Verify Completion, drilling and multiple paths. Test a dashboard-only account. |
| F · Reports and files | 6–9 days | Published catalog, report prompts, interactive results, CSV, approved PDF originals, download cancellation, permissions and audit. Test revoked grants mid-session. |
| G · Release readiness | 6–10 days | Verify the read-only server boundary, run device and network tests, finish support material, sign the internal build, stage rollout and rehearse rollback. |

## First ten working days

- **Days 1–2:** record source commit and environment assumptions. Select one finance manager, one rig-only reader and a second test tenant. Capture one dashboard query, matching detailed web views and redacted API results.
- **Days 3–4:** complete the session and permission proof. Test secure cookie rotation after app restart. Document the read-only enforcement decision. If server work is pending, continue with sanitized fixtures and isolated read-only users only.
- **Days 5–7:** implement the shell, workspace label, dashboard KPI row, period selector and loading, error and restricted states. Wire the existing business API.
- **Days 8–10:** demonstrate one rig-to-well drill-down with retained dates and currency. Compare raw values, unit formatting and navigation on a physical phone. Record issues and revise the estimate before starting more screens.

## Dependencies and change control

Product selects representative reports and agrees draft defaults. IT supplies the approved staging URL, device policy, signing and distribution owner. Backend engineering owns session restrictions and response gaps. Operations and finance owners sign off on their own numbers. Each stage gets its own reviewable branch or commit with tests. Do not deploy or merge automatically after a demonstration.

# 08 · Verification and rollout

## Mandatory acceptance tests

| ID | Scenario | Expected evidence |
|---|---|---|
| SEC-01 | Regular editor and owner use mobile credentials | Server rejects business changes and ordinary web-token exchange, including after refresh. No business rows change. |
| SEC-02 | Two organizations, revoked grant and changed role | No cross-tenant detail, cached data or downloads. Stale links fail closed. Session cleanup succeeds. |
| SEC-03 | Expired password, parallel 401s, refresh timeout, app termination | One refresh in flight, no replay loop, correct sign-in recovery and password guidance. |
| ACL-01 | Rig-only, AFE-only, cost-only and dashboard-only access | Only permitted KPIs, drill targets and source rows visible. Test direct requests independently of the UI. |
| FIN-01 | Multiple AFEs, revised chemical rate, settlement, unplanned costs and currencies | Saved lines keep their rates. Raw and comparison values match web before and after settlement. |
| OPS-01 | Mixed day, MH-only, PH/MH/ST, repeated section names and Completion | Hours, depths, counts, path totals and date cutoffs match the source. |
| NAV-01 | Switch filters rapidly, rotate device, Back, resume and switch accounts | No stale filter response wins. Correct selection and scroll restored only for the same session. |
| REP-01 | Published report with 101 rows, grouped and matrix variants, access withdrawn | All pages and server totals agree. No hidden source fields. Revoked runs and exports denied. |
| FILE-01 | Allowed, denied, interrupted, low-storage, wrong file type and repeated CSV export | Exact matching row set, no partial files, no token leakage, traceable server audit. |
| DEV-01 | Small phone, tablet, large text, dark mode, weak connection and offline launch | Readable charts and tables, no overflow, sensible retries and protected background screen. |

## Release gates

- Test Android minimum supported version, current managed fleet version and current supported target version. Include at least one physical mid-range phone. Confirm app signing and install/update behavior on the chosen distribution channel.
- Proposed staging targets on a representative agreed network: usable dashboard within 4 seconds at p95 after authentication, cached navigation within 1 second and uncached well detail within 3 seconds. Measure at least 30 representative runs. Record response size and server time separately. Investigate unbounded lists before release.
- Require zero unexplained numeric discrepancies, unauthorized fields or actions, cross-workspace leakage, unresolved critical/high findings, and silent truncation. Retain a signed evidence sheet with build, commit, role, sanitized fixture ID, filters, web value, API value, app value and outcome.
- Run static analysis, package and license checks, Flutter unit/widget/integration tests and regression tests for any touched backend. Verify existing web login, reporting and exports. Keep screenshots, logs and test artifacts free of credentials and real confidential data.

**Rollout:** internal QA → 5–10 nominated management users → managed company distribution after approval. Record app and supported API versions. Disable a faulty feature server-side, reject unsupported builds and suspend mobile access without disabling the web service. Retain the previous signed build and test the recovery path. No automatic public publication.

# 09 · Agent handoff

## Arena.ai workflow

Use [ARENA-PILOT-PROMPT.md](ARENA-PILOT-PROMPT.md) for the first assignment. Arena reads this repository directly. Start from the latest main and keep all pilot work on the branch Arena creates. The pilot is stages A–C. The later stages describe the roadmap and require separate assignments.

| Handoff | Evidence required |
|---|---|
| Stage A | Base SHA and branch name, source review, API matrix, redacted fixtures and toolchain availability |
| Stage B | Standalone mobile project, session design, explicit isolation checks and build status |
| Stage C | Functional dashboard drill-down, test results, parity ledger, screenshots when available and a reviewable pull request or branch link |

Use one Arena branch for this assignment with separate logical commits where supported. After review and merge, start the next assignment from updated main on a new Arena branch. If review findings require changes, update the existing pilot branch. Never deploy or merge automatically.

## Management review checklist

1. Can an authorized user explain a variance from the phone and return to the original dashboard without reapplying filters?
2. Do the same user and reporting cutoff produce matching figures and permissions on web and Android?
3. Has IT approved mobile session enforcement, device retention, distribution and the list of downloadable formats?
4. Should the next stage prioritize Well Cost Summary or Operations Summary? Cost is the proposed default.
