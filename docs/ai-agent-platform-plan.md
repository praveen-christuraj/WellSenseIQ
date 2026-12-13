# WellSenseIQ — Model-Independent AI Agent & Application Knowledge Plan

**Status:** Implementation reference; the provider and read-tool foundation is present on the active branch, with broader coverage and evaluation still open.
**Prepared:** 2026-12-13
**Scope:** Repository-wide AI coverage, secure access to business data and workflows, and a private company-hosted model integration.
**Verification note:** No pytest suite or GitHub checks were run for this implementation pass.

### Active-branch implementation snapshot

The current branch adds a provider-neutral request/reply contract with Ollama and OpenAI-compatible adapters; a bounded planner that can propose only registered tools; typed read-only Invoice Processing and Well Operations tools; tenant/capability revalidation at execution; deterministic rendering with citations, filters, freshness and limits; audit traces; and deterministic fallbacks. Contextual Assistant entry points cover IDVS, Operations reports and selected wells. Existing invoice, AFE, cost and Operations calculations remain the source of truth.

The repository inventory below records the pre-implementation baseline and should not be read as a description of the current branch. Remaining plan work includes the generated full-application coverage manifest/scanner, staged module expansion, a sanitized evaluation harness, deployment-specific provider compatibility validation, and measured latency/quality rollout.

## 1. Executive recommendation

Build one **model-independent, deterministic-first agent layer** inside the existing FastAPI application. It should understand WellSenseIQ’s modules and workflow, select a small set of approved read tools, call existing domain services, and present a sourced answer. A model should interpret the user’s question and explain verified results; it must not receive database credentials, invent or calculate business figures, issue unrestricted SQL, or perform finance/operations writes on its own.

The goal is not to put all 176 ORM tables into every prompt. It is to make **every table and application workflow accounted for** in a generated coverage catalogue, then expose appropriate data through carefully designed, permission-checked, domain-level tools. Sensitive/internal tables should be explicitly excluded with a reason. This provides broad discoverability without turning the model into a database administrator.

Recommended order:

1. Produce a machine-checkable inventory of code, routes, capabilities, database tables, workflows and current AI coverage.
2. Separate the AI provider interface from the current Ollama-specific implementation.
3. Add a strictly read-only tool registry and bounded orchestration layer.
4. Deliver two vertical slices first: **Invoice Processing / IDVS** and **Well Operations**.
5. Expand the same contract across the rest of the application, then improve retrieval, latency, evaluation and operator controls.
6. Consider model-proposed actions only as a later, separately approved feature with human confirmation and existing API authorization.

This extends the existing deterministic-first direction in `docs/assistant-guide.md`, `docs/ai-knowledge.md`, `docs/ollama-ai.md` and `docs/ai-advisory-layer-plan.md`; it does not require a new agent framework or model fine-tuning.

## 2. Static repository scan — what exists today

This was a read-only source review and static inventory, not a connection to a production database.

