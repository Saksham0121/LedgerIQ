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
    # `charges` is a view of gl_lines, and `requires` speaks of the tables a dataset has
    requires = [re.sub(r"^charges\.", "gl_lines.", r.strip().lower()) for r in meta["requires"]]
    meta = meta | {"requires": list(dict.fromkeys(requires))}
    with rules_engine.connect(Path(dataset.parquet_path)) as con:
        tables = sql_guard.schema(con)
        unknown = [
            r for r in requires if r.partition(".")[2] not in tables.get(r.split(".")[0], ())
        ]
        if unknown:
            raise ValueError(f"requires lists unknown columns: {', '.join(unknown)}")
        sql_guard.check(sql, tables)
        result = sql_guard.run(con, sql_guard.inline_policy(sql))
        if "txn_id" not in result["columns"]:
            raise ValueError("The query must return a txn_id column")
        # exactly what every analysis will run, exposure formula included
        query = rules_engine.hits_query(sql.strip().rstrip(";"), meta["exposure_expr"])
        sql_guard.check(query, tables)
        sql_guard.run(con, sql_guard.inline_policy(query))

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
    try:
        db.commit()
    except Exception:
        path.unlink()  # a file without its row would block the name for good
        raise
    return row
