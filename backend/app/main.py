from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError

from app.api import (
    ask,
    auth,
    cases,
    datasets,
    evaluation,
    health,
    jobs,
    rules,
    suppressions,
    system,
)

app = FastAPI(
    title="LedgerIQ API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)


@app.exception_handler(DataError)
def unstorable_value(request, error: DataError) -> JSONResponse:
    """Postgres refused a value, e.g. a NUL character or a number too large for its column."""
    detail = "A value is out of range or has characters that can't be used"
    return JSONResponse({"detail": detail}, status_code=422)


app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(datasets.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(cases.router, prefix="/api")
app.include_router(rules.router, prefix="/api")
app.include_router(ask.router, prefix="/api")
app.include_router(evaluation.router, prefix="/api")
app.include_router(suppressions.router, prefix="/api")
