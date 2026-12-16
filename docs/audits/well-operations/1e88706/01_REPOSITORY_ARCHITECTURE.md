# Repository Architecture

Branch work at 1e8870661919eb248e3265dd314789e1d030eff0, identical to origin/main. /workspace/WellSenseIQ, Debian 13 Linux x86_64, Bash. Clean starting tree. The base system offers Python 3.12.14 and Node 24.22.3. Onboarding installed the pinned 3.12.16 in .venv via uv and Node 22.23.4 under /workspace/wsnode, pip with hashes and npm ci. Docker server 29.9.2 responded. No psql on PATH. Development SQLite migrated to c9e4b2a17f83. Production uses separate Compose, PostgreSQL 18.6, migration and restricted API roles. No production services used.

## File map
| Root | Tracked paths |
| --- | --- |
| backend | 399 |
| frontend | 349 |
| docs | 181 |
| MODEL REPORTS | 45 |
| .agent | 43 |
| scripts | 6 |
| .github | 2 |
| .dockerignore | 1 |
| .env.example | 1 |
| .githooks | 1 |
| .gitignore | 1 |
| .node-version | 1 |
| .npmrc | 1 |
| .nvmrc | 1 |
| .python-version | 1 |
| AGENTS.md | 1 |
| Makefile | 1 |
| README.md | 1 |
| docker-compose.ai-knowledge.yml | 1 |
| docker-compose.ollama.yml | 1 |
| docker-compose.scale.yml | 1 |
| docker-compose.yml | 1 |
| render.yaml | 1 |

[Repository manifest](evidence/repository.csv) includes byte sizes and graph hits. The 1,041 paths include non-code examples, reports and prototypes. No private documents sent to tools outside the machine.

React 19 and MUI, AG Grid and ECharts sit behind App.tsx and Layout.tsx. main.tsx provides theme, auth and the data router for navigation blocking. frontend/src/lib/operations.ts wraps HTTP. backend/app/main.py mounts FastAPI. API modules call services with organization context. Domain functions do arithmetic. Pydantic shapes input/output and SQLAlchemy persists through Alembic. See [diagrams](DIAGRAMS.md).

Rig & Well owns scope and milestone inputs. Master Data supplies classification. Operations owns programme, report, source and survey records. Costing, AFE, reconciliation, invoices and business dashboards remain separate domains. Shared identity, audit, reference data and navigation mean a shared change still needs cross-module tests.

## Repository contract
Only root AGENTS.md discovered. README, .agent/README.md, project memory, design system, UI skill, Makefile, architecture.dot, graphify.py and docs/operations/daily-workflow.md guide the review. Preserve scoped access, audit history, normalized storage, Navy/White and dark themes, tokens, accessible notices, 20/50/100 lists, filters, export formats, unsaved changes and currency defaults. No rollback, memory rewrite, commit or migration authored. Make test and build correspond to pytest and tsc -b plus Vite. See 12 for outcomes.
