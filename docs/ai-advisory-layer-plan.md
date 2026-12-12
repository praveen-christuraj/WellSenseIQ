# WellSenseIQ — AI Advisory Layer: Implementation Plan

**Status:** Plan only. No code has been written; nothing in this document is committed to the working tree.
**Branch:** `arena/51fb5a85-wellsenseiq` (base `a213efcec666725250723c9d029c989b557d1d4d`)
**Prepared for:** A local, CPU-only deployment of WellSenseIQ (`qwen3:0.6b` + `qwen3:1.7b` on a separate static-IP PC)

---

## 1. Executive summary

WellSenseIQ already has every hard primitive this feature set needs. It does **not** have a single "advisory" subsystem, and that subsystem — not another model — is the actual gap.

| Capability requested | What already exists | What is genuinely missing |
|---|---|---|
| AI notifications | `UserNotification` model, `/notifications` API, `workflow.notify()`, `NotificationBell` polling | An AI-side producer that decides *what* to notify and dedupes it |
| Cautions | `Caution` React component + client-side dismissal, `entry_checks` advisory findings | A server-persisted, audited caution record; today's `Caution` dismissal is browser-local |
| Suggestions | `entry_checks` (deterministic, advice-only), `ops_ai` review findings | A suggestion pipeline that never mutates figures and always carries a source |
| Faster data entry / auto-fill | `ops_ai` JSON-mode prefill, review-before-write | A write path with the same review + stale-value guard; today's prefill is review-only |
| Page-level guidance | `operations/guide.py` curated topics; `route` hint in `/assistant/ask` | A page-context resolver that answers "what can I do here" |
| Rule-bounded Q&A | `assistant.ask()`, `ai_context` dossier, `ai_knowledge` retrieval | An explicit unrelated-topic refusal; today unknown questions fall through to low-confidence `knowledge` |

The recommended shape is **not** a new framework. It is a new, thin, deterministic "advisory kernel" inside the existing FastAPI service layer that:

1. computes a **candidate set** from deterministic triggers (cheap, testable, always available);
2. optionally asks Ollama to **rank and phrase** that candidate set — never to invent facts;
3. persists results through the existing `UserNotification` / `WorkflowTask` / `AssistantConversation` primitives;
4. exposes one authenticated, capability-gated endpoint family for review, dismissal, and audit.

LangGraph, MCP and Dify are evaluated in §4 and deliberately **not** adopted for this phase.

---

## 2. Goals, non-goals, and acceptance criteria

### 2.1 Goals (in priority order)

- **G1 — Advisory quality without fabrication.** Every AI-authored statement is traceable to a deterministic fact, a stored record, or a cited knowledge passage. Model output is never presented as a calculated number.
- **G2 — Never blocks or corrupts work.** Advice is advisory-only. It cannot block a save, cannot change a figure, and cannot silently write to a ledger. This mirrors `entry_checks` and `ops_ai` exactly.
- **G3 — Tenant isolation and RBAC preserved.** Every new read and write is scoped by `organization_id` and gated by a tenant capability. No new route bypasses `Current` + `require`/`require_any`.
- **G4 — CPU-only feasibility.** The 0.6b model is the default generator; the 1.7b model is reserved for interactive Q&A and escalation. All prompts fit the existing 14,500-character dossier ceiling and the configured context window.
- **G5 — Measurable latency.** Each advisory path has a budgeted p50/p95 target and a fallback that returns deterministic content when the model does not answer in time.
- **G6 — Plan-first.** This document is the deliverable of phase 0. Implementation begins only after review.

### 2.2 Non-goals for Phase 1

- Replacing `entry_checks` rules with model reasoning. Deterministic checks stay deterministic; the model only explains and prioritises them.
- Autonomous write-back. Auto-fill proposes; a human commits (see §6.4).
- Multi-agent orchestration, tool-calling loops, or persistent agent memory beyond the existing `AssistantMemory`.
- Cloud inference. The local Ollama endpoint remains the only model backend.
- Changing the cost-domain meaning of `out_of_scope` (§7.3).

### 2.3 Acceptance criteria

| ID | Criterion | How it is verified |
|---|---|---|
| AC-1 | No AI-produced number appears without a deterministic source | Unit tests assert every numeric field in a suggestion traces to a `facts` entry; golden-file tests on fixture payloads |
| AC-2 | AI failure never breaks the screen | Fault-injection tests for each `OllamaCommunicationError` code; UI shows `AiStatusAlert`, page still renders |
| AC-3 | Tenant isolation | Test matrix: user in workspace A cannot read/act on workspace B's notifications, cautions, or auto-fill proposals |
| AC-4 | RBAC | Each new endpoint has a negative test for a user lacking the capability (403), plus a cross-tenant 404 test |
| AC-5 | Latency | p50 ≤ 1.2 s and p95 ≤ 3.0 s for notification generation on 0.6b; measured by integration test timings on a documented fixture |
| AC-6 | Deterministic fallback | With `OLLAMA_ENABLED=false`, all advisory surfaces still render deterministic content and the UI states "AI interpretation unavailable" |
| AC-7 | No new mandatory dependency | `pip install -r` delta is empty or limited to an optional client; no new runtime service |
| AC-8 | Auditability | Every AI advice record links to the triggering user action, the model, the prompt version, and the dismissal decision |

---

## 3. Current-state map (what we are extending, not rebuilding)

### 3.1 The AI stack today

```
request
  └─ backend/app/api/assistant.py  (POST /assistant/ask)
       └─ services/assistant.py
            ├─ deterministic intent routing  (INTENT_RULES)
            ├─ permission gating             (capability check → refusal)
            ├─ SYSTEM_MEMORY + workspace memory lookup
            ├─ workspace services (data health, cost position, …)
            └─ _enrich_with_ollama()         ← single optional model call
                 └─ services/ollama.py       (stdlib http.client, non-streaming)
```

