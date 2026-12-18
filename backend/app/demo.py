"""Demo mode: the shared read-only account, and the nightly reset of a public demo server.

python -m app.demo reset            wipe everything now and load the analysed demo company
python -m app.demo nightly --hour 3 do that every night at 03:00 UTC (and now, if empty)
"""

import argparse
import logging
import shutil
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_engine
from app.core.security import password_hash
from app.models import Dataset, DetectorWeight, Job, Rule, Suppression, User
from app.services import analyze
from app.services.ingest import job as ingest_job
from app.services.ingest.job import LONGEST_JOB

log = logging.getLogger("app.demo")
NAME = "Demo company (synthetic)"
FOLDERS = ("uploads", "parquet", "models", "exports", "rules/custom")  # everything under DATA_DIR


def ensure_user(db: Session) -> User:
    """Create the demo login as a viewer, or bring its password in line with DEMO_PASSWORD."""
    settings = get_settings()
    email = (settings.demo_email or "").strip().lower()
    password = settings.demo_password.get_secret_value() if settings.demo_password else ""
    if "@" not in email or len(password) < 12:
        raise SystemExit("Set DEMO_EMAIL and DEMO_PASSWORD (at least 12 characters) in .env")
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, role="viewer")
        db.add(user)
    elif user.role != "viewer":
        # the password is shown to anyone on the login page, so never on a real account
        raise SystemExit(f"DEMO_EMAIL belongs to an existing {user.role} account: use another")
    if not (user.password_hash and password_hash.verify(password, user.password_hash)):
        user.password_hash = password_hash.hash(password)
    user.is_active = True
    db.commit()
    return user


def _poll(job: Job) -> None:
    db = Session.object_session(job)
    deadline = time.monotonic() + LONGEST_JOB + 60
    while time.monotonic() < deadline:
        db.refresh(job)
        if job.status in ("finished", "failed"):
            return
        time.sleep(2)
    raise TimeoutError(f"{job.type} job {job.id} did not finish")


def reset(db: Session, wait: Callable[[Job], None] = _poll) -> int:
    """Delete every dataset, file, review, suppression, custom rule and learned weight, then
    load and analyse the demo company. Returns the new dataset's id."""
    if not get_settings().demo_mode:
        raise SystemExit("Refusing to reset: DEMO_MODE is off, so this may hold real data")
    ensure_user(db)
    db.execute(delete(Rule).where(Rule.is_custom))
    db.execute(update(Rule).values(enabled=True))
    for model in (Dataset, Suppression, DetectorWeight):  # datasets cascade to jobs, cases...
        db.execute(delete(model))
    db.commit()
    for folder in FOLDERS:
        shutil.rmtree(get_settings().data_dir / folder, ignore_errors=True)

    dataset = Dataset(name=NAME)
    db.add(dataset)
    db.flush()
    steps = (lambda: ingest_job.start(db, dataset, demo=True), lambda: analyze.start(db, dataset))
    for start in steps:
        job = start()
        wait(job)
        db.refresh(job)
        if job.status != "finished":
            raise RuntimeError(f"Demo {job.type} job {job.id} failed: {job.error}")
    log.info("demo reset done: dataset %s", dataset.id)
    return dataset.id


def nightly(hour: int) -> None:
    with Session(get_engine()) as db:
        if db.scalar(select(Dataset.id).limit(1)) is None:
            reset(db)  # a fresh server shows the demo right away
    while True:
        now = datetime.now(UTC)
        due = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if due <= now:
            due += timedelta(days=1)
        log.info("next demo reset at %s", due.isoformat())
        time.sleep((due - now).total_seconds())
        try:
            with Session(get_engine()) as db:
                reset(db)
        except Exception:
            log.exception("demo reset failed; trying again tomorrow")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["reset", "nightly"])
    parser.add_argument("--hour", type=int, default=3, choices=range(24), help="UTC hour")
    args = parser.parse_args()
    if args.command == "nightly":
        nightly(args.hour)
    else:
        with Session(get_engine()) as db:
            print(f"demo dataset {reset(db)} ready")


if __name__ == "__main__":
    main()
