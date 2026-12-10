"""SQL written by an LLM (or a user) is checked before it runs: exactly one read-only query over
the dataset's own tables and columns. The DuckDB sandbox in rules_engine.connect is the second
line of defence: even SQL that slipped past this check can't read files, URLs or settings."""

import re
import threading

import duckdb
import sqlglot
from sqlglot import exp

from app.core.policy import get_policy

MAX_ROWS = 1000
POLICY_PARAM = re.compile(r"\$([a-z_][a-z0-9_]*)")  # same as rules_engine.PARAM
TIMEOUT_SECONDS = 10.0
_STATEMENTS = [
    "Copy",
    "Attach",
    "Detach",
    "Pragma",
    "Install",
    "Set",
    "Command",
    "Insert",
    "Update",
    "Delete",
    "Drop",
    "Create",
    "Alter",
    "Merge",
    "Use",
    "Transaction",
    "Commit",
    "Rollback",
    "LoadData",
]
FORBIDDEN = tuple(c for name in _STATEMENTS if (c := getattr(exp, name, None)))
# file, URL, catalog and environment access, whatever the exact function name
BLOCKED_FUNCTION = re.compile(
    r"^(read_\w+|\w+_scan|glob|query|query_table|getenv|current_setting|sniff_csv|parquet_\w+|"
    r"duckdb_\w+|pragma_\w+|load_\w+|install_\w+|httpfs\w*|which_secret|delta_\w+|iceberg_\w+)$",
    re.IGNORECASE,
)


class SqlRejected(ValueError):
    """The query is not allowed; the message says why and is safe to show (and to feed back)."""


def schema(con: duckdb.DuckDBPyConnection) -> dict[str, set[str]]:
    """Tables and views of a sandboxed dataset connection -> their column names."""
    found: dict[str, set[str]] = {}
    for table, column in con.execute(
        "SELECT table_name, column_name FROM duckdb_columns() WHERE NOT internal"
    ).fetchall():
        found.setdefault(table.lower(), set()).add(column.lower())
    return found


def check(sql: str, tables: dict[str, set[str]]) -> exp.Expression:
    """Parse and validate; returns the syntax tree or raises SqlRejected."""
    try:
        trees = [t for t in sqlglot.parse(sql, read="duckdb") if t is not None]
    except sqlglot.errors.SqlglotError as error:
        raise SqlRejected(f"Not valid SQL: {str(error).splitlines()[0][:200]}") from None
    if len(trees) != 1:
        raise SqlRejected("Send exactly one SQL statement")
    tree = trees[0]
    if not isinstance(tree, exp.Query) or tree.find(*FORBIDDEN):
        raise SqlRejected("Only a read-only SELECT query is allowed")

    ctes = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise SqlRejected("Table functions (such as read_csv) are not allowed")
        if table.args.get("db") or table.args.get("catalog"):
            raise SqlRejected(f"Use a plain table name, not {table.sql('duckdb')}")
        if table.name.lower() not in tables and table.name.lower() not in ctes:
            raise SqlRejected(f"Unknown table {table.name}; allowed: {', '.join(sorted(tables))}")
    for function in tree.find_all(exp.Func):
        name = function.name if isinstance(function, exp.Anonymous) else function.sql_name()
        if BLOCKED_FUNCTION.match(name or ""):
            raise SqlRejected(f"Function {name} is not allowed")

    known = set().union(*tables.values()) | ctes | {"*"}
    known |= {a.alias.lower() for a in tree.find_all(exp.Alias) if a.alias}
    known |= {t.alias.lower() for t in tree.find_all(exp.Table) if t.alias}
    for alias in tree.find_all(exp.TableAlias):
        known |= {c.name.lower() for c in alias.columns}
    for lam in tree.find_all(exp.Lambda):
        known |= {v.name.lower() for v in lam.expressions}
    for column in tree.find_all(exp.Column):
        if column.name.lower() not in known:
            raise SqlRejected(f"Unknown column {column.name}")
    return tree


def run(con: duckdb.DuckDBPyConnection, sql: str, timeout: float = TIMEOUT_SECONDS) -> dict:
    """Run a checked query with a row limit and a time-out. Raises SqlRejected on failure."""
    timer = threading.Timer(timeout, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(f"SELECT * FROM ({sql}) AS result LIMIT {MAX_ROWS + 1}")  # noqa: S608
        rows = cursor.fetchall()
        columns = [d[0] for d in cursor.description]
    except duckdb.InterruptException:
        raise SqlRejected(f"The query took longer than {timeout:g} seconds") from None
    except duckdb.Error as error:
        raise SqlRejected(f"The query failed: {str(error).splitlines()[0][:300]}") from None
    finally:
        timer.cancel()
    return {"columns": columns, "rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS}


def inline_policy(sql: str) -> str:
    """$policy values written as literals, for a one-off run (saved rules bind them instead)."""
    policy = get_policy().model_dump()

    def literal(match: re.Match) -> str:
        if match.group(1) not in policy:
            raise SqlRejected(f"${match.group(1)} is not a policy value")
        value = policy[match.group(1)]
        if isinstance(value, list | tuple):
            return "[" + ", ".join(repr(v) for v in value) + "]"
        return repr(value)

    return POLICY_PARAM.sub(literal, sql)