Key properties that constrain any extension:

- `services/ollama.py` is **stdlib-only** (`http.client`, `ssl`), **non-streaming**, and exposes `json_mode=True` plus `extract_json_object()`. There is no token-by-token UX; introducing one would require a new dependency or a hand-rolled SSE endpoint (see §5.6).
- `OLLAMA_NUM_CTX` (1024–65536), `OLLAMA_MAX_TOKENS` (128–8192), `OLLAMA_TIMEOUT_SECONDS` (5–300) and `OLLAMA_CONNECT_TIMEOUT_SECONDS` (1–60, ≤ request timeout) are validated ranges. Any latency plan must fit inside them.
- The dossier ceiling is `MAX_DOSSIER_CHARS = 14_500` in `services/ai_context.py`; `cost_intelligence_ai.py` uses the same ceiling. Prompts that concatenate context must budget against it, not "just add more".
- `json_mode=True` exists, but on 0.6b/1.7b models strict multi-field JSON is unreliable. Structured output must be **constrained and server-side validated**, with a deterministic fallback.

### 3.2 The notification and task layer today

`backend/app/models/security.py` already provides:

- `UserNotification` — free-string `notification_type` (existing values `system`, `task`, `announcement`), `severity` ∈ `info|success|warning|error`, title ≤160, message ≤1000, `action_path` ≤300, `related_entity_type` ≤50, `related_entity_id` ≤36, read/dismiss timestamps, `announcement_id`.
- `WorkflowTask` — arbitrary `task_type` ≤50, status `open|in_progress|completed|cancelled`, priority `low|normal|high|critical`, `required_permission`, assignee, due date, related entity, action path.
- `WorkflowTaskEvent` — an append-only event trail.

`backend/app/services/workflow.py` supplies the shared verbs:

- `notify()` — creates one `UserNotification` per recipient. **No cross-call dedupe.**
- `create_task()` — dedupes open tasks by `(organization_id, task_type, related_entity_type, related_entity_id)`.
- `permission_holders()` — resolves recipients by capability.
- `complete_related_tasks()` — closes related work.
- `task_visibility()` — limits ordinary users to own / assigned / permission-gated work.

`backend/app/api/security.py` exposes `/notifications` (filters, announcements, read/unread/dismiss) and `/tasks` (assignment, events, status transitions), each behind capability checks.

**Consequence:** the persistence and delivery plumbing is done. What does not exist is a producer that decides *which* notifications an AI event should create, and an idempotency layer around it.

### 3.3 The deterministic entry-check engine — the precedent to copy

`backend/app/services/entry_checks.py` + `backend/app/domain/entry_rules.py`:

- Pure functions over an unsaved payload; **advice-only**, never blocking save, never mutating a figure.
- `checks_for_preview()` swallows internal failures and returns `[]`.
- Reviews are tied to a **value fingerprint**, so editing a value reopens the finding rather than leaving a stale warning.
- `MAX_FINDINGS = 60`, `MAX_LISTED_NAMES = 6`, `USUAL_LINE_SHEETS = 5`, `MIN_FX_HISTORY = 3`, `MAX_HISTORY_SHEETS = 120`.
- Gated by `ENTRY_CHECKS_ENABLED` (default `true`).

This is the strongest available pattern for AI suggestions: deterministic rules produce findings; the model, if enabled, re-ranks and explains them. **Phase 1 should wrap this engine, not duplicate it.**

### 3.4 The operations AI prefill path — the precedent for auto-fill

`backend/app/services/operations/ops_ai.py`:

- JSON-mode prompt → structured proposal → `_grounded_in_source()` check (tolerance 0.5) → `_safe_decimal()` rejecting values ≥ 10^9 → review-before-write.
- `study_ai.with_ai` uses `max_tokens=220`, `temperature=0.0`, `think=False`, and **strips digits from narrative text** rather than trusting the model to preserve figures.
- `cost_intelligence_ai.py` returns structured findings with a deterministic `risk_posture` and `MAX_AI_FINDINGS=12`.

The shared principle across all three: **the model proposes; deterministic code disposes.** That principle is what makes an auto-fill feature safe enough to ship.

### 3.5 The assistant guide — the precedent for Q&A and refusal

`backend/app/services/assistant.py`:

- `ask()` builds a verified answer from memory and workspace services; `use_ai` is opt-in and default `false`.
- On AI failure it returns the verified answer plus `ai_error` / `ai_error_code`; `permission` answers never make a model call.
- `_enrich_with_ollama()` returns the base answer unchanged for permission refusals and catches `OllamaCommunicationError`.
- `SYSTEM_MEMORY` is seeded idempotently per workspace; shipped entries are immutable through the API (409 on PATCH/DELETE); workspace entries are tenant-scoped by unique `(organization_id, memory_key)`; matching scores keywords/title rather than body prose.

`backend/app/services/ai_context.py` supplies the tenant-scoped, capability-gated dossier (`MAX_DOSSIER_CHARS = 14_500`) plus `WORKFLOW_MAP` and `ASSISTANT_SYSTEM_PROMPT`. `backend/app/services/ai_knowledge.py` supplies lexical (IDF) PDF retrieval — at most two passages, with file/page citations, `MAX_PASSAGE_CHARS = 850`. **RAG already exists in the product**; this plan extends that lineage rather than introducing a second retrieval system.

### 3.6 Frontend surfaces

