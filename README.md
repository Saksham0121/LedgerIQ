# LedgerIQ

AI-powered anomaly detection for general ledger and expense data.

Upload your GL and expense exports and LedgerIQ finds duplicate payments, policy violations, misclassified spend and other irregularities. It ranks them by risk and dollar exposure, and explains each one in plain English.

> Work in progress. See [GL_Intelligence_Plan.md](GL_Intelligence_Plan.md) for the full plan and [LedgerIQ_15_Day_Plan.md](LedgerIQ_15_Day_Plan.md) for the build schedule.

## Stack

FastAPI · PostgreSQL · Redis + RQ · React + TypeScript (Vite, Tailwind, shadcn/ui) · Nginx · Docker Compose

| Service | What it does |
|---|---|
| `web` | Nginx serving the built React app and proxying `/api` to the API |
| `api` | FastAPI (uvicorn, 2 workers) |
| `worker` | RQ worker for uploads and analyses (same image as `api`) |
| `worker-llm` | The same worker for AI explanations, so slow LLM calls never hold up an upload |
| `postgres` | App database, internal network only |
| `redis` | Job queue, internal network only |

## Run it

Requires Docker (with Compose).

```bash
cp .env.example .env   # then replace the CHANGE_ME values
make up                # builds and starts everything, waits until healthy
make migrate           # creates the database tables (run it again after every update)
make seed              # creates the admin from ADMIN_EMAIL / ADMIN_PASSWORD
```

Open http://localhost and sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`. On the Datasets page, **Load demo data** and then **Run analysis** shows everything in about a minute. API docs are at http://localhost/api/docs.

| Page | What it is for |
|---|---|
| Overview | Money at risk, the top 5 cases, and where the risk is by department, problem type and month |
| Findings | Every case, with filters and sorting that live in the link, so a view can be shared |
| Case | What happened (AI), what each check found, the ML reasons, and both sides of a matched pair |
| Datasets | Upload files, check the column mapping, see data quality, run the analysis |

Ask, Rules and Evaluation have an API but no page yet.

To work without a login on your own computer, set `AUTH_REQUIRED=false` and `HTTP_PORT=127.0.0.1:80` in `.env` and run `make up`. Everyone who can reach the app is then the admin, so never do this on a server.

To use the API directly, log in and check that the worker is processing jobs (admin only):

```bash
TOKEN=$(curl -s http://localhost/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@ledgeriq.local","password":"<ADMIN_PASSWORD>"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -X POST http://localhost/api/system/ping -H "Authorization: Bearer $TOKEN"
```

## Demo data

```bash
make data   # writes ./data/synthetic
```

A made-up company: 50 employees, 200 vendors and 12 months of ledger lines and expense claims, with anomalies planted on purpose and listed in `labels.parquet`, so detectors can be scored. `samples/` holds deliberately messy CSV and XLSX copies for testing uploads. The same seed always produces the same data; `python -m app.data_gen --help` lists the options.

## Upload data

CSV or XLSX, up to 200 MB. In the app: Datasets → Upload, and **Add file** to give a ledger its vendor, employee or account list (some rules need them). Each file has a `kind`: `gl_lines` (default), `expenses`, `vendors`, `employees` or `coa`. With `$TOKEN` from the login above:

```bash
curl -s http://localhost/api/datasets/upload -H "Authorization: Bearer $TOKEN" -F kind=gl_lines -F file=@data/synthetic/samples/messy_gl.csv
```

| Endpoint | What it does |
|---|---|
| `POST /api/datasets/upload` | Store a file; pass `dataset_id` to add more files to the same dataset |
| `GET /api/datasets/{id}/mapping-suggestion` | Guess which header is which column, with a confidence |
| `POST /api/datasets/{id}/mapping` | Confirm or correct the mapping and start the ingest job |
| `GET /api/jobs/{id}` | Job status, progress and error |
| `GET /api/datasets/{id}/quality` | Data-quality report |
| `POST /api/datasets/demo` | Load the synthetic company without uploading |

If claims reuse ledger IDs (both files numbered 1, 2, 3...), claim IDs get an `EXP:` prefix. Loading a dataset again removes the results of its earlier analysis.

Slash dates are read as month/day unless a column shows otherwise, and foreign currencies are converted with the static rates in `backend/config/fx_rates.yaml`.

## Detection rules

Each rule is a SQL file in `backend/rules/`, run on DuckDB over the dataset's Parquet files. A comment header gives its name, severity, the columns it needs and how to work out the dollar exposure:

```sql
-- name: R1
-- title: Duplicate payment, exact
-- description: The same vendor billed the same amount under the same invoice number more than once.
-- severity: high
-- requires: [gl_lines.vendor_id, gl_lines.invoice_number]
-- exposure_expr: amount
SELECT b.txn_id, b.amount, ... FROM charges a JOIN charges b ON ...
```

Policy values from `backend/config/policy.yaml` are written as `$approval_limit` and bound as query parameters. A rule whose columns are missing or empty in a dataset is skipped, and the reason is logged. Before rules run, ingest cleans merchant names (`SQ *STARBUCKS #482` becomes `Starbucks`, category `meals`) using `backend/config/merchants.yaml`.