| Area | Finding |
|---|---|
| Application source | `backend/app` and `frontend/src` contain 539 Python/TypeScript/TSX source files, approximately 225,877 lines. |
| Data model | A static AST inventory found 176 declared ORM table mappings across 27 model files. This is the code-defined count; dynamic custom-dataset content and deployed-only database objects need separate inventory. |
| API surface | The committed route inventory records 707 method entries across 599 API paths with zero missing-authentication-dependency violations. The inventory itself correctly warns that authentication metadata is not proof of tenant/object-level scoping. |
| Existing code maps | `.agent/tools/graphify.py` can build the local import graph; `backend/app/core/route_inventory.py` inventories mounted routes, auth dependencies and declared capabilities. |
| Existing generic table access | `backend/app/services/database_browser.py` reflects the live schema and attempts workspace scoping, hides credential/session columns and tables, and limits preview/export. This is useful for inventory and human administration; it is **not** a safe contract for sending arbitrary table queries to an AI model. |
| Assistant | `POST /api/v1/assistant/ask` is deterministic-first. `assistant.py` matches curated memory and existing services, then optionally sends a bounded context to the configured model. The model is not given database credentials or direct SQL access. |
| Workspace context | `ai_context.py` contains a hand-maintained workflow map and builds a selected dossier. It has a 14,500-character cap and several row limits. These are deliberate bounds, but they mean the model is not being given every table or every matching record. |
| Invoice Processing | The assistant’s `_invoice_section()` currently calls the invoice dashboard and adds up to eight invoice **summary** rows. It does not assemble a full, query-specific invoice dossier covering lines, taxes, payment splits, approval history and every workflow detail. The Invoice Processing API/service already has much richer data and permissions, but is not yet exposed as a first-class AI tool surface. |
| Well Operations | This is more mature than invoice Q&A: `operations/guide.py` and `operations/ops_ai.py` provide curated engineering knowledge, deterministic live answers and a separate model-enrichment path. The operational context is still separately implemented and bounded (for example, fleet and named-well limits), so it can behave differently from the general Assistant and is not a universal application-wide agent. |
| Model connection | `services/ollama.py` and the `OLLAMA_*` settings are Ollama-oriented. The transport already has a basic OpenAI-compatible `/v1/chat/completions` path and `/v1/models` probe fallback, which may make a compatible corporate endpoint usable for a proof of connection. However, status/UI terminology remains Ollama-specific and the current chat payload does not define a general tool-calling contract. |
| Knowledge | Shipped Assistant memory, Operations guide/study material, workspace memory and optional per-workspace PDF retrieval already exist. Product/process knowledge and live record data are currently mixed into manually constructed prompt context rather than one governed catalogue. |

### Main diagnosis

The primary gap is **coverage and orchestration, not simply model size**. Current flows are a collection of good but separate deterministic handlers and model enrichments. There is no central, generated answer to “which module tables, business rules, permissions, services and workflows are covered by the AI?”; no uniform tool contract across modules; and no iterative model-to-tool-to-model agent protocol. Invoices therefore get a narrow summary, while Well Operations has a specialist experience of its own.

Some code-level details that should guide implementation:

- `assistant.py::ask()` chooses among keyword-based intent handlers and the Operations guide. For many less common questions, the base answer may be a low-confidence memory fallback; optional AI enrichment does not itself guarantee that the correct module query was run.
- `ai_context.py::build_assistant_dossier()` conditionally loads specific domains. The invoice portion is summary-oriented; the Operational portion is supplied through another builder. Expanding this by appending every table to a prompt would worsen token use and increase disclosure risk.
- `operations/ops_ai.py` already demonstrates useful patterns to reuse: deterministic summaries, source grounding, explicit capability checks, audit events and release of the read transaction before waiting for inference.
- `services/ollama.py` can be the first adapter, but provider-specific names, status shapes, settings and Qwen-specific handling should not become the application’s permanent abstraction.

## 3. Product and architecture principles

### 3.1 Separate three kinds of knowledge

1. **Application knowledge:** navigation, instructions, lifecycle steps, permission explanations, calculation definitions, status transitions and module relationships. Source this from curated workflow manifests, approved docs, shipped guide content and selected API/schema metadata. Cite the source document or page.
2. **Live workspace data:** invoices, operation reports, wells, costs, plans and other records. Read through existing domain services or explicit safe query functions. Return the values and provenance as structured evidence.
3. **General domain references:** engineering references and workspace-approved PDFs. Retrieve relevant, permission-appropriate passages and label them as reference material, never as proof that a workspace event happened.

Do not treat arbitrary production source code, an uploaded PDF, or a user-entered database cell as system instructions. Retrieved content is evidence, not authority.

### 3.2 Provider-independent answer contract

Create a small provider interface (for example, `LLMProvider`) with a normalized request/response contract for:

- model/provider metadata and health checks;
- a chat completion;
- structured JSON output where supported;
- optional native function/tool calls where supported;
- timeout, cancellation, usage/latency metadata and a typed provider error.

Keep `OllamaProvider` as a supported implementation. Add a company-model implementation for the AI server’s actual protocol, or a generic OpenAI-compatible implementation if that is the internal standard. Provider-specific request formats, model identifiers and authentication must be contained in adapters. Qwen-only options such as `/no_think` remain adapter capabilities rather than leaking into the agent core.

