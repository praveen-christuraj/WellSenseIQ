# HOLD

WellSenseIQ Stage 8 review of `7bb6d4650803fa8d0768fc822966c04d1e981051` on main. [Security workflow 53317572471](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53317572471), push attempt 1, failed. Local verification ran on Debian 13 x86_64 from 15:30 to 16:44 UTC on 2027-01-02. Main still matched at the final comparison. CI used the PostgreSQL-only security overlay. The owner has not selected a deployment profile.

**Three of four hosted jobs passed.** The same two container controls failed as in run 53303229657. Neither the documentation-only candidate delta nor passing functional tests resolve them. Of 18 [gates](GATES.csv), five passed, three failed and ten are blocked, including owner disposition.

| Batch | Result | Evidence and outstanding work |
|---|---|---|
| 8A | Partial | Same application as 1b0d57a. Six documentation changes. Base and overlay rendered. Select profile. |
| 8B | Partial | Hosted and local pytest both 776 passed, two skipped, zero failures or errors. Local 1,128 warnings in 4,256.63 seconds included deprecated APIs, index reflection and workbook validation. Review separately. All nine PostgreSQL 18.6 checks passed, including both skips. No change to 778 unique IDs. Operations 20/20, frontend security and build passed. Three pip audits, npm and both Bandit checks clean. Full-history hosted secret scan passed. Raw hosted artifacts inaccessible. |
| 8C | Partial | [IT register](IT-CHECKLIST.csv) covers 27 findings and 43 observations. Across both levels 24 PASS, one FAIL, 16 BLOCKED and 29 NOT_RUN for incomplete direct coverage. Route inventory unchanged at 849 including seven public. Retain live published edits and audience restrictions. |
| 8D | Failed | [Findings](FINDINGS.csv) retains 38 exact PostgreSQL matches, three unresolved groups totalling 30 more highs, and four earlier Debian comparison items. No exception granted. |
| 8E | Partial | Base 18.6 schema, privileges, archive, two-person application restore, separate database recovery, restart and precision checks passed. Complete historical reconciliation under the actual release images remains blocked. |
| 8F | Partial | [Cases](CASES.csv) separates primary, PostgreSQL and standalone tests from three supplemental probes and six outstanding acceptance scenarios. |
| 8G | Owner decision pending | [Evidence index](EVIDENCE.md) records job steps, image IDs, comparisons, hashes and retention. No Stage 9 authority. |

## Decisions before reconsideration

1. Platform and IT must review the Grype inventory. API 5, web 20 and PostgreSQL 43 high matches remain unchanged in count, with zero critical. PostgreSQL 18.6 has 38 matches listing 18.7 fixes. Keep 18.6 frozen. Review vendor applicability and a separately authorized remediation path. No residual risk has been accepted.
2. Both official Trivy feeds supplied data due January 1. Their diagnostic zeroes cannot establish safety. Wait for valid publication, restore package and scanner access, then run both scanners against the exact new images. Require fresh inventories and zero fixable high or critical matches from each.
3. CI owner should retrieve all four artifacts before expiry, beginning with those expiring January 16. Reconcile raw hashes, package aliases and image identities. QA, DBA and IT must complete the unresolved role, retention, browser, business, restore and audit checks. Require four green jobs on one unchanged SHA and documented decisions before staging review.
4. No newly confirmed application defect was isolated. The observed failures are release dependencies and evidence gaps. The scope excludes production, deployment, Android changes, external distribution, approval of risk and any move to Stage 9.
