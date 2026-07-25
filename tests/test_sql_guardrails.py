import pytest

from knowledge_mcp.tools.sql_query import SQLGuardError, validate_query

ALLOWED = {"employees", "departments", "assets", "projects"}


def test_select_allowed():
    validate_query("SELECT name FROM employees WHERE id = 1", ALLOWED)


def test_cte_allowed():
    validate_query(
        "WITH e AS (SELECT * FROM employees) SELECT * FROM e", ALLOWED
    )


@pytest.mark.parametrize("sql", [
    "DROP TABLE employees",
    "DELETE FROM employees",
    "INSERT INTO employees VALUES (99)",
    "UPDATE employees SET name = NULL",
    "PRAGMA table_info(employees)",
    "ATTACH DATABASE \x27x.db\x27 AS x",
])
def test_write_and_meta_statements_blocked(sql):
    with pytest.raises(SQLGuardError):
        validate_query(sql, ALLOWED)


def test_multi_statement_blocked():
    with pytest.raises(SQLGuardError):
        validate_query("SELECT 1; SELECT 2", ALLOWED)


def test_table_allowlist_enforced():
    with pytest.raises(SQLGuardError):
        validate_query("SELECT * FROM salaries", ALLOWED)


def test_join_against_disallowed_table_blocked():
    with pytest.raises(SQLGuardError):
        validate_query(
            "SELECT * FROM employees JOIN salaries ON 1=1", ALLOWED
        )
