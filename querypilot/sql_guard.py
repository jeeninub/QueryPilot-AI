"""Decides whether model-written SQL may run.

The query is parsed, not pattern-matched, and anything not known to be safe is
refused. The caller runs the SQL returned here, which is rebuilt from the parsed
tree. Comments are dropped, so MySQL's executable /*! ... */ comments cannot carry
anything past the check.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError


class UnsafeQuery(Exception):
    """The query is not a single read-only SELECT over the allowed tables."""


FORBIDDEN = (
    exp.DML,  # INSERT / UPDATE / DELETE / MERGE; SELECT is allowed separately below
    exp.DDL,
    exp.Command,
    exp.Into,
    exp.Lock,
    exp.Parameter,
    exp.SessionParameter,
    exp.PropertyEQ,
)

# Functions sqlglot has no dedicated type for. SLEEP, LOAD_FILE, GET_LOCK,
# load_extension and similar all land here, so only listed names pass.
ALLOWED_UNTYPED_FUNCTIONS = {"DATETIME", "FIELD", "JULIANDAY", "NOW", "TIME", "TOTAL"}


def check_sql(sql: str, dialect: str, tables: list[str]) -> str:
    """Return SQL that is safe to run, or raise UnsafeQuery."""
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except SqlglotError as error:
        raise UnsafeQuery(f"Could not parse the query: {error}") from error
    if len(statements) != 1:
        raise UnsafeQuery("Exactly one statement is allowed.")

    tree = statements[0]
    if not isinstance(tree, exp.Query):
        raise UnsafeQuery("Only SELECT queries are allowed.")

    allowed = {t.lower() for t in tables}
    for node in tree.walk():
        if isinstance(node, FORBIDDEN) and not isinstance(node, exp.Query):
            raise UnsafeQuery(f"{node.key.upper()} is not allowed.")
        if isinstance(node, exp.Anonymous) and node.name.upper() not in ALLOWED_UNTYPED_FUNCTIONS:
            raise UnsafeQuery(f"Function {node.name} is not allowed.")
        if isinstance(node, exp.Table):
            _check_table(node, allowed)
    return tree.sql(dialect=dialect, comments=False, pretty=True)


def _check_table(table: exp.Table, allowed: set[str]) -> None:
    if not isinstance(table.this, exp.Identifier):
        raise UnsafeQuery("Table functions are not allowed.")
    if table.db or table.catalog:
        raise UnsafeQuery(f"Table {table.sql()} is outside the allowed schema.")
    if table.name.lower() not in allowed and not _is_cte(table):
        raise UnsafeQuery(f"Table {table.name} is not allowed.")


def _is_cte(table: exp.Table) -> bool:
    """True if the name refers to a CTE that is in scope where the table is used.

    Scope matters: in WITH users AS (SELECT * FROM users), the inner `users` is
    the real table, so matching on CTE names alone would leak it.
    """
    name = table.name.lower()
    inside = None  # the CTE definition we climbed out of, if any
    node = table.parent
    while node is not None:
        if isinstance(node, exp.CTE):
            inside = node
        elif isinstance(node, exp.With):
            for cte in node.expressions:
                if cte is inside:
                    if node.recursive and cte.alias.lower() == name:
                        return True
                    break
                if cte.alias.lower() == name:
                    return True
        else:
            with_ = next((v for v in node.args.values() if isinstance(v, exp.With)), None)
            if with_ is not None and not any(cte is inside for cte in with_.expressions):
                if any(cte.alias.lower() == name for cte in with_.expressions):
                    return True
        node = node.parent
    return False
