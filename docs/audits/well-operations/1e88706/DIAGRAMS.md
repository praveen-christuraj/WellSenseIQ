# Source and tool flows

Selected paths, not exhaustive state machines. See 02, 03, 05 and 07 for evidence.

## 1 Application

```mermaid
flowchart LR
App --> AuthProvider
App --> Layout
Layout --> OperationsDashboard
OperationsDashboard --> opsDashboard --> FastAPI --> SQLAlchemy --> SQLite
SQLAlchemy -. production .-> PostgreSQL
```

## 2 Dependencies

```mermaid
flowchart LR
OpsDailyReport --> Well
OpsDailyReport --> OpsPlanVersion
OpsActivityBlock --> Activity
OpsActivityBlock --> OpsDailyReport
OpsDailyReport --> OpsDocument
```

## 3 Routes

```mermaid
flowchart LR
Layout --> Reports["/operations/reports"] --> ReportPage --> OperationsReportDetail
Layout --> Plans["/operations/plans"] --> ProgrammePage
Layout --> Documents
Layout --> OperationsDashboard
```

## 4 Submit API

```mermaid
flowchart LR
OperationsReportDetail --> submitReport --> P["POST /api/v1/operations/reports/{report_id}/submit"] --> A["api.operations.submit_report"] --> B["reports.submit_report"] --> submit_refusals
```

## 5 Data

```mermaid
erDiagram
OpsPlanVersion ||--o{ OpsPlanItem : contains
OpsPlanVersion o|--o{ OpsDailyReport : anchors
OpsDocument o|--o{ OpsDailyReport : sources
OpsDailyReport ||--o{ OpsActivityBlock : records
OpsActivityBlock ||--o{ OpsActivityBlockCode : splits
```

## 6 Programme

```mermaid
flowchart LR
draft -->|activate| active -->|new activation| superseded
active -->|reopen| draft
superseded -->|reopen| draft
draft --> deleted -->|restore| draft
```

## 7 Daily report

```mermaid
flowchart LR
draft -->|submit| submitted -->|approve| approved
submitted -->|reject| rejected
submitted -->|reopen| draft
approved -->|reopen| draft
rejected -->|edit| save_report
```

## 8 Sources

```mermaid
flowchart LR
OpsDocument --> extract
extract --> parse_pdf --> OpsExtractionJob
extract --> daily_workbook --> OpsExtractionJob
OpsExtractionJob --> needs_review --> save_report -->|confirm_review| reviewed
```

## 9 Submission

```mermaid
sequenceDiagram
ReportDetail->>FastAPI: GET submit-readiness
FastAPI->>reports: submit_readiness
reports-->>ReportDetail: blockers via API
ReportDetail->>FastAPI: POST submit on clean report
FastAPI->>reports: submit_report
reports->>reports: submit_refusals
reports-->>FastAPI: refusal or persisted report
FastAPI-->>ReportDetail: status and response
```

## 10 Classification

```mermaid
flowchart LR
Activity --> classification --> mandatory_fields
OpsCodeCorrelation --> apply_to_block
OpsCodeLink --> apply_code_links_to_block
apply_to_block --> OpsActivityBlock
OpsActivityBlock --> submit_refusals
OpsSettings --> submit_refusals
```

## 11 Dashboard

```mermaid
flowchart LR
OpsDailyReport --> dashboard --> register_counts
dashboard --> verified{Submitted or approved} -->|yes| penetration --> compute_rop
OpsActivityBlock --> dashboard
verified -->|yes| logged_hours
```

## 12 Schedule

```mermaid
flowchart LR
OpsPlanItem --> effective_cum_days --> position
Well --> elapsed_from --> position
position --> ScheduleReading
OpsActivityBlockCode --> build_ledger --> Totals
```

## 13 Graphify

```mermaid
flowchart LR
HEAD --> map.sh --> snapshot --> G["graphify update ."] --> graph.json --> query --> source_check
HEAD --> graphify.py --> architecture.dot
```

## 14 Replay

```mermaid
flowchart LR
health.yaml --> replay.sh --> K["keploy test"] --> H["GET /api/health"] --> comparison
A["Approved synthetic runner only"] -. future .-> B["keploy record"] -. review before retention .-> fixtures
```
