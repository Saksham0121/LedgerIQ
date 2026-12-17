"""App state in Postgres. Transaction rows themselves live in Parquet files."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ROLES = ("admin", "reviewer", "viewer")
SEVERITIES = ("low", "medium", "high")


def one_of(column: str, values: tuple[str, ...]) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"{column}_allowed")


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        Decimal: Numeric(18, 2),
        dict[str, Any]: JSONB,
        list[str]: JSONB,
    }


class Created:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


def pk() -> Mapped[int]:
    return mapped_column(primary_key=True)


def dataset_fk(**kwargs) -> Mapped[int]:
    return mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), **kwargs)


def user_fk() -> Mapped[int | None]:
    return mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class User(Created, Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", ROLES),)

    id: Mapped[int] = pk()
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(server_default=true())


class Dataset(Created, Base):
    __tablename__ = "datasets"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(200))
    source_files: Mapped[list[str]] = mapped_column(default=list)
    row_counts: Mapped[dict[str, Any]] = mapped_column(default=dict)
    parquet_path: Mapped[str | None]
    mapping: Mapped[dict[str, Any] | None]
    status: Mapped[str] = mapped_column(String(32), default="uploaded")
    created_by: Mapped[int | None] = user_fk()


class Job(Created, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        one_of("type", ("ingest", "analyze", "explain", "export")),
        one_of("status", ("queued", "running", "finished", "failed")),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress_range"),
    )

    id: Mapped[int] = pk()
    type: Mapped[str] = mapped_column(String(16))
    dataset_id: Mapped[int] = dataset_fk(index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    progress: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None]
    note: Mapped[str | None]  # outcome worth showing that isn't an error, e.g. a skipped step
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class DQReport(Created, Base):
    __tablename__ = "dq_reports"

    id: Mapped[int] = pk()
    dataset_id: Mapped[int] = dataset_fk(index=True)
    report: Mapped[dict[str, Any]]


class Rule(Created, Base):
    __tablename__ = "rules"
    __table_args__ = (one_of("severity", SEVERITIES),)

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(100), unique=True)
    file_path: Mapped[str]
    severity: Mapped[str] = mapped_column(String(8))
    requires: Mapped[list[str]] = mapped_column(default=list)
    enabled: Mapped[bool] = mapped_column(server_default=true())
    is_custom: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[int | None] = user_fk()


class FindingRaw(Base):
    """One hit from one detector."""

    __tablename__ = "findings_raw"
    __table_args__ = (
        one_of("severity", SEVERITIES),
        Index("ix_findings_raw_dataset_txn", "dataset_id", "txn_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dataset_id: Mapped[int] = dataset_fk()
    txn_id: Mapped[str]
    detector: Mapped[str] = mapped_column(String(16))
    detector_name: Mapped[str] = mapped_column(String(100))
    score: Mapped[float]
    severity: Mapped[str] = mapped_column(String(8))
    exposure: Mapped[Decimal]
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Case(Created, Base):
    __tablename__ = "cases"
    __table_args__ = (
        one_of("status", ("open", "confirmed", "dismissed", "needs_info")),
        Index("ix_cases_dataset_risk", "dataset_id", "risk_score"),
    )

    id: Mapped[int] = pk()
    dataset_id: Mapped[int] = dataset_fk()
    pattern: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(200))
    risk_score: Mapped[float]
    exposure: Mapped[Decimal]
    severity: Mapped[str] = mapped_column(String(8), server_default="low")  # worst finding's
    department: Mapped[str | None] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(16), default="open")


class Finding(Base):
    """Consolidated per transaction."""

    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("dataset_id", "txn_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    dataset_id: Mapped[int] = dataset_fk()
    txn_id: Mapped[str]
    case_id: Mapped[int | None] = mapped_column(
        ForeignKey("cases.id", ondelete="CASCADE"), index=True
    )
    risk_score: Mapped[float]
    exposure: Mapped[Decimal]
    detectors: Mapped[list[str]] = mapped_column(default=list)


class CaseExplanation(Created, Base):
    __tablename__ = "case_explanations"

    id: Mapped[int] = pk()
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), unique=True)
    explanation: Mapped[dict[str, Any]]
    model: Mapped[str] = mapped_column(String(64))


class Feedback(Created, Base):
    """Reviewer decisions. Keeps its own pattern/entity so it survives cases being rebuilt."""

    __tablename__ = "feedback"
    __table_args__ = (one_of("decision", ("confirm", "dismiss", "needs_info")),)

    id: Mapped[int] = pk()
    case_id: Mapped[int | None] = mapped_column(
        ForeignKey("cases.id", ondelete="SET NULL"), index=True
    )
    dataset_id: Mapped[int] = dataset_fk(index=True)
    pattern: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(200))
    detectors: Mapped[list[str]] = mapped_column(default=list)
    txn_ids: Mapped[list[str]] = mapped_column(default=list)  # finds the case again after a re-run
    user_id: Mapped[int | None] = user_fk()
    decision: Mapped[str] = mapped_column(String(16))
    comment: Mapped[str | None] = mapped_column(String(2000))


class Suppression(Created, Base):
    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("entity", "pattern"),)

    id: Mapped[int] = pk()
    entity: Mapped[str] = mapped_column(String(200))
    pattern: Mapped[str] = mapped_column(String(100))
    created_by: Mapped[int | None] = user_fk()


class DetectorWeight(Base):
    __tablename__ = "detector_weights"

    detector_name: Mapped[str] = mapped_column(String(100), primary_key=True)
    weight: Mapped[float]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class EvalResult(Created, Base):
    __tablename__ = "eval_results"

    id: Mapped[int] = pk()
    dataset_id: Mapped[int] = dataset_fk(index=True)
    metrics: Mapped[dict[str, Any]]


class LLMCache(Created, Base):
    __tablename__ = "llm_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    response: Mapped[dict[str, Any]]
    model: Mapped[str] = mapped_column(String(64))


class AuditLog(Created, Base):
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_created_at", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = user_fk()
    action: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
