# LedgerIQ: 15-Day Build Schedule (Production Stack)

> **LedgerIQ** is an AI-powered GL and expense anomaly detection platform.
> This file splits the build into 15 days. It skips the Streamlit prototype and builds the **core detection platform directly on the production stack**: FastAPI + React + PostgreSQL + Redis/RQ + Docker Compose + Nginx.
> The reasoning behind each choice is in [GL_Intelligence_Plan.md](GL_Intelligence_Plan.md) (the main plan).

---

## How to Use This Schedule

- **This is a dense plan.** Expect 8–10 focused hours a day with AI help. If you fall behind, use the [trim list](#if-you-fall-behind) instead of skipping tests or security checks.
- **Every day has the same layout:** *Learn first* (about 1 hour) → *Build* → *Done when* (a check you can run) → *Commits*.
- **Commit as you work, 3–5 commits a day.** Each day lists 3–5 commits, each grouping a few related tasks. Make each commit when that group of work is actually finished, and write messages the way you'd naturally describe the change.
- **Build in order.** Each day depends on the ones before it.
- **Day 0 is today** (2026-11-30).

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend language | Python 3.12, managed with `uv` |
| API | **FastAPI**, Pydantic v2, pydantic-settings |
| App database | **PostgreSQL 16**, SQLAlchemy 2, Alembic (migrations), psycopg |
| Analytics | **Polars**, **DuckDB** (in-memory, querying Parquet), Parquet via pyarrow |
| Background jobs | **Redis + RQ** (worker container) |
| Detection | SQL rules, NumPy statistics, **scikit-learn** (Isolation Forest), **SHAP** |
| Data generation | Faker, NumPy |
| Matching | RapidFuzz |
| LLM | Anthropic SDK: **Claude Haiku 5.5** (`claude-haiku-5-5`) for explanations and categories; **Claude Sonnet 5.5** (`claude-sonnet-5-5`) for hypothesis → SQL |
| SQL safety | sqlglot |
| Auth | JWT (PyJWT), password hashing with pwdlib (argon2) |
| Reports | xlsxwriter (Excel), fpdf2 (PDF) |
| Frontend | **React 19 + TypeScript + Vite**, React Router, TanStack Query, TanStack Table, Recharts, Tailwind CSS, shadcn/ui |
| Infra | **Docker, Docker Compose, Nginx**, GitHub Actions (CI) |
| Tests | pytest + httpx (backend), Vitest (a few frontend tests), one Playwright smoke test |

---

## Architecture

```
                         ┌──────────────┐
          browser ──────►│    Nginx     │  /      → web (React static build)
                         │  :80 / :443  │  /api/* → api (FastAPI)
                         └──────┬───────┘
                 ┌──────────────┴───────────────┐
          ┌──────▼──────┐                ┌──────▼──────┐
          │    web      │                │    api      │  FastAPI: auth, upload,
          │ React (Vite)│                │  (uvicorn)  │  datasets, findings, cases,
          └─────────────┘                └──┬───────┬──┘  ask, rules, eval, export
                                            │       │
                              enqueue jobs  │       │  read/write app data
                                   ┌────────▼─┐   ┌─▼──────────┐
                                   │  Redis   │   │ PostgreSQL │ users, datasets, jobs,
                                   └────┬─────┘   └─▲──────────┘ findings, cases, feedback,
                                        │           │            rules, llm_cache, audit_log
                                   ┌────▼───────────┴──┐
                                   │   worker (RQ)     │ ingest → enrich → rules →
                                   │                   │ stats → ML → consolidate →
                                   └────────┬──────────┘ LLM explain
                                            │
                                   ┌────────▼──────────┐
                                   │  /data volume     │ uploads/, parquet/<dataset_id>/,
                                   │  (Parquet files)  │ models/, exports/
                                   └───────────────────┘
```

**Key design decisions:**

1. **Transactions live in Parquet; app state lives in Postgres.** Millions of GL rows stay in columnar files, which are fast to scan. Findings, cases, feedback and users are small relational data, so they go in Postgres.
2. **DuckDB runs in-memory** and reads the Parquet files directly, with a fresh connection per job or request. There is no shared `.duckdb` file, so the API and the worker never fight over file locks.
3. **One rule format.** Every detection rule is a `.sql` file with a YAML header. LLM-generated hypotheses are saved in exactly the same format.
4. **Heavy work never runs inside an API request.** Upload, analysis and LLM batches all run as RQ jobs. The frontend polls the job status.
5. **The LLM explains; it never decides.** Deterministic detectors decide what is flagged. The LLM only receives computed facts, with personal data masked.

---

## Overview

| Day | Theme | Main output |
|---|---|---|
| 1 | Infra skeleton | Docker Compose with Postgres, Redis, API, worker, web and Nginx all running |
| 2 | Backend foundation | DB models + migrations, JWT auth, canonical schema, policy config |
| 3 | Synthetic data generator | Fake company, 12 months of data, 15+ anomaly types, labels, messy samples |
| 4 | Ingestion pipeline | Upload API → mapping → cleaning job → Parquet + data-quality report |
| 5 | Enrichment + rule engine + R1–R5 | Clean merchants and categories; SQL rule runner; first 5 rules |
| 6 | Rules R6–R15 | All 15 rules with tests and a catch-rate report |
| 7 | Statistics + ML | 5 statistical detectors, feature builder, Isolation Forest + SHAP |
| 8 | Consolidation + evaluation + analysis job | Risk score, $ exposure, cases, precision@k, 1M-row benchmark |
| 9 | LLM layer, part 1 | Client, cache, PII masking, case explanations, category fallback |
| 10 | LLM layer, part 2 + API completion | NL → safe SQL, hypothesis suggestions, all read endpoints |
| 11 | Frontend foundation | React app shell, login, upload + mapping + job progress, data quality |
| 12 | Frontend: investigation | Overview dashboard, findings table, case detail |
| 13 | Frontend: workflow | Feedback, suppression, Ask page, evaluation, rules library |
| 14 | Export, audit log, hardening, CI | Excel/PDF export, audit log, security limits, GitHub Actions |
| 15 | Deploy + docs + demo | Live on a VM behind Nginx with HTTPS, README, demo GIF, `v1.0` |

---

## Day 0: Today (2026-11-30): Repo Setup

- [x] Create the GitHub repo **`LedgerIQ`** and push a first commit
- [ ] Add the plan file and a short README pitch
- [ ] Add `.gitignore` (Python, Node, `.env`, `data/`, `.venv/`, `node_modules/`, `dist/`, `*.parquet`)
- [ ] Add this schedule and push

**Commits:**
- `add project plan and short readme`
- `add gitignore for python, node and data files`
- `add 15 day build schedule`

---

## Day 1: Infra Skeleton

**Goal:** every service runs together with one command before any feature code exists.

**Learn first:** Dockerfiles (multi-stage builds), Docker Compose (services, volumes, healthchecks, `depends_on`), Nginx reverse-proxy basics, FastAPI "first steps"

**Build:**
- [ ] Repo layout:
  ```
  ledgeriq/
  ├── backend/
  │   ├── app/
  │   │   ├── main.py
  │   │   ├── api/            # routers
  │   │   ├── core/           # config, security, db session
  │   │   ├── models/         # SQLAlchemy models
  │   │   ├── schemas/        # Pydantic request/response models
  │   │   ├── services/       # ingest, enrich, detect, consolidate, evaluate, llm, export
  │   │   │   └── detect/rules/   # *.sql rule files
  │   │   ├── workers/        # RQ tasks
  │   │   └── data_gen/
  │   ├── alembic/
  │   ├── tests/
  │   ├── pyproject.toml
  │   └── Dockerfile
  ├── frontend/               # Vite + React + TS
  │   └── Dockerfile
  ├── infra/nginx/            # Dockerfile (builds frontend + serves it) and default.conf
  ├── config/                 # policy.yaml, weights.yaml, fx_rates.yaml, holidays.yaml
  ├── docker-compose.yml      # production-like stack
  ├── docker-compose.dev.yml  # dev overlay: hot reload, local ports
  ├── Makefile
  ├── .env.example
  └── docs/
  ```
- [ ] `backend`: `uv init`, FastAPI app with `GET /api/health` (checks Postgres and Redis)
- [ ] `frontend`: `npm create vite@latest` (React + TS), Tailwind, shadcn/ui init, a placeholder page that calls `/api/health`
- [ ] `docker-compose.yml` services: `postgres` (named volume, healthcheck), `redis`, `api`, `worker` (same image as `api`, runs the RQ worker), `web` (Nginx serving the built React app and routing `/api` → api). Add a shared `data` volume mounted into `api` and `worker`.
- [ ] `docker-compose.dev.yml` overlay: api and worker with hot reload, local ports for Postgres and Redis; the frontend runs on the host with `npm run dev`
- [ ] Small images: multi-stage builds, non-root users, a stripped virtualenv, read-only root filesystems, Postgres and Redis on an internal network
- [ ] `.env.example`: `POSTGRES_*`, `REDIS_URL`, `JWT_SECRET`, `ANTHROPIC_API_KEY`, `DATA_DIR=/data`, `MAX_UPLOAD_MB=200`
- [ ] `Makefile`: `make up`, `make down`, `make logs`, `make test`, `make migrate`, `make seed`
- [ ] A trivial RQ job (`ping`) enqueued from the API and picked up by the worker, to prove the queue works

**Done when:** `make up` → open `http://localhost` → the page shows "API: ok, DB: ok, Redis: ok", and the worker log shows the ping job ran.

**Commits:**
- `set up fastapi backend with a health check`
- `scaffold react frontend with vite, tailwind and shadcn`
- `dockerize the stack with slim multi-stage images`
- `add rq worker and a test job to check the queue`
- `update readme and schedule for the docker setup`

---

## Day 2: Backend Foundation

**Goal:** the database, auth and data model that every later day builds on.

**Learn first:**
- **Accounting basics:** double-entry, debits and credits, Chart of Accounts, journal entries vs posting lines, AP, T&E, cost centers, reversals (AccountingCoach.com)
- SQLAlchemy 2 (typed `Mapped[]` models), Alembic autogenerate, FastAPI dependencies, JWT basics

**Build:**
- [ ] `core/config.py`: pydantic-settings reading `.env`
- [ ] `core/db.py`: engine, session dependency
- [ ] **Postgres models + first Alembic migration:**
  - `users` (email, password_hash, role: admin/reviewer/viewer)
  - `datasets` (name, source files, row counts, parquet path, mapping JSON, status)
  - `jobs` (type: ingest/analyze/explain, dataset_id, status, progress %, error, timings)
  - `dq_reports` (dataset_id, report JSON)
  - `rules` (name, file path, severity, requires, enabled, is_custom, created_by)
  - `findings_raw` (dataset_id, txn_id, detector, detector_name, score, severity, exposure, details JSON)
  - `findings` (consolidated, per transaction) and `cases` (case_id, pattern, entity, risk_score, exposure, status)
  - `case_explanations`, `feedback`, `suppressions`, `detector_weights`, `eval_results`, `llm_cache`, `audit_log`
- [ ] **Auth:** `POST /api/auth/login` → JWT; `get_current_user` dependency; role check helper; seed an admin from env vars on first start (`make seed`)
- [ ] `app/services/schema.py`: the canonical schemas from main plan Section 6 as Polars schema dicts (`gl_lines`, `expenses`, `vendors`, `employees`, `coa`) + `REQUIRED_COLUMNS`
- [ ] `backend/config/policy.yaml` (inside the backend so it ships in the image): `approval_limit: 5000`, `hotel_nightly_cap: 250`, `mileage_daily_cap_km: 400`, `mileage_tolerance: 1.2`, `late_submit_days: 90`, `business_hours: [6, 22]`, `just_below_pct: 0.05`, `duplicate_window_days: 30`, `new_vendor_days: 30`, `prohibited_categories: [...]`
- [ ] pytest setup with a separate test database and an httpx `TestClient` fixture

**Done when:** `make migrate` creates all tables, login returns a token, a protected endpoint rejects requests without one, and `make test` passes.

**Commits:**
- `settings and db session setup`
- `postgres models and initial alembic migration`
- `jwt login and role based access`
- `canonical polars schemas and policy config`
- `pytest setup with test database`

---

## Day 3: Synthetic Data Generator

**Goal:** a believable fake company with known anomalies, so every detector can be measured.

**Learn first:** Polars (`with_columns`, `group_by`, joins), Faker, seeded `numpy.random.default_rng`, log-normal amounts

**Build:** `app/data_gen/` (run with `python -m app.data_gen --employees 50 --months 12 --seed 42`)
- [ ] **Reference data:**
  - [ ] COA of about 80 accounts, including the specific T&E accounts (`6100 Travel - General`, `6110 Airfare`, `6120 Lodging`, `6130 Car Rental`, `6140 Meals & Entertainment`, `6150 Mileage`, `6800 Bank Fees`), each with its expected merchant categories
  - [ ] 3 business units, 8 departments, cost centers
  - [ ] 50 employees (manager, address, hashed bank account), 200 vendors (address, hashed bank account, tax ID, created date)
  - [ ] About 150 merchants, with messy raw variants (`SQ *BLUE BOTTLE #123`, `PAYPAL *UBER`, `MARRIOTT NYC 0042`)
- [ ] **Normal data:** 12 months of GL lines (balanced per `journal_id`, month-end and quarter-end peaks) and expense claims (MCC, city, `receipt_present`)
- [ ] **Injected anomalies**, each recorded in `labels` as `(txn_id, anomaly_type, exposure_amount)`:
  - [ ] R1 exact duplicate payment · R2 fuzzy duplicate (`INV-001` vs `INV001`) · R3 duplicate claim
  - [ ] R4 two hotels same night · R5 split purchase · R6 just below the limit
  - [ ] R7 GL misclassification · R8 prohibited merchant · R9 weekend or late-night posting
  - [ ] R10 unmatched reversal · R11 excess mileage · R12 ghost vendor (shares an employee's address or bank)
  - [ ] R13 new vendor with a big first payment · R14 self-approval · R15 late submission
  - [ ] Statistical anomalies with no rule: peer-group extremes, frequency bursts, invented round amounts, a non-Benford vendor
- [ ] Total anomaly rate 0.5–2%
- [ ] **Messy samples**: `samples/messy_gl.csv` and `messy_expenses.xlsx` with renamed headers (`Posting Dt`, `Amt`), mixed date formats, `$1,234.50` strings, blank rows, exact duplicate rows
- [ ] Self-checks: journals balance; each anomaly type appears at least N times

**Done when:** one command writes the clean Parquet files, `labels.parquet` and the messy samples, and all self-checks pass.

**Commits:**
- `generate coa, org, employees and vendors`
- `generate 12 months of gl lines and expense claims`
- `inject rule based anomalies with labels`
- `inject statistical anomalies`
- `export messy csv/xlsx samples`

---

## Day 4: Ingestion Pipeline

**Goal:** any reasonable CSV or Excel export → clean canonical Parquet, as a background job.

**Learn first:** FastAPI file uploads (`UploadFile`, streaming to disk), RQ jobs and progress via `job.meta`, DuckDB reading Parquet

**Build:**
- [ ] `POST /api/datasets/upload`: multipart upload, **size limit and file-type check** (csv/xlsx only), streamed to `/data/uploads/<dataset_id>/`, creates a `datasets` row
- [ ] `services/ingest/load.py`: read CSV or XLSX into Polars (encoding, delimiter, sheet)
- [ ] `services/ingest/mapping.py`: **auto-suggest the column mapping** by fuzzy-matching headers to canonical names (RapidFuzz + synonym list) → `{source_col: canonical_col, confidence}`
- [ ] `GET /api/datasets/{id}/mapping-suggestion` and `POST /api/datasets/{id}/mapping` (the user confirms or edits it)
- [ ] `services/ingest/clean.py`:
  - [ ] Amount strings → numbers (`$`, `,`, parentheses for negatives)
  - [ ] Mixed date formats → date + a separate `posting_time`
  - [ ] Currency → base currency using `config/fx_rates.yaml`
  - [ ] Missing values: fill, flag or drop, logged per column
  - [ ] Exact duplicate rows are **kept and flagged** (they may be the anomaly)
  - [ ] Add `row_hash` and `source_file`
- [ ] RQ task `ingest_dataset(dataset_id)`: load → map → clean → write `/data/parquet/<dataset_id>/*.parquet`, with progress updates on the `jobs` row
- [ ] `services/ingest/quality.py`: **data-quality report** (row counts, nulls, unparseable dates, unmapped GL accounts, duplicates, negative amounts) saved to `dq_reports`
- [ ] `GET /api/jobs/{id}` (status, progress, error) and `GET /api/datasets/{id}/quality`
- [ ] `POST /api/datasets/demo`: loads the generated synthetic data without an upload
- [ ] Tests: the messy samples ingest to the canonical schema; an oversized or `.exe` upload is rejected

**Done when:** uploading the messy CSV through the API → job finishes → the Parquet output matches the canonical schema, and the quality report lists the planted problems.

**Commits:**
- `upload endpoint with size and type limits`
- `auto suggest column mapping`
- `clean amounts, dates, currency and missing values`
- `ingest job writes parquet and tracks progress`
- `data quality report + tests with the messy sample files`

---

## Day 5: Enrichment, Rule Engine and Rules R1–R5

**Goal:** clean merchant data, then the engine that runs every SQL rule.

**Learn first:** RapidFuzz `process.cdist` and `token_set_ratio`; MCC codes; SQL window functions (`LAG`, `ROW_NUMBER`, `PARTITION BY`) and self-joins in DuckDB

**Build:**
- [ ] `services/enrich.py` (runs at the end of the ingest job):
  - [ ] **Merchant normalization**: strip processor prefixes (`sq *`, `paypal *`, `tst*`), store numbers and city suffixes; cluster variants with RapidFuzz → `merchant_clean`
  - [ ] **Merchant category**: MCC → keyword dictionary → `unknown` (queued for the LLM fallback on Day 9)
  - [ ] Join COA (account name, type, expected categories), org hierarchy (BU, department, manager), vendor age at each transaction
  - [ ] Tests: 15 messy merchant strings → expected clean names and categories
- [ ] **Rule engine** `services/detect/rules_engine.py`:
  - [ ] Rule file = `rules/<name>.sql` with a comment header: `name`, `description`, `severity`, `requires`, `exposure_expr`
  - [ ] Loader syncs rule files into the `rules` table
  - [ ] Checks `requires` against the dataset columns; a rule with missing columns is skipped and the reason is logged
  - [ ] Runs on an in-memory DuckDB connection with the dataset's Parquet files registered as views; policy values are passed as **parameters**, never string-formatted
  - [ ] Writes `findings_raw` rows, and logs time and hit count per rule
- [ ] Rules, each with a pytest on a tiny hand-made fixture:
  - [ ] R1 Duplicate payment, exact
  - [ ] R2 Duplicate payment, fuzzy (normalized invoice # + fuzzy vendor + same amount ± 30 days)
  - [ ] R3 Duplicate expense claim
  - [ ] R4 Two hotels, same night
  - [ ] R5 Split purchase below the approval limit

**Done when:** at least 95% of merchants map correctly, and R1–R5 each catch more than 90% of their injected labels.

**Commits:**
- `merchant normalization and category mapping`
- `enrich with coa, org hierarchy and vendor age`
- `sql rule engine with yaml headers and column checks`
- `duplicate payment rules exact and fuzzy`
- `duplicate claim, double hotel and split purchase rules`

---

## Day 6: Rules R6–R15

**Goal:** the full catalogue of 15 rules.

**Learn first:** anti-joins (`NOT EXISTS`) for unmatched reversals; DuckDB date functions (`dayofweek`, `hour`, `date_diff`)

**Build:** each with a test:
- [ ] R6 Just below the approval limit (within 5%)
- [ ] R7 GL misclassification (merchant category not in the account's expected categories)
- [ ] R8 Personal or prohibited merchant
- [ ] R9 Weekend, holiday (`config/holidays.yaml`) or off-hours posting
- [ ] R10 Negative entry with no matching reversal within N days
- [ ] R11 Mileage over the cap or tolerance
- [ ] R12 Vendor matches an employee (address or bank hash)
- [ ] R13 New vendor with a large first payment (> vendor-population P95)
- [ ] R14 Self-approval (`created_by == approved_by`)
- [ ] R15 Expense submitted more than 90 days late
- [ ] `services/detect/rule_report.py`: per-rule catch rate against the labels

**Done when:** all 15 rule tests pass, and the report shows more than 90% catch on rule-type labels.

**Commits:**
- `just below limit and gl misclassification rules`
- `prohibited merchant and posting time rules`
- `unmatched reversal and mileage rules`
- `ghost vendor, new vendor and self approval rules`
- `late submission rule and catch rate report`

---

## Day 7: Statistical Detectors and ML

**Goal:** catch the anomalies no fixed rule describes, with a reason attached to each.

**Learn first:** median and MAD vs mean and std; Benford's Law with the MAD conformity test; scikit-learn `IsolationForest`; SHAP `TreeExplainer`

**Build:**
- [ ] `services/detect/stats.py`, each producing a 0–1 score in `findings_raw`:
  - [ ] **Robust z-score** = (x − median) / (1.4826 × MAD) per peer group (gl_account + vendor; department + expense_type). Handle MAD = 0 and groups smaller than 5.
  - [ ] **Frequency spike** per employee and vendor vs its rolling median
  - [ ] **Round numbers**, flagged only where unusual for that entity
  - [ ] **Benford** first digit per vendor and employee, only when n ≥ 100, low weight
  - [ ] **Department spend drift**, month vs its own history
  - [ ] Edge-case tests: MAD = 0, a one-row group, a perfect Benford sample → no flag
- [ ] `services/features.py` (Polars), one row per transaction: `log_amount`, peer z, ratio to the user's median, `hour`, `weekday`, `day_of_month`, `days_to_month_end`, `is_weekend`, `vendor_age_days`, counts in the last 7 and 30 days, `gl_category_mismatch`, `is_round`, `receipt_present`, frequency-encoded department, GL and category
- [ ] `services/detect/ml.py`:
  - [ ] Seeded Isolation Forest → score normalized to 0–1 → top X% to `findings_raw`
  - [ ] **SHAP top-3 features** per flagged row, turned into readable reasons ("amount 6.2× this employee's typical") in `details`
  - [ ] Model + feature list saved to `/data/models/<dataset_id>/` with `joblib`
- [ ] Test: the features contain no nulls, and the same seed gives the same results

**Done when:** each statistical detector finds its injected anomalies, and Isolation Forest flags rows with readable SHAP reasons.

**Commits:**
- `robust z-score per peer group with median/MAD`
- `frequency, round number, benford and drift detectors`
- `transaction feature builder`
- `isolation forest with shap reasons`

---

## Day 8: Consolidation, Evaluation and the Analysis Job

**Goal:** many detector outputs → one ranked list of cases, run as a single job, with proof that it works.

**Learn first:** precision@k, recall at a review budget (main plan Section 9.1)

**Build:**
- [ ] `services/consolidate.py`:
  - [ ] Merge `findings_raw` per `txn_id` into `findings`, keeping every detector as a badge
  - [ ] **Risk score** = Σ(weight × score) × severity multiplier × log10($ + 10), with weights from `detector_weights` (seeded from `config/weights.yaml`)
  - [ ] **$ exposure** per finding (duplicate amount, over-cap amount, misclassified amount, full amount for prohibited spend)
  - [ ] **Cases**: same entity + same pattern + same week → one case; case score = max + a bonus for each extra finding
  - [ ] Apply `suppressions`
- [ ] `services/evaluate.py`: per detector and combined, precision@k (50/100/200), recall at a 2% budget, "$ found in top-k", and **weighted vs plain-union** comparison → `eval_results`. It runs only when labels exist, i.e. on synthetic data.
- [ ] RQ task `analyze_dataset(dataset_id)`: rules → stats → ML → consolidate → evaluate, with progress at each step
- [ ] `POST /api/datasets/{id}/analyze` → returns a job id
- [ ] **Scale test**: map the 1M version of **VynFi Journal Entries** and run the job. Record the time and peak memory in `docs/benchmarks.md`.

**Done when:** one API call runs the full analysis, the cases table is filled, the evaluation shows weighted ranking beating the union, and the 1M-row run finishes.

**Commits:**
- `consolidate findings with weighted risk score`
- `dollar exposure and case grouping`
- `evaluation with precision@k and union comparison`
- `analysis job and analyze endpoint`
- `benchmark on 1M rows`

---

## Day 9: LLM Layer, Part 1: Explanations

**Goal:** every case gets a plain-English explanation, safely and cheaply.

**Learn first:** Claude API Python SDK, **structured outputs and tool use** with a JSON schema, token costs

**Build:** `services/llm/`
- [ ] `client.py`: wrapper with model names from settings, retries, a time-out and a token-usage log
- [ ] `cache.py`: sha256(prompt template version + input facts) → response, in the Postgres `llm_cache` table
- [ ] `pii.py`: employee and vendor names → stable IDs (`EMP_014`, `VEN_102`) before sending; swapped back for display
- [ ] `explain.py`:
  - [ ] **Facts only** per case (badges, key fields, SHAP reasons, policy values, peer stats). Never the raw dataset.
  - [ ] JSON output: `{title, explanation, why_flagged[], possible_innocent_reasons[], suggested_next_step, confidence}`
  - [ ] Batch similar cases into one call; the prompt allows only the given facts and words like "potential anomaly", never "fraud"
  - [ ] Results stored in `case_explanations`
- [ ] RQ task `explain_cases(dataset_id, top_n=50)`, chained after the analysis job
- [ ] **Merchant category fallback**: `unknown` merchants → batched LLM call → cached → enrichment re-applied
- [ ] If there is no API key, the step is skipped with a clear status message instead of failing the job
- [ ] Tests (LLM calls mocked): a cache hit on repeat, **no real names in the outgoing payload**, the JSON validates against the schema

**Done when:** the top 50 cases have explanations, a second run makes zero API calls, and the PII test passes.

**Commits:**
- `llm client with retries and usage logging`
- `postgres backed llm cache`
- `pii masking for llm payloads`
- `structured case explanations job`
- `llm fallback for unknown merchant categories`

---

## Day 10: LLM Layer, Part 2 and API Completion

**Goal:** turn English questions into safe SQL, and finish every endpoint the frontend needs.

**Learn first:** `sqlglot` parsing and AST walking; FastAPI pagination and filtering patterns

**Build:**
- [ ] `services/llm/nl_to_sql.py`:
  - [ ] Context: table schemas, 3 sample values per column, policy values, 2–3 existing rules as examples
  - [ ] Output: SQL **with the standard rule header**
  - [ ] **Validation**: exactly one `SELECT`; allow-listed tables and columns only; reject `COPY`, `ATTACH`, `INSTALL`, `LOAD`, `PRAGMA`, `SET`, file and URL functions (`read_csv`, `read_parquet`, `glob`, httpfs); add a `LIMIT` automatically
  - [ ] Execute in a fresh in-memory DuckDB with only that dataset's views, `enable_external_access = false`, and a time-out
  - [ ] One automatic fix attempt on error; always return the SQL with the results
- [ ] `services/llm/hypotheses.py`: 5 suggested hypotheses from the schema + existing rule names
- [ ] **Save as rule**: writes `rules/custom/<name>.sql` + a `rules` row (`is_custom=true`)
- [ ] **Endpoints** (all JWT-protected, paginated where it makes sense):
  - `POST /api/ask`, `GET /api/ask/suggestions`, `POST /api/rules/custom`
  - `GET /api/datasets`, `GET /api/datasets/{id}/overview` (KPIs, $ at risk by department and detector, monthly trend)
  - `GET /api/cases` (filters: severity, detector, department, employee, $ range, status; sorting)
  - `GET /api/cases/{id}` (transactions, matched transactions, explanation, SHAP reasons)
  - `GET /api/rules`, `PATCH /api/rules/{id}` (enable or disable), `GET /api/eval/{dataset_id}`
- [ ] Safety tests: `DROP`, `COPY TO`, `ATTACH`, multiple statements, `read_csv('/etc/passwd')` and a URL read are all rejected
- [ ] Accuracy test: "employees with two hotels on the same night" returns the injected R4 cases (LLM mocked with a recorded response; plus one optional live test)

**Done when:** all endpoints return correct data in the auto-generated `/docs` page, and every safety test passes.

**Commits:**
- `natural language to sql with schema context`
- `sqlglot allow list validation and sandboxed execution`
- `save hypothesis as custom rule and suggestions`
- `overview, cases, rules and eval endpoints for the frontend`
- `safety tests for generated sql`

---

## Day 11: Frontend Foundation

**Goal:** log in, upload a file, map the columns, watch the job and see the data quality.

**Learn first:** React Router, TanStack Query (queries, mutations, polling with `refetchInterval`), shadcn/ui components, TypeScript types from an OpenAPI spec (`openapi-typescript`)

**Build:**
- [ ] Generate API types from FastAPI's `/openapi.json` (`npm run gen:api`)
- [ ] `src/api/client.ts`: fetch wrapper that adds the JWT and sends the user to login on a 401
- [ ] App shell: sidebar (**LedgerIQ** logo, Overview, Findings, Ask, Rules, Evaluation, Datasets), dataset picker in the header, light and dark theme
- [ ] **Login page**
- [ ] **Datasets page**: list, "Upload" and "Load demo data" buttons
- [ ] **Upload flow**: drag-and-drop → mapping screen (each source column with a dropdown of canonical columns, pre-filled with the suggestion and showing its confidence) → confirm → **job progress bar** (polling `/api/jobs/{id}`)
- [ ] **Data Quality page**: metric cards + table of issues
- [ ] "Run analysis" button → analysis job progress → redirect to Overview when done
- [ ] Loading, empty and error states on every page

**Done when:** in the browser: log in → Load demo data → Run analysis → the progress bar reaches 100%.

**Commits:**
- `typed api client generated from openapi`
- `app shell, routing and login`
- `datasets page with upload and demo data`
- `column mapping screen and job progress`
- `data quality page`

---

## Day 12: Frontend: Investigation

**Goal:** a non-technical person finds the top 3 problems in under 2 minutes.

**Learn first:** TanStack Table (server-side pagination, sorting, filters), Recharts (bar, line, horizontal bar)

**Build:**
- [ ] **Overview page**: KPI cards (total spend, # cases, **$ at risk**, % of spend flagged); $ at risk by department and by detector; monthly trend; top 5 cases list
- [ ] **Findings page**: server-paginated cases table: risk score, title, entity, pattern, **$ exposure**, detector badges, status. Filters for severity, detector, department, employee, $ range and status. Filters are kept in the URL so views can be shared.
- [ ] **Case detail page**:
  - [ ] Header: title, risk score, $ exposure, status
  - [ ] LLM explanation: why flagged, possible innocent reasons, suggested next step
  - [ ] SHAP reasons as a horizontal bar chart
  - [ ] Transactions table + **matched transactions** side by side (e.g. both halves of a duplicate)
- [ ] A Vitest test for the filter-to-URL logic

**Done when:** from Overview you can click the top case and understand it without reading any code.

**Commits:**
- `overview dashboard with kpis and charts`
- `findings table with server side filters`
- `case detail with explanation and shap chart`
- `matched transactions view`

---

## Day 13: Frontend: Review Workflow

**Goal:** finish the auditor workflow: decide, ask and tune.

**Build:**
- [ ] **Backend:** `POST /api/cases/{id}/feedback` (Confirm / Dismiss / Needs info + comment), `POST /api/suppressions`, `GET /api/suppressions`
- [ ] **Weight learning**: on re-analysis, adjust each detector's weight from its Confirm vs Dismiss rate, bounded so one decision can't zero a detector
- [ ] **Case detail:** feedback buttons + comment box; "Don't flag this again for this vendor/employee + pattern" → suppression
- [ ] **Ask page:** text box → shows the generated SQL (read-only code block) → results table → "Save as rule". The 5 suggested hypotheses appear as one-click chips.
- [ ] **Rules page:** every rule (built-in and custom) with description, severity, required columns, last hit count and an on/off toggle
- [ ] **Evaluation page:** precision@k per detector (chart + table), weighted vs union comparison, 1M-row benchmark numbers
- [ ] Role check: viewers can't give feedback or change rules (enforced in the backend, buttons hidden in the UI)

**Done when:** confirming and dismissing cases changes the detector weights on re-run; a saved hypothesis shows up on the Rules page and runs in the next analysis.

**Commits:**
- `case feedback and suppression endpoints`
- `adjust detector weights from feedback`
- `feedback and suppression ui on case detail`
- `ask page with sql preview and save as rule`
- `rules library and evaluation pages`

---

## Day 14: Export, Audit Log, Hardening and CI

**Goal:** make it safe and shareable enough to show a real company.

**Learn first:** fpdf2 basics; GitHub Actions with service containers (Postgres)

**Build:**
- [ ] **Export** (RQ job → file in `/data/exports/` → download endpoint):
  - [ ] Excel: Summary, Cases and Transactions sheets
  - [ ] PDF: title page, KPIs, top 20 cases with explanations, method notes, and the disclaimer ("potential anomalies requiring business validation")
  - [ ] "Export" button on Overview and Findings
- [ ] **Audit log**: middleware or service writes `audit_log` rows for login, upload, analysis run, feedback, suppression, rule change, export and Ask query
- [ ] **Hardening:**
  - [ ] Upload limits enforced in both Nginx (`client_max_body_size`) and FastAPI
  - [ ] CORS restricted to the app's own origin
  - [ ] Rate limit on login and `/api/ask` (simple Redis counter)
  - [ ] Consistent error responses; no stack traces sent to the client
  - [ ] Secrets only from env; startup fails if `JWT_SECRET` is the default
  - [ ] Dataset access checked on every endpoint
- [ ] **CI** `.github/workflows/ci.yml`: backend lint (ruff) + pytest against a Postgres service; frontend typecheck, lint, Vitest and build; Docker images build
- [ ] **Playwright smoke test**: login → demo data → analyze → open the top case

**Done when:** CI is green, both exports open correctly, and every action you take appears in the audit log.

**Commits:**
- `excel and pdf export jobs`
- `audit log for user actions`
- `upload limits, cors, rate limiting and error handling`
- `github actions ci for backend and frontend`
- `playwright smoke test`

---

## Day 15: Deploy, Docs and Demo

**Goal:** a live link anyone can try, and a README that explains it in 1 minute.

**Learn first:** a production Nginx config with TLS (certbot / Let's Encrypt), Compose in production (resource limits, backups)

**Build:**
- [ ] Production settings on top of `docker-compose.yml` (already production-like from Day 1): resource limits, image tags per release, backups for the Postgres and data volumes
- [ ] Deploy to a small cloud VM: Docker + Compose, HTTPS with Let's Encrypt, `make deploy` script
- [ ] **Demo mode**: synthetic data only, a read-only demo account (credentials set in the server's env, shared only on the login page), nightly reset
- [ ] Run the main plan's demo script (Section 13.1) 3 times on the live site and fix everything that breaks
- [ ] **README.md**, written in your own words:
  - [ ] Pitch (main plan Section 12.1), screenshot + **demo GIF**
  - [ ] Architecture diagram (from this file) and stack table
  - [ ] Detection catalogue summary
  - [ ] **Evaluation results** (precision@k, weighted vs union, 1M-row benchmark)
  - [ ] Design decisions: Parquet + Postgres split, in-memory DuckDB, MAD vs z-score, weighted vs union, SQL-only LLM output, PII masking
  - [ ] Local setup: `cp .env.example .env` → `make up` → `make migrate seed` → open `http://localhost`
  - [ ] "Built with Claude Code as a pair programmer"
  - [ ] Disclaimer: synthetic data only; findings are potential anomalies, not fraud determinations
  - [ ] Roadmap (see [Not in these 15 days](#not-in-these-15-days))
- [ ] Final `make test` + CI green; tag **`v1.0`**

**Done when:** a friend opens the live link, logs in with the demo account, and understands the top finding without help.

**Commits:**
- `production compose and nginx tls config`
- `deploy script and demo mode`
- `fixes from end to end demo run`
- `readme with architecture, eval results and demo gif`

---

## Coverage Check: Every Item → Day

| Item | Day |
|---|---|
| Docker Compose: Postgres, Redis, API, worker, web, Nginx | 1 |
| DB models, migrations, JWT auth, roles | 2 |
| Canonical schema, policy config | 2 |
| Synthetic company, injected anomalies, labels, messy samples | 3 |
| Upload (size and type limits), column mapping, cleaning, Parquet, job tracking | 4 |
| Data-quality report | 4 (UI: 11) |
| Merchant normalization, categories, GL/org/vendor enrichment | 5 (LLM fallback: 9) |
| SQL rule engine (same format for LLM rules) | 5 |
| 15 rules R1–R15, each with a test | 5–6 |
| 5 statistical detectors | 7 |
| Feature builder, Isolation Forest + SHAP | 7 |
| Weighted risk score, $ exposure, cases, suppressions | 8 |
| Evaluation (precision@k, weighted vs union), 1M-row benchmark | 8 (UI: 13) |
| LLM explanations: structured, batched, cached, PII-masked | 9 |
| NL hypothesis → safe SQL, suggestions, save as rule | 10 (UI: 13) |
| All read endpoints | 10 |
| Login, datasets, upload + mapping UI, job progress | 11 |
| Overview, Findings, Case detail | 12 |
| Feedback, suppression, weight learning, Ask, Rules, Evaluation pages | 13 |
| Excel/PDF export, audit log, hardening, CI, smoke test | 14 |
| Production deploy, HTTPS, demo mode, README, demo GIF | 15 |

---

## If You Fall Behind

Trim these first, in this order. None of them affects the core value:

1. Day 8 1M-row benchmark → move it to after v1.0
2. Day 14 PDF export → ship Excel only
3. Day 13 weight learning → keep feedback storage, learn the weights later
4. Day 12 matched-transactions view → show only the case's own transactions
5. Day 14 Playwright test → keep only backend tests + the CI build
6. Day 15 HTTPS on your own VM → deploy to a managed host first

**Never trim:** rule tests, SQL safety validation, PII masking, upload limits, auth.

---

## Not in These 15 Days

Saved for later (main plan Section 4 "Out of MVP" and Section 11): Autoencoder and Anomaly Transformer, multi-tenant organizations and SSO, ERP connectors (QuickBooks, Xero, NetSuite), receipt OCR and AI-generated receipt detection, policy-PDF RAG, ghost-vendor graph view, continuous monitoring with Slack or email alerts, recovery tracking, SOX evidence pack, a supervised model trained on reviewer feedback.

---

## Daily Routine

1. Read that day's *Learn first* (≈ 1 hr). Ask the AI to explain anything unclear until you could explain it yourself.
2. Build the tasks in order and **commit after each finished piece**.
3. Run the *Done when* check before you stop for the day.
4. Write 3–5 lines in `docs/devlog.md`: what you built, what broke, what you decided and why. This becomes great interview material.