- `frontend/src/pages/Assistant.tsx` — guide UI with ask and memory tabs; auto-enables AI when `/assistant/ai-status` reports `ai.enabled`, then probes with `probe=true`; user can opt out.
- `frontend/src/components/assistant/AnswerCard.tsx` — renders `facts` with their guarding permission, `tables`, numbered `steps`, page `sources`, follow-up chips, and a distinct "AI interpretation · verify against sources" label when `ai_used` is true. Permission refusals are styled as refusals, not figures.
- `frontend/src/components/assistant/AiStatusAlert.tsx` — renders the transport-error taxonomy.
- `frontend/src/lib/ai.ts` — `AiErrorCode` union: `disabled, misconfigured, dns_error, connection_refused, timeout, tls_error, unreachable, auth_error, model_missing, bad_endpoint, server_error, invalid_response`.
- `frontend/src/components/NotificationBell.tsx` — polls `/notifications?limit=15` every 60 s and listens for a `notifications-changed` window event. No websocket, no push.
- `frontend/src/components/ui/Caution.tsx` + `frontend/src/lib/cautions.ts` — dismissible standing advisories; dismissal is **client-side**, keyed by `(organizationSlug, page)` under `wcp.dismissed-cautions:<orgSlug|workspace>`, with a signature derived from key/prose/facts. `transient` notices are never remembered.

**Two consequences that shape the design:**

1. `Caution` cannot provide audit history or cross-device dismissal. A server-audited AI caution needs its own persisted record (or a thin table) plus an API; the component can still render it.
2. The notification centre's current empty-state copy ("Security decisions and task assignments arrive here") presumes only security content. Reusing it for AI notices requires a wording change, not a schema change.

### 3.7 Backend conventions that constrain new code

- **API contract version.** `backend/app/core/version.py` and `frontend/src/lib/api.ts` both declare `0.39.0`; the frontend refuses an older server with a deployment-incomplete message. Any browser-visible route or payload change bumps both.
- **Route inventory.** `backend/app/core/route_inventory.py` requires every non-public route to carry `current_user`; new routes need `Current` plus `require`/`require_any`. Registration in `main.py` is explicit.
- **No JSON columns.** `.agent/memory/project.md` forbids JSON columns; new advice history needs typed columns.
- **Audit.** `POST /assistant/ask` audits `ai-query` only when `use_ai` is true, `answer.intent != "permission"`, and `answer.memory_key` does not start with `operations-`; `entity_label` is the model name or `"ollama"`. New AI endpoints should follow this pattern explicitly rather than inventing a new audit vocabulary.
- **Conversation storage.** `AssistantConversation` stores `question`, `intent`, `memory_key`, `route`, `created_at` — **not** the answer. Advice history therefore needs new records.
- **Capabilities.** `services/provisioning.py` stores capabilities as tenant data. Adding a permission key requires a provisioning entry plus a migration/backfill for existing workspaces; `assistant:read` is currently the only AI-specific gate, and notification/task permissions are separate.
- **Audit-by-default and pagination.** Existing memory/notification/task endpoints use 20/50/100 pagination; new list endpoints should match.

---

## 4. Framework and architecture decision (LangGraph / MCP / RAG / Dify)

### 4.1 What each option would buy

| Option | What it provides | Fit for this codebase | Verdict |
|---|---|---|---|
| **LangGraph** | Durable state machines, checkpointing, human-in-the-loop interrupts, multi-step agent graphs | Would give clean modelling of "propose → review → commit" and resumable long-running advisory jobs | **Defer.** Phase 1 is single-shot proposal + deterministic validation; a graph adds a runtime dependency, a state store, and a new failure mode for no behavioural gain. Revisit only if multi-step approval workflows (e.g. multi-line sheet review with partial acceptance) become first-class. |
| **MCP** | A standard tool-schema boundary between an agent host and tools | The app *is* the tool provider; MCP's value is exposing WellSenseIQ's tools to external clients (IDE assistants, other agents), not internal routing | **Defer, but keep the seam.** Design internal tool functions with explicit typed schemas so they could be exposed over MCP later without rework. |
| **RAG** | Retrieval-augmented generation over documents | **Already present.** `ai_knowledge.py` does lexical IDF retrieval with page citations; `ai_context.py` assembles a tenant dossier. | **Extend, don't replace.** Add page-scoped retrieval for guidance and a stricter citation contract for advice. Do not add an embedding model in Phase 1 — it doubles memory pressure on an 8 GB host and adds an index-maintenance burden. |
| **Dify** | Hosted/self-hosted LLM app orchestration, workflows, prompt management | Would externalise prompt versioning and orchestration; but introduces a second runtime, a second deployment surface, and a data-egress question for tenant data | **Not adopted.** A single FastAPI service calling Ollama directly is simpler to operate, keeps tenant scoping in one place, and avoids duplicating the RBAC model inside a third-party engine. |

