# Fresh backend regression results · c55be980

**Run date:** 2026-12-21 (UTC). **Checkout:** `c55be980e9808d4d1bd1f6c530ad0358e01ee0fe`. **Environment:** Python 3.11.2, isolated local `.venv`, dependencies installed from the repository's hash-pinned `backend/requirements-dev.txt`; all tests used disposable SQLite fixtures (`TEST_DATABASE_URL` and `DATABASE_URL` unset). No app source/tests changed. Command: `python -m pytest -q --tb=short --junitxml=/tmp/wsiq-c55be980-backend.xml` from `backend/`; finished in 27m38s.

## Result

| Result | Count |
|---|---:|
| PASS | 485 |
| FAILED | 130 |
| NOT RUN / skipped | 0 |
| Total collected | 615 |

**Suite verdict: FAILED.** This is a fresh failing run and is not a release pass. Exact test-node dispositions and shortened failure messages are in `backend-tests.csv`. JUnit XML SHA-256: `31ff97c7664f6f1931bb5f223c75e75d59135d28239dc145b4187751fa04ac51`. The XML is an ephemeral `/tmp` artifact; the CSV register preserves the per-node extracted results.

Failure-text groupings (mutually exclusive by first matching classification; not root-cause conclusions):

- 75: casing-policy/lifecycle prerequisite response.
- 5: enhanced-writes-disabled prerequisite response.
- 8: migration test failures (failure messages/commands indicate migration path; individual triage still required).
- 1: service count assertion (`14` observed versus `13` expected).
- 1: test helper invocation mismatch.
- 40: other assertion/failure requiring individual triage.

The repeated prerequisite responses indicate widespread fixture/precondition incompatibility with current lifecycle/settings gates. They do **not** establish the downstream behavior asserted by those tests, and are not silently reclassified PASS. Conversely, setup drift does not erase the observed failed test nodes. The migration and non-prerequisite failures require individual triage. The historical 485/130 result is preserved in the prior audit and not used as a fresh baseline.

## Environment / limits

The pinned project runtime is Python 3.12.16; this sandbox only had Python 3.11.2. Requirements resolved and installed from the committed hashes, and the suite executed, but the runtime-pin mismatch limits environment equivalence. PostgreSQL 18.6 was not available; no PostgreSQL suite was run. No browser, frontend build, Keploy capture/replay or authenticated full API coverage was executed. The full backend suite used the test suite's SQLite mode, not PostgreSQL.
