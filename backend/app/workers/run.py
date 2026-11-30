"""RQ worker entrypoint: `python -m app.workers.run`."""

from redis import Redis
from rq import Worker

from app.core.config import get_settings

QUEUES = ["default"]


def main() -> None:
    # No socket_timeout: the worker blocks on Redis while it waits for jobs.
    conn = Redis.from_url(get_settings().redis_url, health_check_interval=30)
    Worker(QUEUES, connection=conn).work()


if __name__ == "__main__":
    main()
