# WellSenseIQ verification handoff

The [audited application revision](https://github.com/praveen-christuraj/WellSenseIQ/tree/c64d530fffbf308f0201765d08ff391c876d472c) is the baseline for this review. The [original ZIP](WellSenseIQ-verification-c64d530.zip) contains the same 24 handoff files available individually here. Use one copy. Keep these records unchanged and store new evidence separately by commit.

## 1. Study the evidence before running tests

Read the [summary](Summary.md), then each domain report and its supporting records.

| Domain | Report and evidence |
|---|---|
| IT controls | [Security](security.md), [control mapping](security.csv), [test results](security-tests.csv) |
| Engineering | [PH, MH and ST](engineering.md), [diagnostic tests](engineering-tests.csv), [observations](engineering-observations.txt) |
| Operations | [Hours, history and surveys](operations.md), [checks](operations-checks.csv) |
| Commercial | [AFE, SOW and Daily Cost](cost.md) |
| Frontend | [Browser findings](frontend.md), [call sites](frontend-calls.csv), [settings results](settings.csv) |
| Database | [PostgreSQL 18.6](postgres.md) |
| Regression and API | [Backend tests](backend-tests.csv), [API register](api-register.csv), [first replay](replay.csv), [follow-up](additional.csv), [final differences](differences.csv) |

Review the [workbook](Verification.xlsx) and [requirements](requirements.csv). Separate history, observed failures, setup failures and pending evidence. The IT control mapping references the original IT workbook, which is outside this package.

## 2. Study the plan

Read the [settings reference](settings-reference.md) for W01–W18 and the earlier repository plans linked by path in [Verification-plan.md](Verification-plan.md). Read all six sections of that verification plan. The implementation instructions in historical documents provide context only. Summarize the baseline, changes since the baseline, remaining work, isolated fixtures and acceptance criteria before execution.

## 3. Verify and report

Follow the [agent instructions](Agent-prompt.md) and the verification plan. Use synthetic data and disposable environments. Do not change the application, tracked tests, production data, Compose or PostgreSQL version. Keep authenticated business results separate from signed-out responses. Deliver evidence, unresolved items, priorities and a release recommendation. Do not implement fixes or deploy during this audit.