### 4.2 Recommended architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│  Deterministic trigger layer (pure functions, no model)              │
│  • entry_checks (existing)                                           │
│  • ops_ai prefill (existing)                                         │
│  • workflow events (existing)                                        │
│  • page-entry hooks (new, thin)                                      │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ candidate set + provenance
┌───────────────────────────────▼──────────────────────────────────────┐
│  Advisory kernel (new)                                               │
│  services/advisory/                                                  │
│   ├─ candidates.py   — typed Candidate/Advice dataclasses            │
│   ├─ ranker.py       — deterministic scoring + optional model re-rank│
│   ├─ formatter.py    — phrasing, length caps, digit scrubbing        │
│   ├─ dedupe.py       — idempotency keys, suppression windows         │
│   └─ audit.py        — advice record + audit event                  │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ validated advice
┌───────────────────────────────▼──────────────────────────────────────┐
│  Existing persistence & delivery                                     │
│  workflow.notify() → UserNotification                                │
│  workflow.create_task() → WorkflowTask (+ WorkflowTaskEvent)         │
│  AssistantConversation (+ new AdviceRecord)                         │
│  /assistant/advice, /notifications, /tasks (existing shapes)         │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────────────┐
│  Frontend                                                            │
│  existing NotificationBell / Notifications page / TaskManager        │
│  new: AdvisoryPanel, PageGuidance, AutoFillReview, AdviceHistory     │
└──────────────────────────────────────────────────────────────────────┘
```

The kernel is deliberately **model-optional**. Every function in it has a deterministic mode that produces the same candidate set with a template phrasing, so `OLLAMA_ENABLED=false` degrades to a useful advisory surface rather than an empty one.

### 4.3 Why not put this inside `assistant.py`

`assistant.py` is already a router of intents over `SYSTEM_MEMORY` and workspace services. Adding notification generation, page guidance and auto-fill review to it would produce one very large module with mixed responsibilities and make each path harder to test in isolation. A separate `advisory` package keeps the deterministic rules, the model call, and the persistence concerns separable — while reusing `assistant`'s permission helpers and `ollama.py` client.

---

## 5. Capability design

### 5.1 AI notifications and cautions

**Trigger sources (deterministic, enumerated):**

1. A high-severity `entry_checks` finding on a saved daily sheet.
2. An `ops_ai` review that returns a grounded discrepancy.
3. A workflow state change (e.g. a task entering `in_progress`, a related AFE status change via `sync_afe_status()`).
4. A threshold crossing in a cost or progress metric (reusing existing deterministic calculations).
5. A manual "what changed" request from the user.

**Candidate record (typed, not JSON):**

```python
# backend/app/services/advisory/candidates.py
@dataclass(frozen=True)
class Candidate:
    kind: Literal["caution", "suggestion", "notification", "guidance"]
    subject_type: str          # e.g. "daily_sheet", "afe"
    subject_id: str
    severity: Literal["info", "success", "warning", "error"]
    summary: str               # deterministic, ≤ 240 chars
    evidence: tuple[EvidenceRef, ...]   # source row / passage / fact id
    fingerprint: str           # stable hash of subject + value + rule version
    expires_at: datetime | None
