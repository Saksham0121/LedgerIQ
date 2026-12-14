"""Ask a question in English, get read-only SQL over the dataset (written as a rule file) and its
results. The LLM sees table schemas with 3 masked sample values per column, the policy values and
a few shipped rules as examples; never the data itself.

Every draft goes through sql_guard.check and then runs in the sandboxed DuckDB connection. If
either step fails, the error goes back to the model for one fix attempt.
"""

import json
from functools import partial
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session
from sqlglot import exp

from app.core.config import get_settings
from app.core.policy import get_policy
from app.models import Dataset
from app.services.detect import custom_rules, rules_engine, sql_guard
from app.services.llm import cache, client
from app.services.llm.pii import TOKEN, Masker

TEMPLATE_VERSION = "ask-v1"
SAMPLES = 3
PRIVATE = {"address", "bank_account_hash", "tax_id"}  # the model gets no samples of these
EXAMPLE_RULES = ("R1", "R4", "R6")
ID_LIKE = {"created_by", "approved_by", "approver_id", "entity"}  # compared with IDs, not names

SYSTEM = """You turn an auditor's question about a company's ledger into one DuckDB SELECT query,
written as a detection rule like the examples.

Rules:
- One SELECT (CTEs are fine) over the listed tables and columns only. Nothing else exists.
- The query must return txn_id (claim_id AS txn_id for expense claims) and amount, plus the
  columns that show why each row matches.
- Policy values may be written as $name (for example $approval_limit).
- `charges` is gl_lines without cancelled and offsetting lines: use it for payments.
- Tokens such as EMP_3F09A1 or VEN_77C2D0 stand for real people and vendors; use them as values
  exactly as given.
- name: a short identifier for the rule (letters, digits, underscores). requires: the
  table.column names the query needs. exposure_expr: an SQL expression over the result columns
  for the money at risk per row, usually amount.
- If the question can't be answered from these tables, still return the closest query and say
  what is missing in the description."""


class SqlDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    title: str
    description: str
    severity: Literal["low", "medium", "high"]
    requires: list[str]
    exposure_expr: str
    sql: str


def _plain(value):
    text = str(value)
    return text if len(text) <= 60 else text[:57] + "..."


def schema_context(con, tables: dict[str, set[str]], masker: Masker) -> dict:
    """Per table: columns with their type and up to 3 sample values (names masked, and none at all
    for private columns)."""
    context = {}
    types = dict(
        ((t, c), d)
        for t, c, d in con.execute(
            "SELECT lower(table_name), lower(column_name), data_type FROM duckdb_columns() "
            "WHERE NOT internal"
        ).fetchall()
    )
    for table in sorted(tables):
        columns = []
        for column in sorted(tables[table]):
            values = []
            if column not in PRIVATE:
                values = con.execute(
                    f'SELECT DISTINCT "{column}" FROM "{table}" '  # noqa: S608 - schema names
                    f'WHERE "{column}" IS NOT NULL LIMIT {SAMPLES}'
                ).fetchall()
            columns.append(
                {
                    "name": column,
                    "type": types.get((table, column)),
                    "samples": masker.mask([_plain(v[0]) for v in values]),
                }
            )
        context[table] = columns
    return context


def restore_values(tree: exp.Expression, masker: Masker) -> exp.Expression:
    """Tokens inside string literals become real values again: the ID when the literal is compared
    with an ID column, the name otherwise."""
    for literal in tree.find_all(exp.Literal):
        if not literal.is_string or not TOKEN.search(literal.this):
            continue
        near = literal.parent.find_all(exp.Column) if literal.parent else []
        by_id = any(c.name.lower().endswith("_id") or c.name.lower() in ID_LIKE for c in near)
        lookup = masker.to_ident if by_id else masker.to_display
        literal.set("this", TOKEN.sub(partial(_swap, lookup), literal.this))
    return tree


def _swap(lookup: dict[str, str], match) -> str:
    return lookup.get(match.group(0), match.group(0))


def _json_safe(rows: list[tuple]) -> list[list]:
    return json.loads(json.dumps([list(r) for r in rows], default=str))


def answer(db: Session, dataset: Dataset, question: str) -> dict:
    """Raises client.LLMError when the LLM can't be reached; SQL problems come back in `error`."""
    folder = Path(dataset.parquet_path)
    masker = Masker.for_dataset(folder)
    examples = {r.name: r.path.read_text() for r in rules_engine.load_rules()}
    with rules_engine.connect(folder) as con:
        tables = sql_guard.schema(con)
        facts = {
            "question": masker.mask(question),
            "tables": schema_context(con, tables, masker),
            "policy": get_policy().model_dump(),
            "example_rules": [examples[n] for n in EXAMPLE_RULES if n in examples],
        }
        key = cache.key(TEMPLATE_VERSION, facts)
        model = get_settings().llm_sql_model
        hit = cache.get(db, key)
        draft = SqlDraft.model_validate(hit) if hit else None
        tries, last, error = 0, None, None
        while tries < 2:
            tries += 1
            if draft is None:
                retry = {"previous_draft": last.model_dump(), "error": error} if last else {}
                draft = client.ask(SYSTEM, facts | retry, SqlDraft, model=model, effort="medium")
            try:
                tree = restore_values(sql_guard.check(draft.sql, tables), masker)
                sql = tree.sql(dialect="duckdb", pretty=True)
                result = sql_guard.run(con, sql_guard.inline_policy(sql))
                break
            except sql_guard.SqlRejected as rejected:
                error, last, draft = str(rejected), draft, None
        if draft is None:  # both tries failed: show the last SQL and why it failed
            return {"question": question, "sql": last.sql, "error": error, "attempts": tries}

    if not hit:
        cache.put(db, key, draft.model_dump(), client.model_name(model))
        db.commit()
    meta = draft.model_dump(exclude={"sql"})
    return {
        "question": question,
        "rule": meta,
        "sql": sql,
        "rule_text": custom_rules.render(meta, sql),
        "columns": result["columns"],
        "rows": _json_safe(result["rows"]),
        "truncated": result["truncated"],
        "error": None,
        "attempts": tries,
    }
