# Product Owner Decisions

| ID | Related | Question and current behavior | Options and tradeoff | Recommendation | Status |
| --- | --- | --- | --- | --- | --- |
| D1 | WO-CALC-01 | How should mixed time be compared? Classification and allocation differ. | Two named measures retain nuance but require explanation. One combined bucket is simpler but loses detail. | Keep both with explicit denominators and a reconciliation bridge. | Open |
| D2 | WO-CALC-02 | Which date controls contractual progress? Code prefers milestone. | Milestone is traceable but can be missing. Printed DFS preserves field convention but can conflict. | Confirm milestone-first with explicit unknown and relative labels. Show DFS as a cross-check. | Open |
| D3 | WO-WF-01 | When is variance earned? Coded rows do not own a final verdict. | Close-only prevents duplicate credit. Provisional values assist planning but may be mistaken for realized results. | Publish separate provisional and realized totals. Require a signed-off multi-day example. | Open |
| D4 | WO-PERF-01 | What history must load interactively? The query accepts open ranges. | All history eases reconciliation but increases latency. Default windows reduce initial cost but need explicit expansion. | Agree representative volume and p95 before changing query behavior. | Open |

Decide D1–D3 with engineering and reporting owners before approving calculation or historical changes. D4 can follow measured workload sizing. No implementation authorized.
