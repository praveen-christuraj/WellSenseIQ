# Durable advice and page guidance

The guide answers questions from curated memory. This layer adds the other
direction: it notices something worth saying, records what it said and why, and
lets the reader dismiss it. It also supplies orientation on the page the reader
is already on.

The governing rule is the same as everywhere else in the application:

> **The model proposes; deterministic code disposes.**

A finding is produced by a rule that already exists. The local model may
rephrase that finding in plain language. It may never invent a finding, add a
figure, or change a value. Every number in a paraphrase is checked against the
numbers in the verified wording and the evidence behind it; a paraphrase that
introduces a new one is discarded.

## Where advice comes from

Phase 1 draws on entry checks. A saved daily sheet's open findings are read
through `entry_checks.checks_for_entry`, which is the same call the sheet itself
uses — so the guide and the page cannot disagree about what was found.

* A **warning** becomes a `caution`.
* A **notice** becomes a `suggestion`.
* Findings the user has already reviewed ("keep as entered") are skipped: a
  reviewed value is a decision, not an outstanding caution.
* Each candidate carries the finding's `fingerprint`, so a changed value
  produces a different identity. Dismissing advice therefore never hides a
  fresh finding about a different number.

The refresh endpoint samples the most recently used sheets when no ids are
given. The pass is bounded (`ADVISORY_MAX_PER_RUN`) because a full workspace
scan would turn a background action into an unbounded read of the cost ledger.

## Records

Three tables back the feature (`backend/app/models/advice.py`):

| Table | Purpose |
| --- | --- |
| `advice_records` | The advice: subject, rule, fingerprint, verified summary/detail, optional model paraphrase, dismissal state. |
| `advice_evidence` | Typed references behind a record (an entry-check finding, a computed fact, a knowledge passage). This is the safety boundary for paraphrasing. |
| `advice_dismissals` | Per-reader suppression. A dismissal hides the advice for that reader without hiding it from everyone else and without erasing the record. |

`UserNotification` remains the delivery channel. It is not replaced: an advice
record is the durable statement of what was said, a notification is the
transient arrival notice. `advice_records.dismissed_at` records the first
dismissal, which suppresses regeneration; `advice_dismissals` records each
reader's own dismissal.

All columns are typed. There are no JSON blobs, matching the platform's
column-wise convention.

## Grounding check

`services/advisory/evidence.py` extracts every numeric literal from the
verified summary, the detail, and the evidence labels. A model answer is
accepted only when its numerals are a subset of that set. The comparison is on
decimal value, so `1,240` and `1240` are the same figure and `13.417` is not
confused with `13.4`.

Two further rules guard the cases a digit check alone misses. First, the
prompt asks for a figure to be written as a digit exactly as supplied, so a
model that turns `3` into "three" is corrected rather than silently accepted.
Second, comparison multipliers are checked as values: "four times the usual"
when the evidence says three is rejected, because that is precisely the drift a
reader would act on. Ordinary uses of "one" or "the" are not treated as claims,
which is why the comparison form (`<word> times`) is the only spelled-out
construction inspected.

The check is deliberately conservative in one direction: a false rejection
costs a plainer explanation, while a false acceptance puts an unverified number
in front of a user. Where the model's wording is rejected, the deterministic
detail is shown and the response carries a note saying so.

## Endpoints