**Model-independent does not mean every arbitrary model can provide the same agent experience.** A model must be reachable and capable enough to follow the supported tool/structured-output protocol. If it cannot call tools reliably, the system still returns deterministic answers and instructions; it does not lower the security bar or fall back to model-authored numbers.

### 3.3 Safe agent flow

```text
Browser (Assistant or module-context Ask)
  → authenticated WellSenseIQ API
  → current user, organization and granted capabilities from the server
  → semantic router selects a small set of relevant module tools
  → model proposes a bounded tool call / structured plan (optional)
  → server validates tool name, schema, scope and permission on every call
  → existing module service returns typed, tenant-scoped evidence
  → deterministic calculation/provenance layer validates facts
  → configured private model explains the evidence (optional)
  → response includes answer, facts, tables, sources, limits and follow-ups
```

The model may request a registered tool such as `invoice_search` or `well_operation_summary`. It must **never** request `SELECT * FROM <model-chosen-table>`, supply a SQL string, choose an organization ID, or pass a permission override. Tool arguments are typed filters; the server injects the authenticated organization and user context.

For an endpoint with native tool calling, use the adapter’s supported tool-call format. For a model without native tool calls, ask for a constrained JSON plan and validate it against the same allowlist. Both paths execute the same server-side tools. Start with a small orchestration budget (for example, no more than four tool calls and two model round trips per question); measure and adjust this using the model server and query workload.

### 3.4 Shared response/evidence shape

Extend the existing `AssistantAnswer` contract only where needed. A useful data claim should carry:

- label, exact value, unit and currency (no cross-currency totals unless an explicit approved conversion is applied);
- source module, source record identifier/display key and the page/route to open;
- date range, status/scope filters and an `as_of` timestamp;
- calculation identifier and inputs when the value is computed;
- whether it is a recorded value, deterministic calculation, workflow rule or model explanation.

Keep deterministic facts separate from model prose, building on the current `verified_answer`, `facts[]`, `tables[]` and `sources[]` fields. If a tool returns no matching records, say “no matching records found for these filters,” not zero or “nothing exists” globally. If the caller cannot read a module, return the exact missing capability without leaking its values.

## 4. Full-application coverage catalogue and scanner

Create a versioned, human-reviewed AI coverage manifest. It should connect the application’s structure to its business meaning:

```text
module
  → routes and UI screens
  → capability keys
  → ORM models/tables and relevant columns/relationships
  → existing domain services/calculations
  → registered read tools
  → workflow rules and state transitions
  → approved knowledge sources
  → evaluation prompts and expected evidence
```

For each table, require one classification:

- **Tool-backed:** covered through one or more approved semantic tools;
- **Indirectly covered:** accessed as part of a module service/result, not independently queried;
- **Documentation/configuration only:** used to explain setup or workflow, with no broad record search;
- **Excluded:** sensitive or internal, with an explicit reason and responsible owner.

Do not expose every ORM table merely because it exists. Authentication/session/token/password material, security internals, personal conversation data, raw binary attachment content and system/migration tables should be excluded or narrowly mediated. User-visible business records should be classified by the existing module permission and any finer object/stage-level checks.

### Scanner inputs and outputs

Use or extend local static tools to scan:

1. SQLAlchemy model declarations and metadata, Alembic migration additions, foreign keys, soft-delete patterns and tenant keys.
2. FastAPI OpenAPI/routes and `require()` / `require_any()` capability metadata.
3. Frontend route/navigation configuration and typed API clients.
4. Existing domain/service call graphs, calculation helpers and current AI entry points.
5. Approved docs, workflow maps and reference-library metadata.

Generate a human-readable coverage report and machine-readable manifest during review/release. A newly added table or route should land as **unclassified**, not become callable automatically. Static results should flag likely unscoped reads, broad `.all()` queries in an AI call path, missing caps, duplicate workflow definitions, missing citations and old limits that truncate requested result sets. Human review remains necessary for row-level access, workflow semantics and tenant boundaries.

## 5. First release: Invoice Processing and Well Operations

### 5.1 Invoice Processing / IDVS tools

Use the existing invoice service and permission rules, not a parallel invoice calculation implementation. Initial read tools should cover:

- find invoices by IDVS number, invoice number, vendor, well, PO/SO, status, currency, overdue state and supported date fields;
- read one invoice’s summary and line items, showing invoice vs verified amounts, configured tax additions/deductions, disallowed amounts, advances, payable amount, due date and payment splits;
- explain the current lifecycle (draft, submission, digital sign-off stages, Accounts/EPICOR, approval/payment) and identify which stage is outstanding;
- answer bounded aggregate questions such as overdue counts/aging or discrepancy lists, grouped by currency and with explicit filters;
- read the caller’s own eligible approval queue only through the same assignment and stage-permission checks as the application.

Every figure must come from the existing service/calculation path, with an IDVS/record source and a link to the invoice detail/register. Preserve invoice-specific authorization: category membership is not a substitute for the relevant capability; assigned approvers only see records assigned to them; attachment download remains behind its existing permissions. Do not send attachment contents to the model by default.

**Not in the first release:** create/edit invoice, submit, approve, return, record payment, reassign signatories, delete, or export through an agent tool. For questions about those actions, explain the correct manual workflow and link to the authorized screen.

### 5.2 Well Operations tools

Reuse `operations/summary.py`, `analytics.py`, `reports.py`, `plans.py`, `documents.py`, extraction and existing operations domain calculations. The initial registered tools should support:

- a report/well summary scoped by well, drilling/completion scope and optional date range;
- daily report list/details with status, source date, measured depth (MD), true vertical depth (TVD), bit depth, section and provenance;
- NPT/UPA by code/cause/agency/vendor with hours and denominator shown;
- ROP, footage, progress, survey/DLS and timeline/schedule-position questions where source records support them;
- pending/missing reports, extraction-review state, active/superseded programme versions and document counts/metadata;
- the existing engineering glossary, code library, D&C reference material and guide workflow as separately cited knowledge.

Keep `ops-report:read`, `ops-plan:read`, `ops-doc:read` and `ops-master:read` distinct. A user with report access should not receive document bytes or master-code configuration just because they asked through the same Assistant. Respect report states and the existing definition of “verified” versus draft/unapproved data.

### 5.3 Expand across the application

After those two slices are stable, register tools for:

| Priority | Modules | Example question families |
|---|---|---|
| Next | AFE/SOW, Rig & Well, Vendors, PO/SO, Services and Master Data | AFE status/balance, planned vs adjusted scope, well lifecycle, vendor/order/service lookups, rates and effective dates. |
| Next | Daily Cost, Cost Reconciliation, Mud Cost, LIH, Fuel Cost, NDT | Actual/reconciled cost, source-sheet details, mud balance, LIH effect, fuel stock, inspection quantities. Preserve each module’s separate rules (for example, Mud Chemicals stay in Mud Cost). |
| Next | Cost Intelligence, usage/business dashboards and reports | Findings, forecasts, cost spikes, NPT/UPA matrices and report-building guidance, always linking back to evidence. |
| Later | Custom Data and Report Builder | Access only through their existing field/row grants and safe runtime filters; do not expose dynamic tables or formulas as arbitrary SQL. |
| Curated only / restricted | Users, roles, audit, backup, security and operational configuration | Explain permitted workflows; expose only narrowly reviewed, capability-gated summaries. Never expose credentials, sessions, tokens or security control values. |

The manifest is the coverage guarantee; the tools are intentionally semantic and module-specific. Cross-module questions can call multiple relevant tools and join results through established IDs/services, not by model-authored joins.

## 6. Corporate model connection and deployment

### Quick compatibility spike

The active branch includes an OpenAI-compatible Chat Completions adapter, native-tool normalization, provider-neutral status and error contracts, and the legacy Ollama adapter. The AI-platform owner must still verify the actual company server’s chat and model-discovery behavior before enabling it. Configure it server-side along these lines:

```dotenv
AI_PROVIDER=openai_compatible
AI_ENABLED=true
AI_BASE_URL=https://<private-model-host>
AI_CHAT_PATH=/v1/chat/completions
AI_MODELS_PATH=/v1/models
AI_MODEL=<company-model-id>
AI_API_KEY=<server-secret>
AI_CA_CERT=<optional-private-ca-bundle-path>
```

