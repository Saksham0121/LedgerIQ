# LedgerIQ

**Upload your general ledger and expense data. In a few minutes, see the duplicate payments, policy violations and misclassified spend you're losing money on, each explained in plain English.**

LedgerIQ runs 15 SQL rules, 5 statistical checks and an Isolation Forest over every transaction, ranks what they find by risk and dollar exposure, and groups it into cases a reviewer can work through. An LLM writes up the riskiest cases from computed facts only, and you can ask the ledger questions in plain English.

![A walk through the demo: sign in, overview, the top case, findings and evaluation](docs/images/demo.gif)

> **Live demo:** coming soon. A read-only demo account is shown on its sign-in page, and the data resets every night.

## What it finds

| Problem | How |
|---|---|
| Duplicate payments, exact and fuzzy (`INV-001` vs `INV001`) | SQL rules R1, R2 |
| Split purchases, invoices just under the approval limit | R5, R6 |
| Vendors sharing a bank account or address with an employee | R12 |
| Self-approved entries, big first payments to new vendors | R13, R14 |
| Duplicate or late expense claims, two hotels on one night, excess mileage, personal merchants, wrong expense account | R3, R4, R7, R8, R11, R15 |
| Weekend and out-of-hours postings, reversals with no original | R9, R10 |
| Amounts far above their peers, bursts of activity, unusual round amounts, Benford's law breaks, department spending jumps | Statistics (median and MAD, not mean and standard deviation) |
| Transactions unusual in ways no rule describes, with the top 3 reasons for each | Isolation Forest + SHAP |

Every finding keeps the evidence behind it: the rule or check that fired, the transactions on both sides of a match, and the money at risk. Reviewers confirm or dismiss cases, and each decision moves the weight of the checks behind it.

![The overview page: money at risk, cases to review and the top 5 cases](docs/images/overview.png)

## Does it work?

The demo company is a made-up business with 27,242 transactions and **285 anomalies planted on purpose**, so every check can be scored. Reviewers can only look at so much, so the question is how many of the top cases are real:

| Reviewing the | Real, weighted ranking | Real, every flag unranked | $ found, weighted |
|---|---|---|---|
| Top 50 | **100%** | 84% | $356.9k |
| Top 100 | **100%** | 56% | $436.6k |
| Top 200 | **79%** | 41% | $509.4k |