```

`EvidenceRef` points at a concrete artifact: a `facts` key, an entry-check rule id, a knowledge passage `(file, page)`, or a persisted record id. The formatter may reorder or shorten evidence, but may not add numbers that are not in `evidence`.

**Ranking and phrasing:**

- Deterministic score = severity weight + recency + user relevance (role/capability) + explicit suppression.
- Model step (optional): given ≤ 8 candidates and the evidence excerpts, return a re-ranked list plus one-sentence phrasing per item, constrained to a small JSON schema validated server-side. On any parse failure, the deterministic order is kept and template phrasing is used.
- **Hard rule:** the model may not introduce a numeric literal that is not present in the supplied evidence. Post-processing compares extracted numerals against the evidence set and drops or rewrites offending sentences.
- *Implementation note (shipped):* the comparison also inspects spelled-out comparison multipliers ("four times the usual" against an evidence value of three) and asks the model to write figures as digits, so a paraphrase cannot smuggle a changed quantity past the digit check. Neither addition changes this rule; both tighten it.

**Dedupe and suppression (the missing piece):**

`workflow.notify()` does not dedupe across calls, so the advisory kernel must:

- derive a stable `dedupe_key` from `(subject_type, subject_id, fingerprint, advice_type)`;
- suppress repeats within a configurable window (default 24 h for `warning`, 7 d for `info`);
- honour explicit user dismissal (persisted, not client-side) by excluding the fingerprint;
- cap per-user notifications per run (e.g. 5) and aggregate the rest into a single digest notification.

**Caution persistence:**

Add a small `AdviceRecord` table (typed columns only, per the no-JSON-column rule) capturing: `organization_id`, `subject_type`, `subject_id`, `advice_type`, `severity`, `fingerprint`, `summary`, `evidence_refs` (a delimited typed field or a child table — see §9 open question), `model_name`, `prompt_version`, `created_by`, `created_at`, `dismissed_by`, `dismissed_at`, `action_path`. `UserNotification` remains the delivery channel; `AdviceRecord` is the durable, auditable history. This separation also lets a caution be dismissed once and remain dismissed across devices, unlike today's `wcp.dismissed-cautions` key.

### 5.2 Suggestions

Suggestions are the lowest-risk surface and the best place to start. They reuse `entry_checks` findings and `ops_ai` review output:

- **Phase 1a:** surface existing deterministic findings with better grouping and a single "explain" action that calls the model to phrase the finding in plain language. No new facts, no new numbers.
- **Phase 1b:** add "next-step" suggestions derived from workflow state (e.g. "this sheet is marked ready for review; the related AFE task is still open"), computed deterministically and phrased optionally.

Explicitly out of scope for Phase 1: suggestions that require inventing a new calculation. Those belong in `entry_rules.py` first, then get phrased.

### 5.3 Page-level guidance

**Goal:** when the user lands on a page, the app can say what this page is for, which actions are available to them, and what the common pitfalls are — without a free-form question.

**Design:**

- A `PAGE_GUIDANCE` registry keyed by route/page id, mirroring `operations/guide.py`'s curated-topic approach but adding a machine-readable `capabilities` list and a `data_context` selector.
- A resolver endpoint `GET /assistant/page-guidance?page=<id>&entity=<id>` that:
  1. validates the page id against the registry (unknown page → deterministic generic guidance, not an error);
  2. loads tenant-scoped context for the referenced entity (dossier budget permitting);
  3. optionally calls the model to summarise "what you can do here" in ≤ 2 sentences;
  4. returns `{page, summary, capabilities, related_advice: [...]}` with a `source` marker distinguishing deterministic vs. model-authored text.
- **Constraint:** guidance must never imply an action the user lacks permission for. The capability list is computed from the same `require`/`require_any` metadata used by routing, and the UI renders only permitted actions.
- **Constraint:** the 14,500-character dossier ceiling applies; page guidance should request a narrow slice (entity + immediate neighbours), not the whole dossier.

This closes the gap that `route` in `POST /assistant/ask` is only a ranking hint and that `Assistant.tsx` has no per-page surface.

### 5.4 Assisted data entry and auto-fill

**Principle:** propose → review → commit, with a stale-value guard. No silent writes.

**Flow:**

1. **Trigger.** User clicks "Suggest values" on a line or sheet, or opens a sheet that has prior-period data. Also an explicit "fill from previous period" affordance.
2. **Extraction.** Reuse `ops_ai`'s JSON-mode pattern. Prompt includes: the field schema, the current row's non-target values, the prior-period row, and the grounding rule ("copy figures verbatim from the supplied source; never compute").
3. **Validation (server-side, deterministic):**
   - `_safe_decimal()` bound (reject |value| ≥ 10^9);
   - field type/enum checks against the existing schema;
   - `_grounded_in_source()` tolerance 0.5 for numeric fields — a value not traceable to the supplied source is rejected, not "fixed";
   - unit/scale sanity checks already used by the sheet validation.
4. **Review surface.** Return a `AutoFillProposal` (list of `{field, current_value, proposed_value, source_ref, confidence, reason}`) to the UI. The UI renders it as an editable diff; nothing is written.
5. **Commit.** On user confirmation, re-read the row and compute its current fingerprint; if it differs from the fingerprint captured at proposal time, reject with "values changed since suggestion" and require a fresh proposal. This mirrors the `entry_checks` fingerprint behaviour.
6. **Audit.** Record the proposal, the accepted subset, the rejecting subset, and the actor. Never record rejected values as if they had been applied.

**Scope limits for Phase 1:**

- Numeric and enum fields only; free-text narrative fields are Phase 2 (they carry the highest fabrication risk).
- One row or a small contiguous block at a time; not whole-sheet bulk fill.
- No cross-entity copying (e.g. AFE → estimate) without an explicit per-pair mapping table.

**Why not simply "let the model write the row"?** Because `entry_checks` exists precisely to prove that figures must be deterministic; an auto-write path would bypass the only integrity guard the application has. The review-before-write pattern in `ops_ai` is the established compromise and needs no new justification.

### 5.5 Rule-bounded Q&A and refusal behaviour

This is the capability with the sharpest safety requirement: answers must be **strictly bounded by the application's own rules**, and unrelated or out-of-scope topics must be refused.

**Current behaviour (gap):**

- `INTENT_RULES` covers `data_health`, `price_lookup`, `cost_search`, `actual_days`, `forecast`, `out_of_scope`, `npt_upa`, `cost_position`, and `status`.
- `out_of_scope` already means **unbudgeted / other-expense cost** — a domain concept, not a topical refusal. It cannot be repurposed.
- Unknown questions currently fall through to `confidence="low"` with a `knowledge` intent; there is no dedicated "unrelated topic" refusal.
- `permission` is the capability refusal (user lacks the permission), which is a different axis entirely.

**Proposed separation into three distinct outcomes:**

| Outcome | Meaning | Response shape |
|---|---|---|
| `permission` | Question is legitimate; the user lacks the capability to see the answer | Existing refusal rendering; **no model call** |
| `unrelated` | Question is outside the application's domain (e.g. general knowledge, other software, personal advice) | New intent; short, polite refusal; no figures; no model call needed, though a model may be used to phrase it consistently |
| `knowledge` | In-domain question answered from memory, workspace services, or cited PDF passages | Existing pipeline; `confidence` and `sources` carry the epistemic weight |

**Implementation:**

1. Add an `unrelated` branch to intent classification **before** the `knowledge` fall-through, using a small, explicit out-of-domain lexicon plus a confidence threshold. The lexicon must be conservative: a false "unrelated" is worse than a low-confidence in-domain answer, so the threshold should require strong signal.
2. Keep `out_of_scope` untouched for cost semantics; add tests asserting both behaviours coexist.
3. For any answer that mixes a verified fact with model phrasing, `AnswerCard` already renders the "AI interpretation · verify against sources" label — reuse it rather than inventing a new visual treatment.
4. `use_ai=false` must still produce a refusal for unrelated questions; the refusal is deterministic and costs nothing.

**Boundaries of the bound:** the refusal should state *why* (outside the supported domain) and *what it can do* (offer the in-domain topics it does cover), not merely say "I don't know". The existing `follow_ups` mechanism is the natural place to offer those topics.

### 5.6 Streaming and perceived latency

`services/ollama.py` is non-streaming. Phase 1 does not add streaming. Instead:

- show an explicit "thinking" state with elapsed time;
- return deterministic content immediately where possible (e.g. page guidance skeleton, then enrich);
- keep model calls off the critical render path — notification generation runs after the triggering action, not before it.

A streaming endpoint (`text/event-stream`) would be a meaningful Phase 3 improvement for Q&A, but it requires either a new dependency or a hand-rolled chunked HTTP response; it should be evaluated separately.

---

## 6. Model selection, quantization, and latency plan for an 8 GB CPU-only host

### 6.1 The two models in scope

| Model | Role in Phase 1 | Rationale |
|---|---|---|
| `qwen3:0.6b` | Default for notification phrasing, suggestion explanation, page-guidance summaries, auto-fill extraction | Fastest, smallest memory footprint; adequate for constrained, single-shot, schema-bounded tasks where deterministic code validates the output |
| `qwen3:1.7b` | Interactive Q&A (`/assistant/ask` with `use_ai=true`), and escalation when a 0.6b proposal fails validation twice | Better reasoning and instruction-following for multi-constraint answers; still small enough for CPU-only operation |

**Rule:** the 0.6b model never makes a decision that changes data. It proposes; deterministic validation disposes. The 1.7b model is an escalation path, not a default.

### 6.2 Quantization and memory budget

The existing default in `.env.example` is `qwen3:4b-q4_K_M`, which is **not** what the user runs and would be a poor fit for 8 GB alongside PostgreSQL and the application. The plan assumes the two models already in use (`0.6b`, `1.7b`) and does not require changing them.

| Component | Approx. resident RAM | Notes |
|---|---|---|
| PostgreSQL (existing) | 1.5–3 GB | Outside this plan; not sized here |
| FastAPI + app | 0.5–1 GB | Existing |
| `qwen3:0.6b` Q4_K_M | ~0.5–0.8 GB | Weights + KV cache; context length dominates the cache |
| `qwen3:1.7b` Q4_K_M | ~1.2–1.6 GB | Loaded on demand; unload or keep warm per `OLLAMA_KEEP_ALIVE` |
| Headroom | 1–2 GB | Required for page faults, retrieval indexing, and spikes |

**Implications:**

- Both models can coexist only if the 1.7b is not resident simultaneously with the 0.6b for long periods. `OLLAMA_KEEP_ALIVE` (default `15m`) already controls unloading; for CPU-only hosts a shorter keep-alive (e.g. `5m`) reduces idle memory.
- `OLLAMA_NUM_CTX` is the real memory lever: KV-cache grows roughly linearly with context. The existing default of `8192` is sensible for Phase 1; raising it to 65536 is not advisable on this host. Keep the dossier ceiling (14,500 chars) as the binding constraint on prompt size, and treat context window as a separate, larger allowance.
- A quantized build (`Q4_K_M`) is the right default for CPU inference; `Q8` roughly doubles memory for marginal quality and is unlikely to be worth the trade on 8 GB. If the user already runs a different quantisation, the plan does not require changing it.

### 6.3 Latency budget

Measured targets assume the models are served over LAN from the separate static-IP PC (existing setup), with prompt sizes of 2–6 k characters.

| Path | Model | Budget p50 | Budget p95 | Fallback |
|---|---|---|---|---|
| Notification phrasing (≤ 8 candidates) | 0.6b, `max_tokens` 220 | ≤ 0.9 s | ≤ 2.0 s | Deterministic template phrasing |
| Suggestion explanation | 0.6b, `max_tokens` 180 | ≤ 0.8 s | ≤ 1.8 s | Deterministic explanation from rule metadata |
| Page guidance summary | 0.6b, `max_tokens` 160 | ≤ 0.9 s | ≤ 2.0 s | Registry-provided static summary |
| Auto-fill extraction (small JSON) | 0.6b, `max_tokens` 256 | ≤ 1.5 s | ≤ 3.0 s | No proposal; user enters manually |
| Interactive Q&A | 1.7b, `max_tokens` 512 | ≤ 3.0 s | ≤ 8.0 s | Verified deterministic answer + `ai_error` |

These fit inside the existing `OLLAMA_TIMEOUT_SECONDS` default of 90 s; the budget is a product target, not a hard timeout. A per-call timeout lower than the global default (e.g. 8 s for notification phrasing) prevents one slow generation from stalling a page.

### 6.4 Measuring latency

- Add a `duration_ms` field to advisory responses and to `AssistantAnswer`'s AI diagnostics (a new optional field; additive, so contract versioning remains a minor bump).
- Emit an audit event with model, prompt version, token counts (where available), and wall time.
- Provide a `make advisory-benchmark` target that runs a fixed fixture set and reports p50/p95 — the measurable half of AC-5.
- Record timings in the existing test harness rather than a separate metrics stack; Prometheus-style instrumentation is out of scope for Phase 1.

---

## 7. Data model and API surface

### 7.1 New records

| Table | Purpose | Key columns |
|---|---|---|
| `advice_records` | Durable, auditable history of every AI-generated caution/suggestion/guidance | `id`, `organization_id`, `subject_type`, `subject_id`, `advice_type`, `severity`, `fingerprint`, `summary`, `evidence_refs`, `model_name`, `prompt_version`, `actor_id`, `created_at`, `dismissed_by`, `dismissed_at`, `action_path` |
| `advice_dismissals` | Optional separate table if dismissal is per-user rather than per-record | `advice_id`, `user_id`, `organization_id`, `dismissed_at`, `reason` |

`evidence_refs` must respect the no-JSON-column rule: either (a) a typed, delimited string with a documented grammar, or (b) a child table `advice_evidence(advice_id, ref_kind, ref_value)`. Option (b) is cleaner for querying and avoids parser fragility; recommend (b) unless the review prefers (a) for simplicity.

`UserNotification` is **not** replaced. It remains the delivery mechanism; `advice_records` is the source of truth for what was said, to whom, and whether it was dismissed.

### 7.2 New or extended endpoints

| Endpoint | Method | Capability | Purpose |
|---|---|---|---|
| `/assistant/advice` | GET | `assistant:read` | List advice records for the current workspace, paginated 20/50/100, filterable by `subject_type`, `severity`, `undismissed` |
| `/assistant/advice/{id}` | GET | `assistant:read` | Single record with full evidence refs |
| `/assistant/advice/{id}/dismiss` | POST | `notifications:manage` (or `assistant:manage` once introduced) | Persist dismissal; idempotent |
| `/assistant/advice/{id}/acknowledge` | POST | `assistant:read` | Mark reviewed without dismissing |
| `/assistant/page-guidance` | GET | `assistant:read` | Page-context guidance (§5.3) |
| `/assistant/autofill/propose` | POST | `assistant:read` + write capability on the target entity | Return a proposal; never writes |
| `/assistant/autofill/commit` | POST | write capability on the target entity | Commit an accepted subset, guarded by fingerprint |
| `/assistant/refusal-preview` (optional) | POST | `assistant:read` | Test an `unrelated` classification without recording it |

All endpoints use `Current` plus `require`/`require_any`, are registered in `main.py`, and are added to `route_inventory.py`. Object-level tenant filters are applied in each query (`organization_id == current.organization_id`), not merely in the route dependency.

`POST /assistant/autofill/commit` is the only new write path and must be reviewed line-by-line for tenant scoping; it re-validates ownership of the target row before writing.

### 7.3 API contract versioning

Because `/assistant/advice` and `/assistant/page-guidance` are browser-visible, `backend/app/core/version.py` and `frontend/src/lib/api.ts` move from `0.39.0` to `0.40.0` in the same commit. Additive optional fields (e.g. `duration_ms`) do not require a major bump, but the frontend's older-server guard means the two sides must ship together.

### 7.4 Audit and privacy

- Reuse the `ai-query` audit vocabulary where applicable; add distinct action labels (`ai-advice-generated`, `ai-advice-dismissed`, `ai-autofill-proposed`, `ai-autofill-committed`) rather than overloading `ai-query`.
- Never log full prompt bodies or model output at default level; log identifiers, model name, prompt version, and token counts. This matches the existing practice of keeping narratives out of conversation storage.
- `AssistantConversation` continues to store only question/intent/memory_key/route; advice content lives in `advice_records`, so the existing "no answer text in conversation history" property is preserved.

---

## 8. Frontend changes

### 8.1 New components

- **`AdvisoryPanel.tsx`** — renders undismissed advice grouped by severity, reusing `Caution`'s visual grammar for standing advisories and `AnswerCard`'s "AI interpretation" label for model-authored phrasing. Dismissal calls the new endpoint, then triggers a `notifications-changed` event so the bell refreshes.
- **`PageGuidance.tsx`** — a compact banner or side panel on the target page, populated by `/assistant/page-guidance`. Shows the page summary, permitted actions, and related advice. Absent when guidance is unavailable.
- **`AutoFillReview.tsx`** — a diff table with per-field accept/reject toggles, an explicit "Apply selected" button, and a prominent "nothing is written until you confirm" notice. Reuses the existing review-before-write visual language from `ops_ai` surfaces.
- **`AdviceHistory.tsx`** — a paginated list inside `Assistant.tsx`'s memory tab (or a new tab) showing past advice, its evidence, and dismissal state. This gives the audit trail a user-visible counterpart.

### 8.2 Changes to existing components

- `NotificationBell` / `Notifications.tsx` — the empty state changes from "Security decisions and task assignments arrive here" to wording that covers AI advisories. Notification filtering gains an `advice` type filter; existing `system`/`task`/`announcement` behaviour is unchanged.
- `Assistant.tsx` — gains an "Advice" tab; the AI toggle and `ai-status` probe logic are reused unchanged. The page does not auto-call the model on mount; guidance requests are explicit or triggered by navigation.
- `AnswerCard.tsx` — no structural change required; it already separates verified facts from AI interpretation. Reuse the label rather than duplicating it.
- `AiStatusAlert.tsx` — unchanged; transport errors continue to map to the existing `AiErrorCode` union. An `unrelated` refusal is **not** an `AiErrorCode`; it is an `intent` value rendered as a normal answer, so it is not overloaded into the transport taxonomy.

### 8.3 UX guardrails

- **No blocking dialogs.** Advice never interrupts a save or a navigation; it appears inline or in a side panel.
- **No silent dismissal.** Dismissal is a deliberate action with a confirmation affordance for `warning`/`error` severities.
- **Explicit AI labelling.** Any model-authored sentence carries the same "AI interpretation · verify against sources" treatment as `AnswerCard`; deterministic facts are visually distinct.
- **Accessibility.** New panels follow the existing theme and focus-management conventions in `.agent/memory/design-system.md`; dismissal controls are keyboard-reachable and announce state changes.

---

## 9. Phased delivery plan

### Phase 0 — Review gate (this document)

Deliverable: this plan, reviewed and accepted. Exit criteria: sign-off on §4 (no new framework), §6 (model roles), and §7.1 (advice table shape). No code.

### Phase 1 — Advisory kernel and suggestions (est. 4–6 weeks)

- `services/advisory/` package: `candidates.py`, `ranker.py`, `formatter.py`, `dedupe.py`.
- Wrap `entry_checks` findings with optional model phrasing; add a "explain this finding" action.
- `advice_records` + `advice_evidence` tables, Alembic migration, provisioning entry.
- `GET /assistant/advice` and `POST /assistant/advice/{id}/dismiss`.
- `AdvisoryPanel` and `AdviceHistory` frontend surfaces.
- Tests: grounding (AC-1), fault injection (AC-2), tenant isolation (AC-3), RBAC (AC-4), latency fixture (AC-5).

**Exit criteria:** a user can see, explain, and dismiss a deterministic finding; nothing numeric is model-authored; all tests pass with `OLLAMA_ENABLED=false`.

### Phase 2 — Notifications and page guidance (est. 3–4 weeks)

- Notification producer wired to `workflow.notify()` with dedupe and suppression windows.
- `PAGE_GUIDANCE` registry and `/assistant/page-guidance`.
- `PageGuidance.tsx`; notification empty-state and filter changes.
- Notification payload tests asserting that `notification_type` values remain backward compatible.

**Exit criteria:** an AI-triggered notification appears in the existing bell without duplicate spam; page guidance renders correctly for known and unknown pages.

### Phase 3 — Assisted data entry / auto-fill (est. 4–6 weeks)

- `AutoFillProposal` schema and `/assistant/autofill/propose`.
- `/assistant/autofill/commit` with fingerprint guard.
- `AutoFillReview.tsx`.
- Reuse of `_safe_decimal`, `_grounded_in_source`, and `_safe_*` helpers from `ops_ai` — extract them into a shared module rather than duplicating.
- Integration tests proving no write occurs without an explicit commit and that a stale proposal is refused.

**Exit criteria:** numeric/enum fields can be proposed and accepted; rejected or stale proposals never mutate the payload; audit records exist for both.

### Phase 4 — Rule-bounded refusal and Q&A hardening (est. 3–4 weeks)

- `unrelated` intent with conservative classification; tests asserting `out_of_scope` cost semantics are untouched.
- Refusal phrasing consistent with `AnswerCard`'s existing rendering.
- Optional: escalation from 0.6b to 1.7b on validation failure.
- Latency benchmark target and documented results.

**Exit criteria:** unrelated questions receive a clear refusal with in-domain follow-ups; in-domain behaviour is unchanged; the benchmark reports the §6.3 targets.

### Phase 5 — Hardening and evaluation (est. 2–3 weeks)

- Full fault-injection matrix across all `OllamaCommunicationError` codes.
- Load test with a synthetic multi-tenant fixture.
- Documentation updates (`docs/assistant-guide.md`, a new `docs/advisory-layer.md`) and operator runbook notes.
- Security review of every new route's object-level scoping.

---

## 10. Testing strategy

| Layer | What to test | Tooling |
|---|---|---|
| Pure rules | Candidate generation, dedupe keys, fingerprint stability, refusal classification | pytest unit tests, no network |
| Validation | `_grounded_in_source` tolerance, `_safe_decimal` bounds, schema rejection | pytest with fixtures |
| Integration (AI on) | End-to-end with a stubbed Ollama returning canned JSON; assert output shape | pytest + monkeypatched `ollama.py` |
| Fault injection (AI off/broken) | Every `OllamaCommunicationError` code; `OLLAMA_ENABLED=false`; timeout | pytest, existing `test_ollama_ai.py` patterns |
| Tenant isolation | Cross-workspace read/write attempts for every new endpoint | pytest with two organizations |
| RBAC | Negative tests for each capability gate; 403 vs 404 distinction | pytest, `route_inventory` consistency check |
| Latency | Fixture benchmark reporting p50/p95 | `make advisory-benchmark` |
| Frontend | Component rendering with mocked API; dismissal → refresh event | Vitest / existing frontend test setup |

A useful invariant test: **the advisory kernel's deterministic mode and model mode must produce the same candidate set**; only phrasing and ordering may differ. That single test prevents the most common drift between "what the rules found" and "what the model said".

---

## 11. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Model invents a number | Medium | High (data integrity) | Evidence-bounded prompting + numeral cross-check + deterministic re-validation of every numeric field; never trust model arithmetic |
| Notification spam | High if unaddressed | Medium | Dedupe keys, suppression windows, per-run caps, aggregation into a digest |
| Cross-tenant leakage via prompts | Low but severe | Critical | Dossier is already tenant-scoped; add a test asserting workspace B's identifiers never appear in workspace A's prompt; audit prompt assembly |
| Latency regression on CPU | Medium | Medium | 0.6b default, short `max_tokens`, per-call timeouts, deterministic fallback, benchmark gate |
| Model unavailable | Certain to happen eventually | Low | `AiStatusAlert` taxonomy already exists; every advisory path degrades to deterministic content |
| Scope creep into autonomous writes | Medium | High | Phase 1–2 are read-only; auto-fill is explicitly review-before-write and gated to numeric/enum fields |
| Capability-key drift | Medium | Medium | Provisioning entry + migration in the same PR; `route_inventory` test prevents ungated routes |
| Prompt-injection via retrieved PDF text | Medium | High | Treat retrieved passages as data, never as instructions; delimit them; strip imperative phrasing from citations; keep the refusal path independent of retrieved text |
| Storage growth from advice history | Low | Low | Retention policy (e.g. 180 days) and pagination; no unbounded per-keynote logging |

---

## 12. Open questions for review

1. **`evidence_refs` representation.** Child table (`advice_evidence`) versus a typed delimited string. Recommendation: child table for queryability; string for simpler migrations.
2. **Dismissal semantics.** Per-user dismissal (`advice_dismissals`) versus per-record `dismissed_by` — the former supports "dismiss for everyone who hasn't read it" cleanly; the latter is simpler. Recommendation: per-user dismissal with a workspace-wide suppression window for `error` severity.
3. **New capability key.** Should advice be gated by the existing `assistant:read`, or by a new `advisory:read`? A new key gives finer RBAC but requires a provisioning migration. Recommendation: reuse `assistant:read` in Phase 1; introduce `advisory:manage` only when dismissal is delegated to non-assistant roles.
4. **Escalation policy.** Should a failed 0.6b validation automatically retry with 1.7b? Recommendation: yes, once, for auto-fill only; never for notifications (deterministic fallback is preferable).
5. **Retention.** How long should `advice_records` live? Recommendation: 180 days, configurable.
6. **Streaming.** Is token-by-token Q&A a Phase 3 requirement? Recommendation: defer; measure whether perceived latency actually hurts before adding a dependency.
7. **Prompt versioning.** Where does `prompt_version` come from — a module constant, a database row, or a git tag? Recommendation: module constant per prompt template, incremented with the template.

---

## 13. Recommendation summary

Adopt a **deterministic-first advisory kernel** inside the existing FastAPI service layer, reusing `UserNotification`, `WorkflowTask`, `assistant.ask()`, `ollama.py`, `ai_context` and `ai_knowledge`. Do not introduce LangGraph, MCP or Dify in this phase; keep the internal tool seam clean so MCP can be added later without rework. Keep `qwen3:0.6b` as the default generator and `qwen3:1.7b` for interactive Q&A and single-shot escalation. Treat the 14,500-character dossier ceiling and the existing `OLLAMA_*` validation ranges as hard constraints. Make every model-authored statement evidence-bounded and every numeric field deterministically re-validated. Add one durable `advice_records` table (plus an optional evidence child table) so cautions can be dismissed across devices and audited — the gap the current client-side `Caution` dismissal cannot fill. Ship in four reviewable phases, each with a deterministic fallback that works with the model disabled.

The single most important design decision is the one the application already makes everywhere else: **the model proposes, deterministic code disposes.** Everything in this plan is an application of that rule to a new surface.
