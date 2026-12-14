"""RQ worker entrypoint: `python -m app.workers.run [queue ...]`."""

import sys

from redis import Redis
from rq import Worker

from app.core.config import get_settings

QUEUES = ["default"]


def main() -> None:
    # No socket_timeout: the worker blocks on Redis while it waits for jobs.
    conn = Redis.from_url(get_settings().redis_url, health_check_interval=30)
    Worker(sys.argv[1:] or QUEUES, connection=conn).work()


if __name__ == "__main__":
    main()