Staging and production require HTTPS for the selected AI endpoint; a bearer key is rejected over HTTP in every environment. Do not commit actual hostnames, keys or certificates. If the company server uses another protocol, add one adapter rather than changing module services or duplicating prompts. The model protocol and retention guarantees remain deployment decisions, not assumptions made by the adapter.

### Information needed from the internal AI team

- Endpoint protocol and exact chat/model-discovery paths;
- authentication method (Bearer key, mTLS or gateway identity), TLS/private CA requirements and network allowlist;
- model identifier(s), maximum context/output size, concurrency/rate limits, request timeout and streaming support;
- support for native tool calls and/or constrained JSON Schema output;
- whether embeddings are available and which approved model to use, if semantic PDF search later needs them;
- prompt/data retention, operator logging and “no public-cloud/no training” guarantees;
- whether the API can be reached from the WellSenseIQ API container/host through the required firewall path.

Inference must be server-to-server. Do not expose the model API key or prompt-bearing provider call in browser code. Protect the endpoint with TLS, restrictive network access, secret-manager/environment injection, bounded timeouts, concurrency control and a kill switch. When unavailable, display verified local results and a clear connection warning, consistent with the existing fallback behavior.

## 7. Security and data governance

- The current authenticated user, organization ID and capabilities are trusted server context. The model cannot choose or override them.
- Re-check authorization **for every tool call**, including subsequent calls in one agent turn. `assistant:read` alone is not blanket permission to every module.
- Prefer existing domain services and parameterized, allowlisted query builders. Tool inputs use typed filters and enforce safe sorting, page size, date ranges and maximum row counts.
- Use a read-only tool execution path. Prefer a read-only database role/session where it can be introduced without changing existing business behavior; otherwise enforce read-only tool implementations and, where supported, read-only transactions. No agent function should call a mutation service.
- Minimize prompt payloads: send only the matched records/fields needed for the question, not all tenant data or whole attachment bodies. Remove unnecessary email/person details from invoice/approval answers.
- Treat PDF text, report narratives, custom dataset cells and other retrieved content as untrusted data. Delimit it, keep it out of system instructions and reject any instructions embedded in it.
- Validate model output against the evidence returned by tools. Numeric, currency, date, status and code claims should be selected from structured tool results or deterministically calculated; do not trust model arithmetic.
- Audit provider/model, prompt/catalog version, tool name, actor, tenant, result status and duration. Do not log full prompts, model responses, attachment content, secrets or raw sensitive rows by default.
- Keep conversation history user-scoped and workspace-scoped. Do not turn one user’s transcript into shared organizational memory without explicit review and publication.
- Any later write capability must call an existing API/domain operation only after a human sees the proposed change, confirms it, passes current permission/revision checks and creates the ordinary audit record. Finance approval/payment and report submit/approve remain human-controlled.

## 8. Performance and user experience

### Avoid “load every table into context”

Schema discovery is a release-time/code-scan task. A question-time answer should fetch only its relevant records. For example, an invoice-number question should not calculate every well’s cost summary or build an Operations fleet dossier.

- Add a cheap rule/router stage for obvious intent and route context; use the model only when question decomposition or synthesis is actually needed.
- Retrieve a small relevant subset of tool descriptions and workflow knowledge (for example, 3–8 candidate tools), not every manifest entry.
- Add bounded aggregation and pagination inside each module tool. Batch operations and use existing summary services to avoid per-record N+1 calls.
- Record per-tool DB time, row count and query count. Review query plans and indexes against a synthetic/UAT copy before changing production indexes.
- Avoid holding a DB connection/transaction open while waiting on model inference. Collect and label evidence, release the database resources, then call the provider; include an `as_of` value so results remain interpretable.
- Cache only where freshness and authorization permit. Cache keys must include organization, module permissions, filters and relevant revision/freshness. Do not initially cache individual invoice or approval data across users.
- Set a response deadline and a deterministic fallback. If a model call times out or produces invalid output, keep the verified data answer rather than making the user repeat the lookup.

### UX changes

