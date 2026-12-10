"""Save a checked query (usually from Ask) as a rule file plus a `rules` row (is_custom=true).
Custom rule files live in the data volume, because the image's own files are read-only."""

import re
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dataset, Rule
from app.services.detect import rules_engine, sql_guard

NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{2,39}$")


def render(meta: dict, sql: str) -> str:
    """The standard rule file: a YAML header written as SQL comments, then the query."""
    header = yaml.safe_dump(meta, sort_keys=False, default_flow_style=None, width=10**6)
    return "".join(f"-- {line}\n" for line in header.splitlines()) + sql.strip().rstrip(";") + "\n"


def save(db: Session, dataset: Dataset, meta: dict, sql: str, user_id: int | None) -> Rule:
    """`meta` has the header keys (name, title, ...). Raises ValueError with a showable reason."""
    name = meta["name"]
    if not NAME.match(name):
        raise ValueError("Name: 3-40 letters, digits or _, starting with a letter")
    taken = {r.name.lower() for r in rules_engine.all_rules()}
    taken |= {n.lower() for n in db.scalars(select(Rule.name))}
    if name.lower() in taken:
        raise ValueError(f"A rule named {name} already exists")
    with rules_engine.connect(Path(dataset.parquet_path)) as con:
        sql_guard.check(sql, sql_guard.schema(con))
        result = sql_guard.run(con, sql_guard.inline_policy(sql))
    if "txn_id" not in result["columns"]:
        raise ValueError("The query must return a txn_id column")

    folder = rules_engine.custom_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.sql"
    path.write_text(render(meta, sql))
    try:
        rule = rules_engine.parse(path)
    except rules_engine.RuleFileError as error:
        path.unlink()
        raise ValueError(str(error)) from None
    row = Rule(
        name=rule.name,
        file_path=f"custom/{path.name}",
        severity=rule.severity,
        requires=list(rule.requires),
        is_custom=True,
        created_by=user_id,
    )
    db.add(row)
    db.commit()
    return row
