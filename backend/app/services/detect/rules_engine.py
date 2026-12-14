"""Runs the SQL rules in rules/*.sql against a dataset's Parquet files on DuckDB.

A rule file starts with a YAML header written as SQL comments:

    -- name: R1
    -- title: Duplicate payment, exact
    -- description: What the rule catches, in plain English
    -- severity: high
    -- requires: [gl_lines.vendor_id, gl_lines.invoice_number]
    -- exposure_expr: amount

The query must return a txn_id column; every other column it returns is kept as details.
Policy values are referenced as $name (e.g. $approval_limit) and bound as parameters.

Besides one view per table, rules can use `charges`: GL lines that put money out (amount > 0),
minus lines that only cancel an earlier entry, such as the AP side of a reversal.
"""

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import duckdb
import yaml
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.policy import Policy, get_policy
from app.models import SEVERITIES, Dataset, Rule
from app.services.detect import findings

log = logging.getLogger(__name__)
RULES_DIR = Path(__file__).resolve().parents[3] / "rules"
SANDBOX_MEMORY = "2GB"
RULE_SECONDS = 120  # the slowest shipped rule takes seconds on 660k lines
HOLIDAYS_FILE = Path(__file__).resolve().parents[3] / "config" / "holidays.yaml"
DETECTOR = "rule"
TABLES = ("gl_lines", "expenses", "vendors", "employees", "coa")
HEADER_KEYS = {"name", "title", "description", "severity", "requires", "exposure_expr"}
PARAM = re.compile(r"\$([a-z_][a-z0-9_]*)")
# shortcut: a line is dropped if any earlier entry cancels it, so a re-post after a reversal is
# not counted either; pair cancellations one-to-one if that starts hiding real charges
CHARGES = """
CREATE VIEW charges AS
SELECT g.* FROM gl_lines g
WHERE g.amount > 0 AND NOT EXISTS (
    SELECT 1 FROM gl_lines r
    WHERE r.gl_account = g.gl_account
      AND r.vendor_id = g.vendor_id
      AND r.invoice_number = g.invoice_number
      AND r.amount = -g.amount
      AND r.posting_date <= g.posting_date
      AND r.txn_id <> g.txn_id
)
"""


class RuleFileError(ValueError):
    pass


@dataclass(frozen=True)
class RuleFile:
    name: str
    title: str
    description: str
    severity: str
    requires: tuple[str, ...]
    exposure_expr: str
    sql: str
    path: Path


def parse(path: Path) -> RuleFile:
    lines = path.read_text().splitlines()
    header = []
    for line in lines:
        if not line.startswith("--"):
            break
        header.append(line[2:].strip())
    try:
        meta = yaml.safe_load("\n".join(header)) or {}
    except yaml.YAMLError as error:
        raise RuleFileError(f"{path.name}: header is not valid YAML ({error})") from error
    if not isinstance(meta, dict) or set(meta) != HEADER_KEYS:
        raise RuleFileError(f"{path.name}: header needs exactly {sorted(HEADER_KEYS)}")
    if meta["severity"] not in SEVERITIES:
        raise RuleFileError(f"{path.name}: severity must be one of {SEVERITIES}")
    requires = meta["requires"]
    if not isinstance(requires, list) or not all(
        isinstance(r, str) and r.count(".") == 1 and r.split(".")[0] in TABLES for r in requires
    ):
        raise RuleFileError(f"{path.name}: requires must list table.column names")
    sql = "\n".join(lines[len(header) :]).strip().rstrip(";")
    if not sql:
        raise RuleFileError(f"{path.name}: no query")
    return RuleFile(
        name=str(meta["name"]),
        title=str(meta["title"]),
        description=str(meta["description"]),
        severity=meta["severity"],
        requires=tuple(requires),
        exposure_expr=str(meta["exposure_expr"]),
        sql=sql,
        path=path,
    )


def load_rules(folder: Path = RULES_DIR) -> list[RuleFile]:
    rules = [parse(path) for path in sorted(folder.glob("*.sql"))]
    names = [r.name for r in rules]
    if len(names) != len(set(names)):
        raise RuleFileError("two rule files share a name")
    return rules


def custom_dir() -> Path:
    return get_settings().data_dir / "rules" / "custom"


def all_rules() -> list[RuleFile]:
    """The shipped rules plus the custom ones saved from Ask."""
    rules = load_rules()
    if custom_dir().exists():
        rules += load_rules(custom_dir())
    names = [r.name.lower() for r in rules]
    if len(names) != len(set(names)):
        raise RuleFileError("a custom rule shares a name with another rule")
    return rules


def sync(db: Session, rules: list[RuleFile]) -> None:
    """Mirror the rule files into the rules table; `enabled` stays whatever an admin set."""
    rows = [
        {
            "name": rule.name,
            "file_path": str(rule.path.relative_to(rule.path.parents[1])),
            "severity": rule.severity,
            "requires": list(rule.requires),
        }
        for rule in rules
    ]
    upsert = insert(Rule).values(rows)  # one statement: two requests may do this at the same time
    changes = {c: upsert.excluded[c] for c in ("file_path", "severity", "requires")}
    db.execute(upsert.on_conflict_do_update(index_elements=["name"], set_=changes))
    db.commit()


