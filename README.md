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
```

Open http://localhost. The status page shows the API, database and Redis, and **Run test job** checks that the worker is processing jobs. API docs are at http://localhost/api/docs.

## Develop

```bash
make dev                      # postgres, redis, api and worker with hot reload (API on :8000)
cd frontend && npm install && npm run dev   # frontend on :5173, proxies /api to :8000
make test                     # backend lint + tests, frontend lint + build
make help                     # all commands
```