All routes are mounted under `/api/v1/assistant` and require `assistant:read`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/assistant/advice` | Paginated advice (default 20, 1–100 per page), newest first; `include_dismissed` for review. |
| POST | `/assistant/advice/refresh` | Recompute advice from entry checks; optionally target `entry_ids`. |
| GET | `/assistant/advice/{id}` | One record with its full evidence trail. |
| POST | `/assistant/advice/{id}/dismiss` | Record a dismissal and suppress regeneration. |
| POST | `/assistant/advice/{id}/explain` | Return deterministic or model-rendered wording. |
| GET | `/assistant/page-guidance` | Orientation for a route, filtered by the caller's capabilities. |

`/advice/refresh` is the only write path. It reads findings and writes advice
rows; it never edits a daily sheet, an AFE, a rate or a plan. When
`notify=true` (the default), newly recorded warnings produce a notification for
the people holding the relevant capability — not for everyone who can read the
guide — at most `ADVISORY_NOTIFY_MAX_PER_RUN` per pass, and only once per
advice record.

## Dismissal

Dismissal is per reader and persists across devices. It sets
`dismissed_at` (suppressing regeneration of the same fingerprint for
`ADVISORY_DISMISS_SUPPRESS_HOURS`, default 7 days) and adds an
`advice_dismissals` row for this user. The record itself survives, so the audit
trail and other readers' views are unaffected. A changed value yields a new
fingerprint and therefore a new record, so the advice returns without a
"restore" step.

## Notifications

`notification_type` is the existing free string `advice`, alongside
`system`, `task` and `announcement`. The notification centre's empty-state copy
has been widened accordingly. Severity uses the existing
`info | success | warning | error` vocabulary.

## Page guidance

`services/advisory/page_guidance.py` is a curated registry keyed by route.
`GET /assistant/page-guidance?page=/daily-cost` returns a title, one
orientation paragraph, the capabilities the page uses, and the actions the
caller may take.

Three properties matter:

1. **Actions are permission-filtered.** Each action carries the capability it
   needs; actions the caller does not hold are omitted rather than rendered and
   allowed to fail with a 403.
2. **Unknown pages degrade gracefully.** An unregistered route returns generic
   orientation with `known=false`, which the UI treats as "show nothing" rather
   than showing a wrong explanation.
3. **The registry is data, not model prose.** A model may later rephrase the
   summary; the facts (what the page does, which actions exist) stay curated.
4. **The surface degrades silently.** `PageGuidanceBanner` renders nothing when
   a route is unregistered or the request fails; a missing orientation strip is
   never presented as an error, and no page is blocked on it.

## Refusing unrelated questions

`assistant` previously had no dedicated refusal for off-domain questions: an
unmatched question fell through to a low-confidence `knowledge` answer. A
narrow marker list now resolves clearly external topics (weather, markets,
recipes, sport, general geography, code generation and similar) to a new
`intent: "unrelated"`. The list excludes domain words such as `price`, `cost`
and `forecast`, which collide with real questions.

This refusal is distinct from two existing outcomes and must not merge with
either:

* `permission` — the question is legitimate; the caller lacks the capability.
* `out_of_scope` — a cost-domain concept meaning unbudgeted or other-expense
  cost. It is not a topical refusal and keeps its existing meaning.

The refusal is deterministic and costs no inference. The model-enrichment path
explicitly skips both `permission` and `unrelated` answers, so a refusal is never
rewritten into something that looks like advice.

## Retention and configuration

`ADVISORY_RETENTION_DAYS` (default 180) is the intended retention window for
advice history; pruning is scheduled separately. The other knobs are
`ADVISORY_MAX_PER_RUN`, `ADVISORY_NOTIFY_MAX_PER_RUN` and
`ADVISORY_DISMISS_SUPPRESS_HOURS`.

## Security notes

* Every read and write re-filters on `organization_id`; the route dependency
  proves capability, not tenant scope.
* `advice_evidence` stores identifiers, not row contents, so a paraphrase
  cannot smuggle another tenant's data into a prompt.
* Prompt material is delimited into labelled blocks (`RECORDED`,
  `SUGGESTED`, `COMPARED WITH`) so suggested values are not mistaken for
  recorded ones.
* Dismissal is an audited action (`ai-advice-dismissed`) and is idempotent.

## Verification

No pytest suite was added for this layer. Manual checks:

- `python -m app.core.route_inventory` — every new route must show
  `authenticated_dependency: true`; the command exits non-zero otherwise.
- Import the app and confirm `/api/v1/assistant/advice` appears in the OpenAPI
  schema.
- `GET /assistant/page-guidance?page=/daily-cost` returns `known: true` and
  only actions the caller's capabilities allow; an unknown path returns
  `known: false`.
- On a workspace with a known entry-check finding, `POST /advice/refresh` returns
  `recorded ≥ 1`; a second call returns `recorded = 0`.
- `POST /advice/{id}/dismiss` twice is safe; the advice disappears from the
  default list and remains retrievable with `include_dismissed=true`.
- With `OLLAMA_ENABLED=false`, `POST /advice/{id}/explain` returns
  `source: "deterministic"`.
