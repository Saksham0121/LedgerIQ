from datetime import UTC, datetime


def ping() -> dict:
    """No-op job used to check the API -> Redis -> worker path end to end."""
    return {"pong": True, "at": datetime.now(UTC).isoformat()}