- Keep `/assistant` as the cross-application “Ask WellSenseIQ” entry point. Preserve `/operations/guide` as an Operations-specialist surface but send both through the same orchestrator and evidence format.
- Add contextual “Ask about this invoice/report/well” entry points that pass a record/scope identifier. The backend must still resolve and authorize that identifier; a frontend route is only a hint.
- Add module chips or source labels to answers, and show assumptions, filters, currency, status/freshness and missing permissions. Make it obvious which statements are verified facts and which are explanatory model text.
- Replace “Offline AI (Ollama)” wording with provider-neutral language such as “WellSenseIQ AI” or “Company AI”; show the configured model/provider status only when useful to the user.
- Defer streaming until internal-model latency is measured. First remove expensive unnecessary DB work and reduce prompt size; streaming cannot fix slow or incorrect data retrieval.

## 9. Delivery phases and exit criteria

Effort ranges are preliminary and must be refined after the internal model protocol and network path are confirmed.

### Phase 0 — Coverage and integration discovery (about 3–5 working days)

- Run/extend source graph, route inventory, ORM/migration inventory and AI-path map.
- Create the first module/table/workflow/capability coverage report.
- Review tenant scoping, field sensitivity and manual approvals for Invoice and Well Operations.
- Obtain the corporate model endpoint contract and confirm connectivity from the API host.

**Exit:** every known module/table has a preliminary covered/indirect/excluded classification; unresolved data/privacy questions are named; model protocol and owner are known.

### Phase 1 — Provider abstraction and safe tool foundation (about 1–2 weeks)

- Define provider-neutral configuration/status/error types and normalized message/output contracts.
- Wrap existing Ollama behavior as an adapter; implement the company protocol adapter or OpenAI-compatible adapter.
- Build the server-side tool registry, typed argument/output schemas, permission metadata, row/time limits, provenance format and read-only execution path.
- Add a manifest checker that reports new unmapped tables/routes, but never auto-exposes them.

**Exit:** provider swap does not change answer/data services; a test/stub model can request only approved tools; an unavailable model leaves deterministic answers intact.

### Phase 2 — Invoice Processing + Well Operations vertical slices (about 2–3 weeks)

- Implement invoice lookup/detail/aging/approval-queue tools and Ops summary/report/NPT/schedule tools.
- Connect curated workflow/reference retrieval and page-specific context.
- Add unified citations, filters and “verified answer” rendering to the existing Assistant/Operations Guide surfaces.
- Add audit and performance traces without prompt/body logging.

**Exit:** representative invoice and Operations questions return correct, permission-filtered evidence; draft/approved distinctions and currency rules are preserved; no write action can be triggered by a model.

### Phase 3 — Remaining module coverage (about 3–6 weeks, staged by module)

- Add tools for Master Data, AFE/SOW, Daily Cost, reconciliation, mud, fuel, LIH, NDT, cost intelligence, dashboards, reports and approved custom data.
- Add/maintain workflow manifests and evaluate cross-module joins.
- Mark sensitive/internal tables explicitly excluded.

**Exit:** the coverage report has no unclassified business tables/routes; each exposed module has a capability map, source paths and at least one representative evaluation question.

### Phase 4 — Quality, scale and controlled rollout (about 1–2 weeks, then continuous)

- Evaluate with a sanitized synthetic multi-tenant workspace and representative questions from real users, not production prompt dumps.
- Tune query limits, indexes and cache policy from measured timings. Add alerting for provider errors, timeouts, tool denials, context truncation and p95 latency.
- Pilot with a small set of read-only roles; compare answers with current module pages/reports; then enable by workspace/role.
- Revisit streaming, semantic embeddings and user-reviewed action proposals only when evidence shows they are needed.

**Exit:** coverage and security review signed off; model-failure fallback observed; quality and latency meet agreed internal thresholds; rollback/kill-switch documented.

## 10. Static scanning and evaluation toolkit

### Local code/security scanning to deploy for implementation

