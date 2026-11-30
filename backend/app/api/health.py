import psycopg
import redis
from fastapi import APIRouter, Response

from app.core.config import get_settings
from app.core.redis import get_redis

router = APIRouter(tags=["health"])


def check_db() -> bool:
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


def check_redis() -> bool:
    try:
        return bool(get_redis().ping())
    except redis.RedisError:
        return False


@router.get("/health/live")
def live() -> dict:
    """Liveness: the process is up. No dependency checks, used by the container healthcheck."""
    return {"status": "ok"}


@router.get("/health")
def health(response: Response) -> dict:
    """Readiness: the API can reach Postgres and Redis."""
    checks = {"db": check_db(), "redis": check_redis()}
    healthy = all(checks.values())
    if not healthy:
        response.status_code = 503
    return {
        "status": "ok" if healthy else "degraded",
        "checks": {name: "ok" if up else "down" for name, up in checks.items()},
    }
