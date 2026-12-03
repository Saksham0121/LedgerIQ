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
| `worker` | RQ worker for background jobs (same image as `api`) |
| `postgres` | App database, internal network only |
| `redis` | Job queue, internal network only |

## Run it

Requires Docker (with Compose).

```bash
cp .env.example .env   # then replace the CHANGE_ME values
make up                # builds and starts everything, waits until healthy
make migrate           # creates the database tables
make seed              # creates the admin from ADMIN_EMAIL / ADMIN_PASSWORD
```

Open http://localhost for the status page. API docs are at http://localhost/api/docs.

Log in and check that the worker is processing jobs (admin only):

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

## Develop

```bash
make dev                      # postgres, redis, api and worker with hot reload (API on :8000)
cd frontend && npm install && npm run dev   # frontend on :5173, proxies /api to :8000
make test                     # backend lint + tests (separate test database), frontend lint + build
make migration m="add x"      # new migration after changing app/models.py
make help                     # all commands
```
