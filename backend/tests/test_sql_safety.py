"""Generated SQL: everything dangerous is rejected before it runs, and blocked again if it runs."""

import duckdb
import pytest

from app.services.detect import rules_engine, sql_guard


@pytest.fixture(scope="module")
def con(synthetic):
    with rules_engine.connect(synthetic[0]) as connection:
        yield connection


@pytest.fixture(scope="module")
def tables(con):
    return sql_guard.schema(con)


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("DROP TABLE gl_lines", "read-only SELECT"),
        ("COPY gl_lines TO '/tmp/out.csv'", "read-only SELECT"),
        ("ATTACH '/tmp/other.db' AS other", "read-only SELECT"),
        ("SELECT txn_id FROM gl_lines; DROP TABLE gl_lines", "exactly one"),
        ("SELECT 1; SELECT 2", "exactly one"),
        ("SELECT * FROM read_csv('/etc/passwd')", "Table functions"),
        ("SELECT * FROM read_parquet('https://evil.example/x.parquet')", "Table functions"),
        ("SELECT * FROM '/data/parquet/1/labels.parquet'", "Unknown table"),
        ("SELECT glob('/data/*')", "glob is not allowed"),
        ("SELECT getenv('JWT_SECRET')", "getenv is not allowed"),
        ("SELECT * FROM main.gl_lines", "plain table name"),
        ("SELECT * FROM labels", "Unknown table"),
        ("SELECT password FROM gl_lines", "Unknown column"),
        ("PRAGMA database_list", "read-only SELECT"),
        ("INSTALL httpfs", "read-only SELECT"),
        ("LOAD httpfs", "read-only SELECT"),
        ("SET enable_external_access = true", "read-only SELECT"),
        ("INSERT INTO gl_lines SELECT * FROM gl_lines", "read-only SELECT"),
        ("SELEC txn_id FRM gl_lines", ""),
    ],
)
def test_dangerous_sql_is_rejected(tables, sql, reason):
    with pytest.raises(sql_guard.SqlRejected, match=reason):
        sql_guard.check(sql, tables)


def test_every_shipped_rule_passes_the_check(tables):
    for rule in rules_engine.load_rules():
        sql_guard.check(rule.sql, tables)


def test_results_are_capped(con):
    result = sql_guard.run(con, "SELECT txn_id, amount FROM gl_lines")
    assert len(result["rows"]) == sql_guard.MAX_ROWS and result["truncated"]


def test_slow_queries_are_stopped(con):
    slow = "SELECT count(*) FROM gl_lines a, gl_lines b, gl_lines c"
    with pytest.raises(sql_guard.SqlRejected, match="longer than"):
        sql_guard.run(con, slow, timeout=0.2)


def test_the_sandbox_blocks_file_access_even_without_the_check(con):
    for sql in (
        "SELECT * FROM read_csv('/etc/passwd')",
        "COPY (SELECT 1) TO '/tmp/leak.csv'",
        "SET enable_external_access = true",
    ):
        with pytest.raises(duckdb.Error):
            con.execute(sql)


def test_policy_values_are_inlined_and_unknown_ones_rejected():
    assert sql_guard.inline_policy("amount > $approval_limit") == "amount > 5000.0"
    with pytest.raises(sql_guard.SqlRejected, match="not a policy value"):
        sql_guard.inline_policy("amount > $secret_limit")
