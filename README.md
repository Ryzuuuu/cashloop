<p align="center"><img src="docs/logo.svg" width="88" alt="Cashloop logo"></p>

<h1 align="center">Cashloop</h1>

<p align="center"><a href="https://github.com/Ryzuuuu/cashloop/actions/workflows/ci.yml"><img src="https://github.com/Ryzuuuu/cashloop/actions/workflows/ci.yml/badge.svg" alt="CI"></a></p>

<p align="center"><b><a href="https://cashloop-o2c.vercel.app">Live demo: cashloop-o2c.vercel.app</a></b> · <a href="https://cashloop-api.vercel.app/docs">API docs</a> · <a href="docs/BRD.md">Requirements</a> · <a href="docs/cashloop_o2c_analytics.xlsx">Excel workbook</a></p>

**Order-to-Cash process intelligence.** Cashloop reads the documents an ERP system produces across the
Order-to-Cash cycle (sales orders, deliveries, invoices, payments, returns), finds where they disagree,
shows how orders actually flow, and helps an analyst fix each break with an AI-assisted, human-approved
workflow.

![Overview](docs/screenshots/overview.png)

## Why

In Order-to-Cash, cash is lost in the gaps between documents: an invoice that bills more than was
shipped, a price keyed differently from the contract, an invoice posted twice, a return that never got
its credit memo. Each one shows up later as a short payment, a dispute or a higher DSO. Cashloop
catches them at the source and explains them.

## What it does

| Capability | How |
|---|---|
| **Controls** | 9 rules covering three-way match, price variance, duplicate billing, billing before goods issue, unbilled shipments, short payments, overdue receivables, credit limit breaches and returns without credit memos |
| **Process mining** | Rebuilds an event log from document timestamps, then finds process variants, conformance to the designed flow, the operational bottleneck and the slowest region |
| **KPIs** | DSO, order-to-cash cycle time, AR aging, on-time delivery, perfect order rate, invoice accuracy, credit utilisation |
| **AI triage** | A LangGraph workflow proposes a root cause, an action, an owner and a prevention step. A deterministic policy guard decides whether a human must approve |
| **Audit trail** | Every detection, triage and decision is recorded, append-only |
| **Requirements doc** | A business requirements document, with a mined as-is process map, generated from the live system |
| **Excel workbook** | [`docs/cashloop_o2c_analytics.xlsx`](docs/cashloop_o2c_analytics.xlsx): formula-driven DSO, AR aging, on-time delivery by region and exceptions by control, for all 600 orders |
| **Analyst documents** | A written [BRD](docs/BRD.md) with swimlane process flows, a 20-case [UAT script](docs/UAT.md) and an [SAP S/4HANA mapping](docs/ERP_MAPPING.md) |

![Exceptions workbench](docs/screenshots/exceptions.png)
![Process mining](docs/screenshots/process.png)

## Design decisions

- **The model suggests, code decides.** The LLM never executes anything. Any action that moves money or
  blocks a customer, anything at or above the approval threshold, and any low-confidence answer goes to
  a person. So does any action outside the playbook for that control. Tests prove the model cannot
  bypass this.
- **Every decision is accountable.** Approvals and dismissals record a named person; a dismissal needs a
  written reason. Detection re-runs are idempotent and resolved cases are never reopened.
- **Works without an API key.** With no Gemini key, an analyst playbook with the same contract is used,
  and the system falls back to it automatically if the model fails.
- **Money is exact.** Amounts are `Decimal`, never `float`. Property-based tests check that AR aging
  buckets always sum to open receivables.
- **Idempotent detection.** Re-running detection never duplicates cases, refreshes open ones, closes
  cases whose condition has cleared, and never reopens a case a person resolved.
- **Requirements are code.** Each rule is registered with the business requirement it enforces, so the
  generated document can never drift from what the system checks.

## Business analysis documents

| Document | What it covers |
|---|---|
| [Business requirements](docs/BRD.md) | Problem, objectives, scope, stakeholders, as-is swimlane and to-be workflow, 18 functional requirements, KPI definitions |
| [UAT script](docs/UAT.md) | 20 acceptance tests, each traced to a requirement and to the automated test that guards it |
| [ERP mapping](docs/ERP_MAPPING.md) | Each table mapped to SAP S/4HANA SD and Finance objects, and where each control would read |
| [Excel workbook](docs/cashloop_o2c_analytics.xlsx) | Formula-driven KPIs, AR aging, regional fulfillment and exceptions for all 600 orders |

## Architecture

```
frontend/  Next.js + Tailwind + Recharts      ──HTTP──▶  backend/  FastAPI + SQLAlchemy + LangGraph
  app/page.jsx          overview                            app/core.py       settings, db, money
  app/cases/page.jsx    exceptions + triage                 app/models.py     ERP documents + ledger view
  app/process/page.jsx  process mining                      app/seed.py       synthetic ERP data
  app/orders/page.jsx   document flow                       app/rules.py      control catalogue
  app/docs/page.jsx     requirements doc                    app/analytics.py  process mining, KPIs, BRD
                                                            app/agent.py      triage graph + reasoners
                                                            app/services.py   case workflow + audit
                                                            app/api.py        REST endpoints
                                                                 │
                                                        PostgreSQL (or SQLite locally)
```

## Run it

**With Docker** (Postgres, API and UI):

```bash
docker compose up --build
# UI  http://localhost:3000
# API http://localhost:8000/docs
```

**Locally:**

```bash
# API
cd backend
python -m venv .venv && .venv/Scripts/activate   # macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.api:app --reload

# UI (second terminal)
cd frontend
npm install
npm run dev
```

To use Gemini for triage, set `CASHLOOP_GEMINI_API_KEY`; without it the playbook reasoner runs.
The model defaults to `gemini-3.8-flash`; change it with `CASHLOOP_GEMINI_MODEL`. If Google reports it
overloaded, `gemini-3.5-flash-lite` answers instead (`CASHLOOP_GEMINI_FALLBACK_MODEL`).

## Deployment

The live demo runs on Vercel as two projects from this repository: `frontend/` (Next.js) and
`backend/` (FastAPI as a serverless function, entry point `backend/index.py`). Every push to `main`
redeploys both. Data lives in a Neon Postgres database, and the API functions run in the same
region (Singapore, the closest to India), so each request's queries stay local. The API seeds its
synthetic data on first start and reads `DATABASE_URL` as set by hosted Postgres providers.

## Tests

```bash
cd backend && pytest
```

76 tests: every control with hand-built scenarios, property-based invariants for money and aging
(Hypothesis), process-mining behaviour, the policy guard and fallback, and the full API workflow.
CI runs lint, tests, the frontend build and a Docker Compose smoke test on every push.

## Data

All data is synthetic and generated deterministically from a seed (`backend/app/seed.py`). It models
600 orders from 12 customers over six months, with realistic breaks planted at known rates and a
congested EMEA warehouse hub for process mining to discover.