- Existing `.agent/tools/graphify.py`: import graph and hotspot inspection across Python and TS/TSX.
- Existing `backend/app/core/route_inventory.py`: authenticated route and capability inventory. Keep its warning that tenant/object authorization requires separate review.
- A new read-only AST/metadata coverage scanner: models + migrations + routes + capability declarations + AI manifest. Emit uncovered/changed items as a report.
- Semgrep local rules for FastAPI/SQLAlchemy: unscoped ORM reads in AI paths, arbitrary SQL/string interpolation, broad query results, accidental model calls in request handlers, secret exposure and missing evidence metadata.
- Existing Bandit baseline (documented in `docs/SECURITY_STATIC_ANALYSIS.md`) plus dependency vulnerability scanning for Python and frontend packages. Run these locally/review-by-review as appropriate; do not treat a clean static scan as proof of authorization correctness.
- Prompt/data-flow review: enumerate every path from user text, DB values, PDFs and model output to provider calls, logs and UI.

### Evaluation harness (not tied to a model vendor)

Maintain a versioned, sanitized set of questions and expected evidence for each module. Example cases:

- “Show overdue invoices for Vendor X, grouped by currency.”
- “What is the net payable and why is it different from the invoice total for IDVS Y?”
- “Summarize Well Z’s latest drilling reports and cite the report dates.”
- “Break down NPT by code for Well Z and show the total-hours denominator.”
- “Compare the current Operations timeline with submitted/approved progress.”
- “Compare invoice reconciliation with daily cost without mixing currencies or double-counting.”
- Same questions as a reader without the module capability, and with a different tenant’s record identifier.

Measure exact tool selection, deterministic-value correctness, source completeness, authorization refusal, refusal of unsupported/ambiguous requests, provider latency, DB time/query count, context size, timeout/fallback behavior and token use. The model can improve wording and tool selection, but changing provider/model must not alter deterministic values or access boundaries.

## 11. Acceptance criteria

1. Every ORM table, migration-added table, API module and major UI workflow is classified as tool-backed, indirect, documentation-only or excluded; no new table is silently exposed.
2. Invoice Processing and Well Operations are first-class query domains with useful record-level tools, not just prompt summaries.
3. All database evidence is scoped to the authenticated organization and checked against the caller’s module/stage permissions on every tool call.
4. The model cannot submit SQL, see database credentials, cross tenant boundaries, call an unregistered tool or mutate an application record.
5. Monetary values are deterministic, currency-separated and traceable to services/records. Draft/unverified/approved status is never obscured by paraphrase.
6. Every live data answer links to a source record/page and shows the applicable filters and freshness; unsupported or ambiguous questions are honestly refused/clarified.
7. A compatible company model can be selected without editing business logic; a different protocol requires only a provider adapter.
8. With the model disabled/unavailable, deterministic module tools continue to work and provide verified results or a clear, actionable limitation.
9. Performance is measured by data-tool latency, inference latency and end-to-end p50/p95; there are no unbounded full-table prompt loads.
10. No autonomous invoice approvals, payments, report submissions, edits or deletions are enabled in the read-only release.

## 12. Open decisions before production enablement

The provider and read-tool foundation can proceed without selecting a model vendor. Before connecting a company endpoint or beginning a production pilot, confirm:

1. The company model’s protocol, private endpoint, authentication/TLS, tool-call/JSON support, context length and retention guarantees.
2. Which user roles should be allowed to use global Assistant versus module-context Ask surfaces; module permissions remain decisive either way.
3. Whether invoice attachments should ever be included in AI answers. Recommendation: metadata-only initially; any later extraction/OCR flow requires a separate document-security and human-review plan.
4. Whether “agent” means read-only Q&A and workflow guidance in the first release. Recommendation: yes; keep write proposals out until the read/evidence layer is proven.
5. Which sanitized business scenarios and expected answers can be used to build the evaluation set.

## 13. Bottom line

WellSenseIQ already has strong foundations: tenant-scoped services, detailed RBAC, deterministic financial/operations calculations, curated application knowledge, an optional private-model transport and a schema-reflecting database browser. The right upgrade is to **connect these foundations through a governed module/tool catalogue** and give the company model a clear, secure protocol—not to expose every database table directly or retrain the model on the application.

That is what makes the AI genuinely useful across Invoice Processing, Well Operations and the rest of WellSenseIQ while keeping results accurate, auditable, private and portable across model providers.
