import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError

from app.api import (
    ask,
    audit,
    auth,
    cases,
    datasets,
    evaluation,
    exports,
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


@app.exception_handler(Exception)
def unexpected(request: Request, error: Exception) -> JSONResponse:
    """Same JSON shape as every other error; the traceback goes to the log, never the client."""
    logging.getLogger("app").exception("%s %s failed", request.method, request.url.path)
    return JSONResponse({"detail": "Something went wrong on our side. Try again."}, 500)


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
app.include_router(exports.router, prefix="/api")
app.include_router(audit.router, prefix="/api")
