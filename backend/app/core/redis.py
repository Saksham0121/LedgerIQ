from functools import lru_cache

from redis import Redis
from rq import Queue

from app.core.config import get_settings

LLM_QUEUE = "llm"  # slow API calls: a second worker, so they never hold up other jobs


@lru_cache
def get_redis() -> Redis:
    # Short timeouts: API requests must never hang on Redis. The worker uses its own connection.
    return Redis.from_url(get_settings().redis_url, socket_timeout=5, socket_connect_timeout=2)


def get_queue(name: str = "default") -> Queue:
    return Queue(name, connection=get_redis())
