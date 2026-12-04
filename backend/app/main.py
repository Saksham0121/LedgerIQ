from fastapi import FastAPI

from app.api import auth, datasets, health, jobs, system

app = FastAPI(
    title="LedgerIQ API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)

app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(datasets.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
