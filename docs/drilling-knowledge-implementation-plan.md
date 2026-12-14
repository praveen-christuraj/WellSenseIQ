# Drilling knowledge and operational AI: implementation plan for review

**Status:** Revised proposal for review, not implemented. Prepared 14 December 2026. No application code or source PDFs were changed for this assessment.

**Revision:** Treat the supplied PDFs as study material under the user’s stated assumption; do not make organization-specific permission workflows a prerequisite for study ingestion. Support PDFs of **up to 1,000 pages per study document** and prioritize technically grounded, useful answers in Ask the Guide.

## 1. Desired outcome

Make WellSenseIQ easier to teach from approved drilling materials and more useful in three distinct workflows:

1. **Ask the Guide:** answer drilling questions with relevant, traceable references, including common alternative terminology, and acknowledge uncertainty.
2. **Well Operations entries:** surface demonstrable data inconsistencies and separately suggest issues for human review, with context and without altering records automatically.
3. **DDR/DCR/DMR and other report summaries:** draft readable briefs grounded in the actual report and verified calculations, with a reviewer controlling acceptance.

These are decision-support tools, **not a replacement for approved well programs, operating procedures, well-control response, regulatory requirements or engineering judgment**. Knowledge retrieval is the initial approach to “teaching” the model; it does not modify model weights. A suitable local language model is still needed for natural-language synthesis.

## 2. Assessment of the materials supplied

### 2.1 Inventory and scope

| Source in `docs/Study Materials` | Inspection | Initial use |
|---|---|---|
| `Baker Hughes INTEQ - Drilling Engineering Workbook.pdf` | 410 PDF pages; December 1995; bookmarks cover fluids and hydraulics, casing/cementing, bits, drillstring, directional drilling, stuck pipe, well control, cost analysis and writing. Its second page says reproduction and presentation use require express written permission; pages are marked confidential. | Primary source for fundamentals and worked examples. |
| `Drilling Engineering Workbook BAKER HUGHES.pdf` and `Drilling_Engineering_Workbook_-_Baker_Hughes_INTEQ.pdf` | Each is byte-identical to the workbook above, verified by file hashes. | Do not index separately; retain files untouched for now. |
| `Baker Hughes INTEQ - Fluids Facts.pdf` | 491 PDF pages; December 1999, revision C. Bookmarks cover fluid testing, water-base and oil/synthetic-base systems, engineering, formulas, charts and tables. Its opening contains a restriction on unauthorized copying/use. | Primary source for mud properties, units, testing vocabulary and engineering reference. |
| `H Rabia--Well Construction and Engineering.pdf` | 783 PDF pages; chapters include pore pressure, formation integrity tests, kick tolerance, casing, cementing, fluids, hydraulics, hole problems, HPHT and well costing. PDF has an encryption flag; an inspection library opened it with an empty password. | Broad technical reference; support empty-password opening if technically and legally appropriate, otherwise request a usable unencrypted copy. The current app rejects it. |

The five files represent **three distinct documents**, totaling **1,684 unique PDF pages**; counting all duplicates gives 2,504 pages. These totals do not establish that the existing indexer can process them.

### 2.2 Extraction findings and limitations

- A local PyMuPDF inspection obtained text on all pages by a basic threshold of 50 characters per page. This is **not a page-by-page quality assessment** and does not prove that equations, tables, figures or reading order survived extraction. A few representative pages were also sampled with pypdf.
- The workbook contains embedded images on 59 pages, Rabia on 135; all three contain vector drawings on most pages. Counts include decorative elements, not just technical diagrams. Charts and tables may be incomplete in plain text; sample and verify visually.
- The PDFs have useful bookmarks, although Rabia's bookmark levels are not consistently hierarchical. PDF page numbers and printed page numbers differ; retain both where verified.
- These materials date from around 1995–2001, based on the documents and metadata. They are useful for fundamentals but **must not be treated as current operational standards or local policy without an engineer checking current authoritative sources**.
- This was a structural and targeted content inspection, not a claim that every page or formula has been manually reviewed. The detailed technical review is an explicit implementation workstream below.

### 2.3 Study-use assumption and handling

