# Tool Change Manifest

## Scope and rollback
All new repository files live under docs/audits/well-operations/1e88706. No tracked file edits, changes to dependencies, production configuration, agent memory, application tests, database migrations or Git hooks. No commit, push or deployment. [Artifact hashes](manifest.csv) list each deliverable except the manifest itself.

|Location|Purpose and effect|Rollback|
|---|---|---|
|tools/prepare.sh and graphify.lock|Reproduce isolated Graphify and Keploy on Linux x86_64. Package pins are version locks, Keploy uses upstream SHA-256.|Discard the dedicated tool directory when no longer needed.|
|tools/map.sh|Build a new source-only graph from HEAD. No pre-commit hooks.|Discard its printed snapshot folder.|
|tools/replay.sh and health.yaml|Migrate a fresh disposable SQLite database and replay one public response locally, stop server.|Discard printed replay directory.|
|tools/check_math.py, scale.py and probe.py|Synthetic local checks separate from existing tests. Only run with the disposable environment described in 07, 10 and 12.|No persistent business data needed.|
|00–17, DIAGRAMS, PROGRESS, review.xlsx and evidence|Reports, manual agent guidance in 02/03, machine-readable indexes and synthetic screenshots.|Archive or remove only this audit subdirectory after review.|
|/workspace/ws-audit|Tool binaries, verification copy, code snapshots, graph outputs, disposable fixture, temporary test reports and official release metadata. Outside Git.|Keep local only. Dispose of this audit-specific scratch area after review.|
|/tmp|Local command logs and temporary review harnesses. No raw logs included in deliverables.|Allow ephemeral environment disposal.|
|Existing local onboarding state|.venv, frontend/node_modules, dist, backend/wellcosting.db and /workspace/wsnode and wspython were development prerequisites. Cloud install_script and start_skill saved separately before audit.|Do not remove these as part of audit rollback.|

No global command, IDE integration or automatic agent instructions installed. The comparison of 75 cases and identical graph counts supports reproducibility within scope, not universal absence of side effects.