**On 667,584 real-shaped journal lines** ([VynFi 1M](https://huggingface.co/datasets/VynFi/vynfi-journal-entries-1m)), the whole analysis takes **14 seconds and peaks at 1.9 GB**. There the weighted ranking loses to a plain union of the checks (precision@100 of 0.38 against 0.82), because one rule (R10) fires on routine credits that ledger is full of. [docs/benchmarks.md](docs/benchmarks.md) has the numbers and what they point to.

The Evaluation page in the app shows these numbers live, per check, along with what reviewers' decisions have taught the weights.

## Architecture

```
                         ┌──────────────┐
          browser ──────►│    Nginx     │  /      → React app (static build)
                         │  :80 / :443  │  /api/* → api (FastAPI)
                         └──────┬───────┘
                                │
                         ┌──────▼──────┐
                         │    api      │  auth, upload, datasets, cases,
                         │  (uvicorn)  │  ask, rules, evaluation, export
                         └──┬───────┬──┘
               enqueue jobs │       │ read/write app data
                   ┌────────▼─┐   ┌─▼──────────┐
                   │  Redis   │   │ PostgreSQL │  users, datasets, jobs, findings, cases,
                   └────┬─────┘   └─▲──────────┘  feedback, rules, llm_cache, audit_log
                        │           │
               ┌────────▼───────────┴──┐
               │ worker / worker-llm   │  ingest → enrich → rules → statistics →
               │ (RQ)                  │  ML → consolidate → evaluate → LLM explain
               └────────┬──────────────┘
                        │
               ┌────────▼──────────────┐
               │  /data volume         │  uploads/, parquet/<dataset_id>/,
               │                       │  models/, exports/
               └───────────────────────┘
```

| Layer | Technology |
|---|---|
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Data | PostgreSQL 16 for app state; Polars, Parquet and in-memory DuckDB for transactions |
| Jobs | Redis + RQ, with a separate worker for LLM calls |
| Detection | SQL rules, NumPy statistics, scikit-learn Isolation Forest, SHAP, RapidFuzz |
| AI | Claude (Haiku for write-ups, Sonnet for question → SQL) or Gemini; sqlglot guards every generated query |
| Frontend | React 19, TypeScript, Vite, TanStack Query, Recharts, Tailwind CSS, shadcn/ui |
| Reports | xlsxwriter (Excel), fpdf2 (PDF) |
| Infra | Docker Compose, Nginx, Let's Encrypt, GitHub Actions (lint, tests and a Playwright smoke test on every push) |

## Design decisions

- **Transactions in Parquet, app state in Postgres.** A million ledger lines scan fast as columnar files; findings, cases, reviews and users are small relational data. Each dataset is one folder of Parquet files.
- **DuckDB runs in memory, one connection per job or request**, reading the Parquet files directly. There is no shared database file, so the API and the workers never fight over locks.
- **Median and MAD, not mean and standard deviation.** One huge outlier inflates the standard deviation and hides itself; the median absolute deviation doesn't move. Peers are compared with peers (the same account and vendor, or the same department and expense type).
- **A weighted ranking, not a union of flags.** Every check firing at once floods a reviewer. Risk = Σ(weight × score) × severity × log of the dollars at stake, so strong evidence about real money comes first, and reviewer decisions tune the weights.
- **The LLM explains; it never decides, and it never runs code.** The checks decide what is flagged. The model gets a fact sheet per case and writes structured JSON with innocent explanations next to the suspicious ones. In Ask it may only write one read-only SQL query, which sqlglot checks against the known tables and columns before it runs with a time limit and a row cap.
- **Names never leave.** Employee and vendor names and IDs become stable tokens before any LLM call and are swapped back for display. Answers are cached by a hash of the facts, so re-running an analysis costs nothing for cases that didn't change.

[docs/how-it-works.md](docs/how-it-works.md) covers the rest: file formats, the rule format, every detector, scoring, the AI layer and the API.

## Run it on your computer

Requires Docker with Compose.

```bash
cp .env.example .env   # then replace every CHANGE_ME
make up                # builds and starts everything, waits until healthy
make migrate seed      # creates the tables and the admin from ADMIN_EMAIL / ADMIN_PASSWORD
```

Open http://localhost and sign in. On the Datasets page, **Load demo data** and then **Run analysis** shows everything in about a minute. To try your own export, **Upload** a CSV or Excel file and check the suggested column mapping. API docs are at http://localhost/api/docs.

Plain-English write-ups and Ask need `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` in `.env`; everything else works without one. Gemini's free tier allows about 20 requests a day, and Google may use what you send it to improve its products, so use a paid key for any real data.

To skip the login on your own computer, set `AUTH_REQUIRED=false` and `HTTP_PORT=127.0.0.1:80` in `.env`. Never do that on a server.

## Put it on a server

`docker-compose.prod.yml` adds HTTPS with Let's Encrypt, memory and CPU limits for a 4 GB VM, nightly backups of the database and files, and keeps the login on whatever `.env` says. On the server:

```bash
make deploy   # pull, build images tagged with the release, migrate, restart
make tls      # once: get the certificate for DOMAIN
```

[docs/deploy.md](docs/deploy.md) walks through it from a fresh VM, including backups, restores and the public demo mode (a read-only account on the sign-in page and a nightly reset).

## Develop

```bash
make dev                      # postgres, redis, api and workers with hot reload (API on :8000)
cd frontend && npm install && npm run dev   # frontend on :5173, proxies /api to :8000
make test                     # backend lint + tests (separate test database), frontend lint + tests + build
cd frontend && npm run e2e    # Playwright smoke test against http://localhost
make migration m="add x"      # new migration after changing app/models.py
make help                     # every command
```

## Built with Claude Code

I built LedgerIQ in 15 days with Claude Code as a pair programmer, from [GL_Intelligence_Plan.md](GL_Intelligence_Plan.md) (the product plan) and [LedgerIQ_15_Day_Plan.md](LedgerIQ_15_Day_Plan.md) (the build schedule).

## Disclaimer

LedgerIQ is shown on synthetic data only. Everything it flags is a **potential anomaly** for a person to review, not a finding of fraud or wrongdoing. Most flags have innocent explanations, which is why each case lists some.

## Roadmap

- **Audit journal-entry testing:** debits equal credits per journal, rebuilding the trial balance, post-close entries, rarely used accounts, unusual account pairs, and a workpaper export.
- **Vendor master checks:** several vendors sharing a bank account, bank details changed just before a payment, dormant vendors paid again.
- **Connectors** for QuickBooks Online, Xero and NetSuite, and continuous monitoring with email or Slack alerts.
- **Teams:** user management, two-factor login and SSO, case assignment and comments, and deleting a dataset on request.
- **Receipts:** OCR and detection of AI-generated receipts.
- **Smarter ranking:** a supervised model trained on reviewer decisions, recovery tracking for confirmed duplicates, and a SOX evidence pack.