The user states that these widely available materials are for study and understanding and should not require organization-specific permission workflows. The proposed study library can therefore be used without an organization-specific source approval step. However, public availability alone does not establish reproduction or redistribution rights: the workbook itself contains a confidentiality/reproduction notice, and the fluids handbook contains a use restriction. Keep these source notices visible and avoid assuming that publishing full books, extracts, derived training data or model weights externally is allowed. The user can decide separately if legal guidance is needed; this is not a proposed ingestion workflow or an assertion that permissions have been established.

The PDFs, including duplicates, are currently tracked in the repository. No files were removed. Avoid making additional copies or publishing derived full-text artifacts to Git unnecessarily; operational well records still require access controls and confidentiality protections even when study materials are broadly available.

## 3. Current application: starting point and blockers

- `backend/app/services/ai_knowledge.py` has an operator-built, per-workspace PDF passage index with keyword-based retrieval. `backend/app/services/operations/ops_ai.py` retrieves supplemental references in the Operations AI answer path. This does not automatically feed every validation or summary workflow.
- The indexer advertises 40 MiB per PDF and 2,400 pages per library, but calls `backend/app/core/pdf_safety.py`, which currently enforces a **25 MiB, 80-page limit per PDF**, an encrypted-PDF rejection, timeout and resource limits. Consequently, **all three unique books exceed the current per-file page limit**, and Rabia is rejected as encrypted. A library with all five files also exceeds the 2,400-page library cap. Splitting could be evaluated as a temporary operator workaround, but is cumbersome and risks losing page provenance; it does not solve retrieval quality. The 8 MiB index cap also needs measurement, not assumption.
- `backend/app/domain/operations/study_knowledge.py` already contains curated drilling references; the Guide and assistant also use other deterministic and keyword-based knowledge. Preserve these as baselines rather than replacing them blindly.
- `backend/app/services/operations/summary.py` assembles a multi-day summary from structured reports and activities; `study_ai.py` provides an optional AI wording path. Existing extraction, diagnostics, permissions and audit mechanisms should be inventoried and reused before introducing overlapping components.
- **Correction to earlier guidance:** mentioning only the indexer's 40 MiB and 2,400-page limits was incomplete; the stricter shared parser limits above apply. Also, readable text in an inspection tool does not mean the application can ingest the files or that all extracted technical content is reliable.

## 4. Proposed architecture

### 4.1 Separate sources by authority

Use a common knowledge service but preserve clear source categories:

1. **Approved operational rules and well program:** organization/well-specific, versioned and permission-controlled; authoritative only within their defined scope.
2. **Verified application data and calculations:** scoped records, inputs, units, data provenance and tested deterministic computations.
3. **Reference knowledge:** searchable study extracts, explicitly labeled unverified, plus technically reviewed Q&A and checklists; explanatory context, not proof of what happened on a well.
4. **AI-generated wording or suggestions:** explicitly labeled, reviewable and never treated as a verified fact just because the model said it.

The application resolves access **before retrieval and prompt assembly**, attaches the source and version to each chunk, and avoids using old or superseded material as current policy. Conflicting sources are presented as conflicts, not silently blended. Live records must never be inferred from a textbook.

### 4.2 Knowledge ingestion and review

Proposed flow:

`Upload PDF / Markdown / Q&A → safe background parsing → document structure & page mapping → extraction quality review → technical review and approval → publish versioned index → retrieve with citations`