def connect(folder: Path) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with one view per Parquet file of the dataset."""
    con = duckdb.connect(":memory:")
    for table in TABLES:
        path = folder / f"{table}.parquet"
        if path.exists():
            con.read_parquet(str(path)).create_view(table)
    if (folder / "gl_lines.parquet").exists():
        con.execute(CHARGES)
    con.execute("CREATE TABLE holidays (day DATE)")
    days = yaml.safe_load(HOLIDAYS_FILE.read_text()) or []
    if days:
        con.executemany("INSERT INTO holidays VALUES (?)", [[d] for d in days])
    # Sandbox: from here on only this dataset's table files can be read. No other file, no URL,
    # no ATTACH/COPY/INSTALL, and the settings can't be changed back by a query.
    files = [str(folder / f"{t}.parquet") for t in TABLES if (folder / f"{t}.parquet").exists()]
    con.execute(f"SET allowed_paths = [{', '.join(_quote(f) for f in files)}]")
    con.execute("SET enable_external_access = false")
    con.execute(f"SET memory_limit = '{SANDBOX_MEMORY}'")
    con.execute("SET lock_configuration = true")
    return con


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def available_columns(con: duckdb.DuckDBPyConnection) -> set[str]:
    """table.column for every column that has at least one value."""
    found = set()
    views = {row[0] for row in con.execute("SELECT view_name FROM duckdb_views()").fetchall()}
    for table in TABLES:
        if table not in views:
            continue
        columns = [c[0] for c in con.execute(f"DESCRIBE {table}").fetchall()]  # noqa: S608
        counts = con.execute(
            f"SELECT {', '.join(f'count("{c}")' for c in columns)} FROM {table}"  # noqa: S608
        ).fetchone()
        found.update(f"{table}.{c}" for c, n in zip(columns, counts, strict=True) if n)
    return found


def _params(sql: str, policy: Policy) -> dict:
    values = policy.model_dump()
    params = {}
    for name in set(PARAM.findall(sql)):
        if name not in values:
            raise RuleFileError(f"${name} is not a policy value")
        value = values[name]
        params[name] = list(value) if isinstance(value, tuple) else value
    return params


def _json_safe(value):
    if isinstance(value, Decimal):
        return str(value)
    return json.loads(json.dumps(value, default=str))


def hits_query(sql: str, exposure_expr: str) -> str:
    # the text comes from our own rule files; custom rules are checked whole before saving
    return f"SELECT *, ({exposure_expr}) AS exposure FROM ({sql}) AS hits"  # noqa: S608


def execute(con: duckdb.DuckDBPyConnection, rule: RuleFile, policy: Policy) -> list[dict]:
    query = hits_query(rule.sql, rule.exposure_expr)
    timer = threading.Timer(RULE_SECONDS, con.interrupt)
    timer.start()
    try:
        result = con.execute(query, _params(query, policy))
        columns = [c[0] for c in result.description]
        rows = result.fetchall()
    finally:
        timer.cancel()
    if "txn_id" not in columns:
        raise RuleFileError(f"{rule.path.name}: query must return txn_id")
    hits = []
    for values in rows:
        row = dict(zip(columns, values, strict=True))
        exposure = row.pop("exposure")
        hits.append(
            {
                "txn_id": str(row.pop("txn_id")),
                "exposure": abs(Decimal(str(exposure))) if exposure is not None else Decimal(0),
                "details": {k: _json_safe(v) for k, v in row.items()},
            }
        )
    return hits


def evaluate(
    folder: Path, rules: list[RuleFile], policy: Policy
) -> tuple[dict[str, list[dict]], dict[str, dict]]:
    """Run every rule whose columns exist. Returns hits per rule and a per-rule summary."""
    hits: dict[str, list[dict]] = {}
    summary: dict[str, dict] = {}
    with connect(folder) as con:
        available = available_columns(con)
        for rule in rules:
            missing = [c for c in rule.requires if c not in available]
            if missing:
                summary[rule.name] = {"skipped": f"missing {', '.join(missing)}"}
                log.info("rule %s skipped: missing %s", rule.name, missing)
                continue
            started = time.perf_counter()
            try:
                hits[rule.name] = execute(con, rule, policy)
            except (duckdb.Error, RuleFileError) as error:
                # one broken rule must not stop the others
                summary[rule.name] = {"error": str(error)[:300]}
                log.exception("rule %s failed", rule.name)
                continue
            seconds = round(time.perf_counter() - started, 3)
            summary[rule.name] = {"hits": len(hits[rule.name]), "seconds": seconds}
            log.info("rule %s: %d hits in %.3fs", rule.name, len(hits[rule.name]), seconds)
    return hits, summary


def run(db: Session, dataset: Dataset) -> dict[str, dict]:
    """Run the enabled rules on a ready dataset and replace its rule findings."""
    if not dataset.parquet_path:
        raise ValueError(f"dataset {dataset.id} has no Parquet files yet")
    sync(db, load_rules())  # custom rules got their row when they were saved
    enabled = set(db.scalars(select(Rule.name).where(Rule.enabled.is_(True))))
    rules = [r for r in all_rules() if r.name in enabled]
    hits, summary = evaluate(Path(dataset.parquet_path), rules, get_policy())

    by_name = {r.name: r for r in rules}
    for name, rule_hits in hits.items():
        for hit in rule_hits:
            hit.update(score=1.0, severity=by_name[name].severity)
    findings.replace(db, dataset.id, DETECTOR, hits)
    return summary
