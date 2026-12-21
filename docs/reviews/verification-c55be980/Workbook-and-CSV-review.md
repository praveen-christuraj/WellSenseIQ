# Previous workbook and CSV inventory review

- Workbook SHA-256: `cf3d2140db334ebb5fd77934e54d24f7b14e4828ec8f450ba7f681d476e64366`
- Reader: openpyxl 3.1.5; formulas not evaluated; workbook read data-only.
- Worksheets: Read me, Requirements, IT controls, W cases, API register, Backend tests, Frontend calls, Operations, Drilling tests, Security tests

| Worksheet | Data rows | Columns | Cross-check |
|---|---:|---:|---|
| Read me | 8 | 3 | Summary.md / README.md |
| Requirements | 84 | 10 | requirements.csv: 84 IDs |
| IT controls | 27 | 13 | security.csv: 27 IDs |
| W cases | 18 | 8 | settings.csv: 18 IDs |
| API register | 832 | 14 | api-register.csv: 832 operations |
| Backend tests | 615 | 7 | backend-tests.csv: 615 nodes |
| Frontend calls | 850 | 5 | frontend-calls.csv: 850 sites |
| Operations | 15 | 5 | operations-checks.csv: 15 rows |
| Drilling tests | 17 | 4 | engineering-tests.csv: 17 rows |
| Security tests | 144 | 3 | security-tests.csv: 144 rows |

## CSV cross-checks

- `additional.csv`: 25 records; 5 columns; SHA-256 `034d3e9cd53e6628b4f51b64b02cf879f23e59a1e1348397f40afa9c996eba51`.
- `api-register.csv`: 832 records; 11 columns; SHA-256 `cb2c64f3410286ff60cc79b159761f6585dfc8013539bedfa6c10b7b471af550`.
- `backend-tests.csv`: 615 records; 4 columns; SHA-256 `b2cec92917bfdb952603b034b653cb72a3c9df5748e9da6051813e18ebba03d4`.
- `differences.csv`: 8 records; 5 columns; SHA-256 `027de07eb87a8f32873d339f7d38f6f5bcad68164538942a31f43f6c6f1022b1`.
- `engineering-tests.csv`: 17 records; 4 columns; SHA-256 `7c3c6da95d912baf3243f68e7ffa3b22120528c75bffc4ab90eb6cdddba610ca`.
- `frontend-calls.csv`: 850 records; 5 columns; SHA-256 `e7b1542a3560cdd6a245c33239114e51393dc9e9787b9ad519ea07647d3221eb`.
- `operations-checks.csv`: 15 records; 5 columns; SHA-256 `362f195477c7b2ec940a5254e00a4a642f5570e3a0b3e1bfc5935e8480a4e41a`.
- `replay.csv`: 1033 records; 5 columns; SHA-256 `8cfc1f740bcf186f44f76fd7a9d80c599cc936dc44b7d519f7dc4a0dd54bd1c8`.
- `requirements.csv`: 84 records; 7 columns; SHA-256 `25ccd7c7ecab6b25b7afb848067403c0345bfad131e4a596f039d8a179133d40`.
- `security-tests.csv`: 144 records; 3 columns; SHA-256 `59d3d16579cdb373a37607be6c9884e398c9a0c7e2347ab4947dd061b2e6020b`.
- `security.csv`: 27 records; 10 columns; SHA-256 `fbfe93a3e50eb963de972035d05f444e5f3b9a84b2a72c96e79636bd22803e76`.
- `settings.csv`: 18 records; 5 columns; SHA-256 `ab26af204bb7bb1477cbc6044647ac4bb557b3f2f142b9d5c5850f8143430170`.

## Workbook findings confirmed from row-level review

- Requirements sheet has exactly F01–F30, A01–A46 and G01–G08 once each; historical status distribution: 11 Blocked, 8 Pass, 46 Open, 19 In progress. All 84 next verdicts start Not run.
- IT controls sheet has WSIQ-01…WSIQ-27 once each; historical classifications distinguish 18 partial-coverage, 5 source-only, 2 review-test, 1 accepted exception and 1 cap discrepancy.
- W cases sheet contains W01–W18 once each; all fresh verdicts start Not run.
- API register: 295 GET, 389 POST, 32 PATCH, 68 DELETE, 48 PUT; 561 have historical 2xx evidence and 271 do not. Signed-out 401s are not counted as functional success.
- Backend nodes: 615 total, 485 pass, 130 fail; 103 of those failures were listed in the historical b937d91 failure set, 27 were not. This is the original recorded run, not a new run.
- Frontend call sites: 850; static match classes include 753 pattern, 74 dynamic/indirect, 9 parameter-match, 14 likely query suffix.
- Operations sheet: 10 passes and 5 failures, including identity loss, path-filter behavior and equal-MD survey station grouping.
- Drilling tests sheet separates original and diagnostic setup runs; it records 11/17 pass and 6/17 fail only after scratch lifecycle setup, not as a replacement for the unchanged suite.
- Security tests sheet: 144 cases, 143 pass and one audit-grant migration failure at SQLite downgrade before the intended grant assertion.