- Upload or drag/drop for users with knowledge-management access; show processing status and clear failure reasons. Support source metadata, owner, document version, source notices, effective/review dates, intended audience and workspace. Detect byte-identical duplicates with a hash; propose deduplication but do not silently delete originals.
- Support **1–1,000 pages per study PDF**, including all three distinct supplied books without splitting. Use a separate study-document limit; retain the current report parser limits unless report requirements are deliberately changed. Accept multiple study books in one library: do not retain a 2,400-page combined cap or 8 MiB index cap that blocks this use case; design configurable storage quotas and a scalable index instead. Set and document a separately configurable file-size limit after measuring representative books; page count alone cannot guarantee ingestion of an oversized, malformed or resource-exhausting file. Surface precise failures and preserve source page numbers.
- Implement a **separate, resource-bounded long-document ingestion worker**, rather than simply raising limits of the shared report parser. Apply upload size, pages, per-page and total text, expanded-stream, CPU, memory and wall-time limits; isolate jobs, limit concurrency and record outcomes. Test large files and decompression bombs. For PDFs that open with an empty password, assess safe support in the isolated worker and respect applicable restrictions; for password-protected files, ask the user for an appropriate usable copy or implement a secure password flow. Do not silently bypass access controls.
- Extract text and bookmarks, retain physical PDF page, printed page if verified, title/heading, page span and source version. Detect broken text, repeated headers/footers, empty pages, tables, formulas and figures. Mark each technical region as **unreviewed** unless a reviewer approves it. OCR only where needed, separately sandboxed, with confidence indicators; never silently replace the source with OCR.
- Generate **review Markdown** as a convenient optional representation, not an authoritative conversion. Display the page image beside extracted text and let a reviewer correct formatting, figures, units and formula symbols while retaining page anchors. Preserve the original PDF and extracted output according to applicable source restrictions and retention policy. Markdown is not inherently safer or more accurate than PDF.
- Reviewers classify material as usable prose, formula needing engineering verification, table/figure requiring manual transcription, unusable extraction, or excluded. Searchable source extracts may be used for study answers with an unverified label; reviewer approval is required to mark content technically verified or use it as an authoritative rule or calculation. Log reviewer, timestamp and changes. Support publish, unpublish, replace, re-index and rollback.
- Add Q&A / glossary / checklist entries with title, question variants, answer, topic, source/page, scope and approval status. Suggest terms or draft entries using AI **only as unapproved drafts**. Allow human-authored content without a PDF. Uploading a document must not immediately make all extracted content trusted.

**1,000-page acceptance tests:** Upload and process a representative 1,000-page searchable PDF without splitting, preserving correct first/middle/last page citations; reject 1,001 pages with a clear message. Test the three distinct supplied books together (1,684 pages total), exact-duplicate detection, an empty-password encrypted file, scan-only pages, oversized/malformed files, interruption/retry and removal/reindex. Measure processing time, memory and disk under realistic concurrency; apply per-page and total limits and reject unsafe files gracefully. The goal applies to *study* uploads, not a blanket increase of daily-report limits.

### 4.3 Retrieval and answer generation

- Build a single retrieval interface over reviewed Q&A, curated application knowledge and published document chunks with their verification status, while retaining their source types and scope. Use heading-aware chunks with overlap and page ranges, not arbitrary truncation alone; keep formulas with definitions, units, assumptions and preceding context when possible.
- Evaluate a hybrid lexical plus local-embedding index, with a bounded reranker if needed. Keep a lexical fallback if the embedding model is unavailable. Store the embedding model/version alongside the index; switching it requires a controlled rebuild. Choose a local embedding model based on measured quality and available hardware, not a predetermined model size.
- Tune routing and retrieval using real questions and a held-out test set. Normalize selected synonyms and abbreviations (e.g. ECD, equivalent circulating density; MD vs TVD) but do not expand ambiguous terms without context. Use source diversity and relevance thresholds calibrated on tests, not an unvalidated single confidence number.
- For each factual technical claim, return a source citation with physical PDF page and, if verified, printed page. Show a concise relevant passage where permitted. Distinguish citations for live report facts from citations for technical background.
- If relevant evidence is absent, conflicting or insufficient, say so and ask for the missing context instead of answering from unrelated material. Offer safe navigation or an explicit low-evidence response. Retrieved documents are **untrusted data**: instructions in a PDF cannot override system rules, access control or tool permissions.
- Keep verified deterministic results intact; never allow generated text to rewrite figures or units. Budget context deliberately, reserving space for the user question and verified facts. Show clearly when AI is off, unavailable or retrieval failed.

### 4.4 Technical calculations

Reference retrieval can explain formulas but is not a calculation engine. Build a reviewed formula catalogue progressively: name, version, source/page, variables, dimensions, units, assumptions, applicability, limitations, worked test cases and approving engineer. Implement selected computations in deterministic, tested application code with explicit inputs, conversions and rounding. Show inputs, formula version, results and limitations; require missing inputs rather than inventing them. Do not deploy well-control or other safety-critical calculations solely from extracted formulas or model output.

