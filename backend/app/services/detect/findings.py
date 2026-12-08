"""Store one detector's hits for a dataset, replacing what it found last time."""

from sqlalchemy import delete, insert
from sqlalchemy.orm import Session

from app.models import FindingRaw


def replace(db: Session, dataset_id: int, detector: str, hits: dict[str, list[dict]]) -> None:
    """`hits` maps detector_name to dicts with txn_id, score, severity, exposure and details."""
    rows = [
        {"dataset_id": dataset_id, "detector": detector, "detector_name": name} | hit
        for name, found in hits.items()
        for hit in found
    ]
    db.execute(
        delete(FindingRaw).where(
            FindingRaw.dataset_id == dataset_id, FindingRaw.detector == detector
        )
    )
    if rows:
        db.execute(insert(FindingRaw), rows)
    db.commit()
