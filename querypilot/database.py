"""Read-only access to the database, plus the schema text shown to the model."""

import sqlite3
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, make_url, text
from sqlalchemy.exc import SQLAlchemyError

from querypilot.config import DEMO_DB
from querypilot.demo_data import build_sqlite

MAX_LISTED_VALUES = 20
MAX_SAMPLE_LENGTH = 40
SAMPLES = " -- some of many values: "
SAMPLES_NOTE = (
    "Columns marked 'some of many values' hold other values too. A name missing from such a list "
    "may still be in the data, so filter on it instead of refusing.\n\n"
)


class QueryError(Exception):
    """The database rejected the query or it ran too long."""


@dataclass
class Result:
    columns: list[str]
    rows: list[tuple]
    truncated: bool = False


class Database:
    def __init__(
        self,
        url: str | None = None,
        allowed_tables: tuple[str, ...] = (),
        max_rows: int = 200,
        timeout_seconds: int = 5,
        sample_values: int = 3,
    ):
        self.max_rows = max_rows
        self.timeout_seconds = timeout_seconds
        self.sample_values = sample_values
        if url is None:
            if not DEMO_DB.exists():
                build_sqlite()
            url = f"sqlite:///{DEMO_DB}"

        parsed = make_url(url)
        self.dialect = parsed.get_backend_name()
        if self.dialect == "sqlite":
            # mode=ro: SQLite itself refuses writes, whatever SQL reaches it.
            file_uri = Path(parsed.database).resolve().as_uri() + "?mode=ro"
            self.engine = create_engine(
                "sqlite://",
                creator=lambda: sqlite3.connect(file_uri, uri=True, check_same_thread=False),
            )
        elif self.dialect == "mysql":
            self.engine = create_engine(url, pool_pre_ping=True)
            event.listen(self.engine, "connect", self._make_mysql_session_safe)
        else:
            raise ValueError(f"Unsupported database: {self.dialect}. Use MySQL or SQLite.")

        existing = inspect(self.engine).get_table_names()
        missing = set(allowed_tables) - set(existing)
        if missing:
            raise ValueError(f"ALLOWED_TABLES not found in the database: {sorted(missing)}")
        self.tables = list(allowed_tables) or existing
        self.columns: dict[str, dict[str, list[str]]] = {}  # table -> column -> listed values
        self.links: dict[str, set[str]] = {t: set() for t in self.tables}  # foreign keys, both ways
        self._described = self._describe_tables()
        self.schema = self.schema_for(self.tables)

    def _make_mysql_session_safe(self, connection, _record) -> None:
        with connection.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.execute(f"SET SESSION max_execution_time = {self.timeout_seconds * 1000}")

    def run(self, sql: str) -> Result:
        """Run one query. Callers must pass SQL that went through sql_guard."""
        try:
            with self.engine.connect() as conn:
                if self.dialect == "sqlite":
                    deadline = time.monotonic() + self.timeout_seconds
                    conn.connection.driver_connection.set_progress_handler(
                        lambda: time.monotonic() > deadline, 10_000
                    )
                # no_parameters: a literal % in LIKE must not be read as a placeholder
                cursor = conn.execution_options(no_parameters=True).exec_driver_sql(sql)
                rows = cursor.fetchmany(self.max_rows + 1)
                return Result(
                    columns=list(cursor.keys()),
                    rows=[tuple(_plain(v) for v in row) for row in rows[: self.max_rows]],
                    truncated=len(rows) > self.max_rows,
                )
        except SQLAlchemyError as error:
            raise QueryError(str(getattr(error, "orig", None) or error)) from error

    def schema_for(self, tables: list[str]) -> str:
        """The schema text of some tables, always in database order."""
        text = "\n\n".join(self._described[t] for t in self.tables if t in tables)
        return SAMPLES_NOTE + text if SAMPLES in text else text

    def _describe_tables(self) -> dict[str, str]:
        """Tables, columns, keys, and values: all of them for low-variety text columns,
        a few samples for the rest.

        The values matter: without them the model has to guess that "extra small"
        is stored as 'XS', that "Van Heusen" is stored as 'Van Huesen', or that a date
        looks like '201302'.
        """
        inspector = inspect(self.engine)
        quote = self.engine.dialect.identifier_preparer.quote
        described = {}
        with self.engine.connect() as conn:
            for table in self.tables:
                lines = [f"Table {quote(table)}"]
                self.columns[table] = {}
                primary = inspector.get_pk_constraint(table)["constrained_columns"]
                for column in inspector.get_columns(table):
                    name = column["name"]
                    line = f"  {quote(name)} {column['type']}"
                    self.columns[table][name] = []
                    if name in primary:
                        line += " PRIMARY KEY"
                    if hasattr(column["type"], "length"):
                        found = (
                            conn.execute(
                                text(
                                    f"SELECT DISTINCT {quote(name)} FROM {quote(table)} "
                                    f"WHERE {quote(name)} IS NOT NULL LIMIT {MAX_LISTED_VALUES + 1}"
                                )
                            )
                            .scalars()
                            .all()
                        )
                        if 0 < len(found) <= MAX_LISTED_VALUES:
                            found = sorted(found, key=str)
                            line += " -- values: " + ", ".join(repr(v) for v in found)
                            self.columns[table][name] = [str(v) for v in found]
                        else:
                            short = [v for v in found if 0 < len(str(v)) <= MAX_SAMPLE_LENGTH]
                            if samples := short[: self.sample_values]:
                                line += SAMPLES + ", ".join(repr(v) for v in samples)
                    lines.append(line)
                for key in inspector.get_foreign_keys(table):
                    if key["referred_table"] in self.tables:
                        self.links[table].add(key["referred_table"])
                        self.links[key["referred_table"]].add(table)
                        lines.append(
                            f"  FOREIGN KEY {', '.join(map(quote, key['constrained_columns']))} -> "
                            f"{quote(key['referred_table'])}({', '.join(map(quote, key['referred_columns']))})"
                        )
                described[table] = "\n".join(lines)
        return described


def _plain(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value
