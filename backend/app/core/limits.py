"""Fixed-window rate limits kept in Redis: a counter per key that expires with its window."""

import logging

from fastapi import HTTPException, Request
from redis.exceptions import RedisError

from app.core.redis import get_redis

log = logging.getLogger(__name__)


def client_ip(request: Request) -> str:
    # uvicorn sets this from X-Forwarded-For, which Nginx overwrites with the real address
    return request.client.host if request.client else "unknown"


def check(key: str, limit: int, window: int) -> None:
    """Count one more call; past `limit` calls in `window` seconds, answer 429."""
    try:
        pipe = get_redis().pipeline()
        pipe.incr(f"ratelimit:{key}")
        pipe.expire(f"ratelimit:{key}", window, nx=True)
        pipe.ttl(f"ratelimit:{key}")
        count, _, ttl = pipe.execute()
    except RedisError:
        log.warning("rate limit %s not checked: Redis is unavailable", key)
        return  # fail open: an outage of the counter must not lock everyone out
    if count > limit:
        raise HTTPException(
            429, "Too many attempts. Wait a minute and try again.",
            headers={"Retry-After": str(max(ttl, 1))},
        )  # fmt: skip