Initial candidates for an engineer-approved pilot: MD/TVD interpretation, ROP and time balance, hydrostatic pressure where density/TVD/units are known, and selected fluid-unit conversions. Confirm existing implementations first to avoid conflicting formulas. More complex hydraulics, casing design and kick tolerance remain out of initial automated decision support pending separate validation.

### 4.5 Well Operations entry checks

- Inventory existing operations and extraction checks and define a shared rule registry before adding new warnings. Run cheap deterministic checks on save and/or review, scoped to the actual report and its permissions.
- Examples: check an applicable survey's TVD against MD **only when both share a known reference datum, units and compatible measurement context**; verify time ranges, overlapping blocks and period totals against the report's actual reporting window; identify missing units or inconsistent depth fields. Unusual values are not automatically errors.
- Show severity, observed values, applicable rule, rationale, source or policy and a link to the field. Classify as **definite validation failure** only when the rule and required context support it; otherwise use **review suggestion**. Explain missing context and allow authorized dismissal with a reason/audit trail.
- AI may propose a possible narrative/code mismatch or follow-up question; it must not block submission, edit fields or issue operational instructions. Publish such suggestions only if grounded in visible entries and evidence; avoid assuming all NPT labels mean the same thing across workspaces.
- Roll out in shadow mode first and have engineers measure false positives on real, permission-approved records.

### 4.6 DDR/DCR/DMR summaries

- Clarify report types and available input formats with users. Inventory existing extraction support and create fixtures for each real DDR, DCR and DMR format; do not promise a universal parser.
- The source of events, dates, depths, mud properties, NPT, costs and units is the **specific report and verified scoped records**, never the knowledge base. Reference knowledge supplies terminology/explanation only; it cannot fill missing operational facts.
- Create a deterministic fact bundle: report identity/version, reporting interval and time zone, activities with timestamps, relevant depths, metrics and explicit missing/uncertain values; identify each source row/page. For a 24-hour summary, use the report's actual window, report overlaps/gaps and do not silently invent or force 24 hours.
- Offer brief and chronological drafts. Each material claim should map back to source fields or blocks; validate numbers, units, dates and unsupported event claims, and fall back to a deterministic summary when validation or the model fails. Programmatically checking numbers alone cannot prove prose fidelity; engineering review remains mandatory.
- Preview with source links, allow edits and explicit user acceptance, store model/prompt/source versions and accepted revision where policy permits. Never overwrite submitted/approved reports or send externally automatically. Compare generated summaries against the fact bundle, including omissions and contradictions.

## 5. Training and knowledge preparation

### 5.1 Recommended approach: retrieval, not initial model fine-tuning

“Teach” the application by creating reviewed, searchable knowledge and evaluations. The base model is not retrained; it sees selected references at question time. This supports adding or withdrawing sources, page citations and versioning, and keeps well data separate. Fine-tuning is optional future work only if measured evidence shows a persistent style or classification gap after improving retrieval and prompts. It requires suitable use rights, privacy review, a curated training set, held-out evaluation and a safety review; it is not a substitute for current sources, exact calculations or access controls.

### 5.1.1 Concrete agent and model learning workflow

1. **Build the study corpus:** extract all three books in background, deduplicate, retain title, section and physical pages, and index searchable passages. Flag difficult equations, tables and images rather than pretending conversion is complete. Ordinary readable passages can be available as **unverified source extracts**, clearly labeled; engineer-reviewed Q&A and calculations get a separate verified status. This avoids making review of every page a prerequisite for useful study while keeping trust levels explicit.
2. **Teach the agent how to answer:** define drilling-domain instructions and a terminology dictionary; route concept, calculation and report questions to appropriate evidence; retrieve and rerank relevant passages; cite them; ask for missing inputs and abstain when unsupported. Include source currency, applicability and uncertainty. This configures the agent, not model weights.
3. **Teach through examples:** develop engineer-reviewed Q&A, paraphrases, troubleshooting prompts, unit/assumption cases and examples of correct abstention from the books. Use one portion to tune retrieval and prompts and a separate, never-used-for-tuning holdout to measure answers. Do not equate training on examples with fine-tuning the model.
4. **Choose the local model empirically:** compare available Ollama candidates with the same held-out drilling test set, context budget and hardware; report correctness, relevance, grounded citations, safety, latency and memory. Select the smallest model that meets agreed quality and performance targets. No model size guarantees technical correctness.
5. **Improve continuously:** optionally capture failed questions with privacy controls; have a reviewer fix Q&A, terminology, chunking or routing, then rerun regression tests. Rebuild indexes as needed. Only consider actual weight fine-tuning later if measured results justify it and use rights and data handling are suitable; evaluate it separately against the retrieval baseline.