| Rule | Catches |
|---|---|
| R1 | Duplicate payment: same vendor, amount and invoice number |
| R2 | Duplicate payment, fuzzy: invoice numbers differ only in punctuation (`INV-001` / `INV001`), within 30 days |
| R3 | Duplicate expense claim: same employee, merchant, amount and day |
| R4 | Two hotels on the same night |
| R5 | Split purchase: same-day invoices from one vendor (or claims by one employee), each under the approval limit, together over it |
| R6 | Invoice just under the approval limit (within 5%) |
| R7 | Claim booked to an account that doesn't expect its merchant category |
| R8 | Personal or prohibited merchant (streaming, gambling, gyms...) |
| R9 | Posted on a weekend, a holiday in `backend/config/holidays.yaml`, or out of hours |
| R10 | Negative entry with no matching original within 30 days |
| R11 | Mileage over the daily cap |
| R12 | Vendor shares a bank account or address with an employee |
| R13 | New vendor paid more than 95% of all vendor payments |
| R14 | Same person created and approved the entry |
| R15 | Claim submitted more than 90 days late |

`make rules-report` runs every rule on the demo company and prints how many planted anomalies each one caught.

## Statistical and ML detectors

These catch what no fixed rule describes. Each scores a transaction from 0 to 1 and says why.

| Detector | Flags |
|---|---|
| `peer_z` | Amount far above its peers (same account and vendor, or same department and expense type): robust z-score on log amounts, median and MAD, groups under 5 rows skipped |
| `frequency` | A vendor or employee with 8+ transactions in a day and 3x its usual daily count |
| `round_amount` | A whole-hundred amount from someone who almost never uses them |
| `benford` | Every transaction of a vendor or employee (100+ rows) whose first digits break Benford's law by far more than chance allows. Weak evidence, so it scores low |
| `dept_drift` | A department's month at 1.5x its usual spend and a z-score above 3.5; the finding goes on the transactions that explain the jump |
| `isolation_forest` | The most unusual 1% of transactions across 17 features, each with its top 3 SHAP reasons ("amount 14.7x this vendor's typical"). The model is saved to `/data/models/<dataset_id>/` |

## Analysis

One call runs every detector, ranks the results and, on the demo company, scores itself:

```bash
curl -s -X POST http://localhost/api/datasets/<id>/analyze -H "Authorization: Bearer $TOKEN"   # -> job_id
```

The job runs rules → statistics → ML → consolidation → evaluation, with progress on `GET /api/jobs/{id}`.

- **Findings**: one per transaction, with every detector that fired kept as a badge. Risk = Σ(weight × score) × severity (low 1, medium 1.5, high 2) × log10($ exposure + 10). Starting weights are in `backend/config/weights.yaml`; after that the `detector_weights` table wins.
- **Cases**: findings for the same vendor or employee, the same pattern and the same week. A case scores its best finding +10% per extra finding (at most +50%). Benford and vendor-matches-employee cases cover the whole year.
- **Suppressions**: an (entity, detector) pair in `suppressions` is never flagged again ("this landlord always bills round amounts").
- **Evaluation** (only when labels exist): precision@50/100/200, recall within a review budget of 2% of transactions, and $ found in the top k, per detector and for the weighted ranking against a plain union of all detectors. On the demo company the weighted ranking reaches precision@100 of 1.00 against 0.56 for the union.

On 667k VynFi journal lines the whole analysis takes 14 s and peaks at 1.9 GB; see [docs/benchmarks.md](docs/benchmarks.md) for the timings and an honest look at where the weighted ranking loses.

## Explanations (Claude or Gemini)

After each analysis, the top 50 cases get a plain-English explanation: title, what happened, why it was flagged, possible innocent reasons, a suggested next step and a confidence level. They are stored in `case_explanations`. Set `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` in `.env` to turn this on (Claude is used when both are set); without a key the step is skipped and the job says so. The model is `LLM_MODEL` (default `claude-haiku-5-5`) or `GEMINI_MODEL`.

The free Gemini tier allows about 20 requests a day. A full set of 50 explanations takes 7; when the quota runs out, the rest is left for the next analysis.

- **Facts only.** The model sees a fact sheet per case (detector results, key fields of up to 5 transactions, SHAP reasons, policy values), never the dataset. It is told to say "potential anomaly", never to accuse.
- **No names leave.** Employee and vendor names and IDs become stable tokens (`EMP_3F09A1`, `VEN_77C2D0`) before sending, and are swapped back for display.
- **Paid once.** Answers are cached in Postgres by a hash of the prompt version and the facts, so re-running an analysis costs nothing for cases that didn't change. Eight similar cases share one call.
- **Unknown merchants** (not in `merchants.yaml`) are categorized by the model in one batched, cached call before the rules run.

## Ask the ledger

`POST /api/ask` turns a question ("employees with two hotels on the same night") into one DuckDB
query, runs it and returns the SQL with the rows. The model (`LLM_SQL_MODEL`, Claude Sonnet 5.5 by
default, or `GEMINI_MODEL`) sees table schemas, three masked sample values per column (none for addresses, bank accounts and tax IDs), the policy and a few shipped
rules, never the data. Every query is checked with sqlglot (one SELECT, known tables and columns,
no file, URL or settings functions) and runs in a DuckDB connection that can read only that
dataset's files, with a 10 second time-out and a 1,000 row cap. A rejected draft goes back to the
model once with the error.

`GET /api/ask/suggestions` lists five questions worth asking. `POST /api/rules/custom` saves a
query as a rule file under `/data/rules/custom/`; it then runs with every analysis.

Other read endpoints for the frontend: `GET /api/datasets`, `/api/datasets/{id}/overview`,
`/api/cases` (filters, sorting, paging), `/api/cases/{id}`, `/api/rules`, `PATCH /api/rules/{id}`
(admin) and `/api/eval/{dataset_id}`.

## Develop

```bash
make dev                      # postgres, redis, api and worker with hot reload (API on :8000)
cd frontend && npm install && npm run dev   # frontend on :5173, proxies /api to :8000
make test                     # backend lint + tests (separate test database), frontend lint + build
make migration m="add x"      # new migration after changing app/models.py
make help                     # all commands
```
