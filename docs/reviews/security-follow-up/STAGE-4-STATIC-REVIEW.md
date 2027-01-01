# Stage 4 static analysis and secret review

Baseline commit `aead306`. Scope covers the backend and non-mobile application history on main. No database migration, role grant, Docker, port or CI threshold changes.

## Bandit 1.9.4

The original 31 active findings and 19 previously suppressed findings were reviewed together. The seven medium B608 matches were validation messages with no SQL execution. Clearer prompts remove the ambiguity. Public authentication labels remain unchanged on the wire.

- Replaced optimization-sensitive assertions with validation, typed tool dispatch and explicit handling for missing or ambiguous wells. AFE schema mismatches now fail at import even with Python optimization.
- Read the pending drilling interval and the predecessor under scoped row locks. Refresh cached state before checking eligibility. A missing predecessor blocks approval, and lock errors abort the decision. SQLite does not provide PostgreSQL row locking.
- Removed the silent amendment-policy fallback. A failed foreign-key lookup no longer permits an incomplete permanent deletion check. Study PDF worker diagnostics omit document content.
- Local development and test SQLite settings without a configured key use a random signing key. Restarting the process invalidates access tokens issued with that temporary key. For stable or multi-worker sessions, provide a shared secret through deployment configuration. Staging, production and PostgreSQL require a configured, non-placeholder key of at least 32 characters. No existing deployment key was rotated.

## Gitleaks 8.28.0

The eight reviewed historical findings consist of four former user CSV sample entries, two fixed passwords for test accounts in disposable workspaces, one test helper parameter and one source citation comment. New fixture accounts use generated values. The test helper now names the workspace explicitly.

The root `.gitleaksignore` records only the eight historical commit, path, rule and line fingerprints. Files, directories and rules remain in scope for future changes. No history was rewritten. Review does not establish whether someone ever reused a CSV sample value outside the repository.

## Revalidation

Run the following from the repository root in a clean checkout with the security tools installed. Confirm zero scan errors in addition to the finding counts.

```sh
bandit -r backend/app -l
bandit -r backend/app --ignore-nosec
gitleaks git --redact=100 --log-opts='HEAD -- . :(exclude)mobile'
```

For a snapshot independent of history exclusions, scan a fresh archive of the same non-mobile paths with Gitleaks in directory mode. Keep raw scanner output private. The final Stage 3 web image scan and the remaining wider regression work are separate release requirements.

## Local results

Both Bandit scans returned zero findings, errors and skipped tests. All 94 targeted backend cases passed across four groups (59 authentication and authorization, 22 drilling and business workflows, four export checks and nine runtime and configuration checks). Seven guard cases passed again under optimized Python. One drilling correction case passed again on disposable PostgreSQL 18.6. The frontend security script and production build passed with existing build warnings. These targeted results do not cover the complete regression suite.