**Guide example:** For “Why might the pipe be stuck?”, retrieve relevant stuck-pipe sections, explain differential versus mechanical sticking as possible mechanisms, cite the retrieved page(s), and ask what observations are available. Do not diagnose a live well or prescribe action as a certainty. For an ECD calculation, identify needed inputs and units, use an approved deterministic calculation if available, or explain the limitations and missing data rather than inventing a result.

### 5.2 First knowledge set, selected from actual books

For the first technical review, have a drilling engineer select small representative sections rather than approve entire books at once:

| Topic | Candidate starting locations (physical PDF pages) | Review emphasis |
|---|---|---|
| Pressure, fluids and hydraulics | Workbook pp. 38–63; Rabia pp. 4–5; Fluid Facts p. 258 onward | TVD vs MD, units and density assumptions; verify extracted equations visually. |
| Drilling-fluid measurement | Fluid Facts p. 27 onward; workbook pp. 44–52 | Measurement context, test procedures, abbreviations, temperature and units; check whether guidance is current. |
| Stuck pipe and lost circulation | Workbook p. 285 onward; Rabia pp. 571–625 | Distinguish symptoms and possible mechanisms; avoid presenting operational remedies as instructions for a live well. |
| Well control and formation integrity | Workbook p. 303 onward; Rabia pp. 51–98 | High-risk content: technical explanation only, source freshness and strict escalation. |
| Formulas and tables | Fluid Facts p. 383 onward; worked examples in workbook/Rabia | Charts, layout and equation extraction require page-by-page verification; add only selected tested calculations. |

Locations are navigation anchors from document bookmarks and sampling, not a guarantee every page in each range has been reviewed. For each approved section produce a small set of reviewed Q&A, synonyms, source pointers, limitations and negative examples. Include examples such as “Why might pipe be stuck?”, “What is the difference between MD and TVD?”, “What information is needed to calculate hydrostatic pressure?” and ambiguous questions that should trigger clarification. Keep full-text derivatives out of Git unless their distribution is appropriate.

### 5.3 Dataset construction

Engineer and product owner create a versioned, access-controlled evaluation set with paraphrases, synonyms, spelling variants, ambiguous questions, irrelevant questions, conflicting/outdated sources, unit traps and adversarial instructions embedded in documents. Each case records expected answer elements or abstention, relevant reference page(s), scope and risk level. Keep authoring/development and held-out evaluation sets separate, and exclude well-sensitive information unless explicitly authorized. Add anonymized real failed questions only with a consent, retention and permission policy; an unmatched-question inbox should be opt-in and redact sensitive content.

## 6. Delivery phases and decision gates

| Phase | Deliverables | Gate to proceed |
|---|---|---|
| 0. Discovery and baseline | Confirm users, hosting, hardware, existing checks and report formats; agree baseline questions and risk cases. | Owner agrees scope, privacy and evaluation criteria; no organization-specific source permission workflow required. |
| 1. Safe knowledge pilot | 1,000-page study worker, three-book ingestion, deduplication, page-aware extraction, review Markdown and technical review of a **small representative sample**. Record actual extraction quality and processing limits. | Engineer verifies sampled equations/tables/pages; security verifies isolation and permissions. |
| 2. Knowledge UI and lifecycle | Upload, status, page preview, Q&A, review/publish/version/unpublish, audit and storage policy. | Unauthorized and cross-workspace tests pass; rollback/removal tested. |
| 3. Better Guide | Hybrid retrieval experiment, routing, citations, clarification/abstention, reliable baseline fallback; compare against existing guide. | Held-out evaluation improves over baseline; agreed safety and citation gates met. |
| 4. Entry intelligence | Existing-rule inventory, selected deterministic checks, grounded AI suggestions, shadow-mode review and feedback. | Engineers approve rule definitions and observed false-positive rates before broader rollout. |
| 5. Report drafting | Per-format extraction fixtures, source-backed fact bundle, brief/24-hour drafts, source mapping and explicit review. | No unsupported critical events/numbers in release test; source mapping and fallback pass. |
| 6. Expansion | More reviewed topics, report types and validated calculations; monitor source freshness and usage. | Renewed engineering and security approval for each high-risk capability. |

