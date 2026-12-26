# Arena.ai assignment · WellSenseIQ Android pilot

You are working in Arena.ai with direct GitHub access to **praveen-christuraj/WellSenseIQ**. Build the first read-only Android pilot. The deliverable is working code on your Arena feature branch, tests and a review package.

## 1. Establish the branch and read the plan

- Start from the latest GitHub `main`. Use the feature branch Arena automatically creates. Keep its assigned name. If Arena has not created a branch, create a fresh feature branch from main before editing. Record the branch and base SHA. Verify the plan commit is present. Preserve existing work and never force-push, merge or commit to main.
- Read `AGENTS.md`, its referenced guidance and [the full Android plan](README.md) in `docs/mobile/README.md`. Check the source against the plan. The historical review SHA is a reference, not a checkout target. Summarize the intended changes and then implement **stages A–C only** in this run.
- Use the connected cloud workspace. Do not require a local clone, local model, workstation setup or user-supplied credentials in chat.

## 2. Assess and create the project

- Inspect the web BusinessDashboard and API client, the FastAPI auth and business dashboard routes, permission dependencies, services and schemas. Record the pilot methods, paths, query names, defaults, response fields, permission boundaries and errors in `docs/mobile/pilot-api.md`. Record contract discrepancies.
- Create the standalone Flutter project at the repository root in `mobile/`, alongside `frontend/` and `backend/`. Follow section 01 of the plan. Check for existing work first. Never initialize Flutter in the repository root, add a nested Git repository or overwrite an existing app.
- Keep implementation changes inside `mobile/` and pilot evidence inside `docs/mobile/`. Preserve the plan and this assignment. Do not change the web app, API, database, PostgreSQL 18, Docker Compose, ports, deployment files, root dependencies or existing CI. Report required server or deployment changes separately.

## 3. Implement the vertical slice

- Deliver sign-in, session expiry, logout, role-aware Home, Business dashboard, rig-filtered well list and one well detail view with AFE positions and daily trend. Implement date, currency and authorized draft filters, cost trend and classification charts with accessible data tables. Preserve filter and scroll state on Back. Show loading, empty, restricted, error, retry and offline states.
- Use typed models, a shared filter context and a single secure session manager. Honor returned capabilities. Preserve precision, reporting dates and units. Never calculate replacement business totals or show unavailable values as zero.
- Permit only the pilot session operations and reviewed dashboard reads in section 04. No transactions, configuration edits, report authoring, AI actions, downloads, offline sync or later-stage modules. Use synthetic fixtures by default. Keep fixture data visibly identified and separate from staging. Never fall back to fixtures on a real API failure.
- Implement the staging adapter with approved HTTPS origins, secure refresh-cookie handling and serialized refresh. No production connections. Use isolated read-only staging identities only if securely provisioned. If staging or server-side enforcement is unavailable, continue with fixtures, document the gap and leave live privileged access disabled. Never claim the client alone enforces read-only access.

## 4. Verify and deliver through Arena

- Check Flutter, Dart, Android SDK and JDK availability in the cloud environment. Use approved tooling if available. Run the commands in section 01, exercise the pilot on available devices and compare matching web/API/mobile values. Test two organizations, restricted roles, session expiry, concurrent refresh, loss of connectivity, filter changes, zero versus missing values and Back navigation.
- When a tool or device is unavailable, complete all independent implementation and tests. Report the exact unverified steps, commands and limitations. Do not invent a passing build or signed APK.
- Review the final diff against main. Exclude credentials, generated builds, signing material and confidential data. Commit and push only to the Arena feature branch. Open a pull request targeting main if supported, otherwise provide the branch link and proposed PR description. Do not merge, deploy or publish.
- Return the branch, base and head SHAs, PR link if available, changed files, test outcomes, synthetic screenshots, parity evidence, secure artifact link if produced, blockers and next-stage recommendation. Stop for my review after stage C.