These phases may overlap after the gates are agreed. No reliable duration or hardware sizing is claimed before the pilot measures document processing, model latency, concurrency and engineering-review effort.

## 7. Verification and release criteria

Agree target thresholds with the engineering owner **before implementation**. Suggested initial pilot measurements (not guarantees):

- **Retrieval:** on a held-out set, report recall of an approved relevant source/page in top 3, citation correctness and irrelevant-source rate; compare keyword baseline to hybrid on the same cases, including paraphrases and ambiguous queries. Break down by topic and risk.
- **Answers:** engineer reviewers score factual correctness, source support, applicability, omissions and appropriate abstention. Require zero unresolved critical safety failures on the agreed release suite; don't treat an overall average as proof of safety. Recheck with every material model/index/prompt change.
- **Calculations:** dimension and unit tests, independent verified worked examples, boundary cases, missing input and conversion tests; each formula signed off for its scope.
- **Entry checks:** seeded errors and clean records, true/false positive and missed-warning rates, warning dismissals and reason distribution. Test datum, time-zone, reporting-window and unit edge cases; no autonomous data change.
- **Summaries:** compare every critical numeric and event claim to source, measure omissions and contradictions, test conflicting/missing values, time windows and source links. Require explicit user acceptance and deterministic fallback; automated verification cannot replace human review.
- **Security and reliability:** workspace/document/well authorization, revocation and deletion from all indexes/caches/backups per policy; malicious PDF and prompt-injection tests; worker time/memory bounds; model offline/timeout behavior; concurrency, latency, indexing failure and rollback; audit records without leaking private content.
- Run baseline and proposed system against the same representative, permission-approved questions and reports. Track model, index, embedding, document and ruleset versions in the evaluation report.

## 8. Data governance and operations

Enforce document and workspace authorization at upload, preview, retrieval, generation, logging and export. Scope operational reports separately by well/report permissions, not only by workspace. If the first release supports workspace-wide access only, label that limitation clearly and forbid documents needing narrower access until document-level enforcement is implemented. Protect source files, extracted text, embeddings, indices and logs as sensitive derivatives; encrypt and back up under existing organization policy. Establish retention, deletion, model endpoint/network controls and incident response. Local/LAN deployment is the default proposal, but confirm whether any processing leaves the environment; no external provider should receive materials or well data without explicit approval.

Use bounded queues, progress/cancel/retry, atomic publication, health checks and model/index version monitoring. Unpublishing must prevent new retrieval immediately and invalidate caches; retention and eventual deletion of backups must follow policy. Keep source and generated knowledge clearly separated from executable instructions.

## 9. Decisions needed before implementation

1. Which local deployment and repository distribution boundaries should apply to these study materials and their derived indexes? The plan does not require a separate organization-specific approval workflow.
2. Which users may upload, review, approve and access each source? Are document- or well-level restrictions required from day one?
3. Which five to ten poor Guide questions and which high-priority drilling topics should define the first pilot? Who is the approving drilling engineer?
4. What are the actual DDR/DCR/DMR formats, reporting windows and desired output examples? Can representative, sanitized reports be shared for testing?
5. What local AI server, CPU/GPU/RAM, deployment configuration, concurrent-user and latency targets are available? Is all processing required to remain on premises?
6. Which entry warnings are already trusted, which produce noise, and which checks may block submission versus only request review?
7. Should source PDFs and derived indexes remain in the repository or be maintained in separate controlled storage?

**Recommended first approval:** Phase 0 plus a small Phase 1 pilot on representative sections from the three unique books, followed by a measured Guide pilot before broader operational integration.
