"""QueryPilot as an MCP server, so Claude and other AI apps can query the database.

    python -m querypilot.mcp_server

There are two ways in. `ask` lets QueryPilot's own model write the SQL. The other
three tools let the calling app's model read the schema and write SQL itself, and
need no Gemini key. Both go through the same check and the same read-only connection.
"""

from collections.abc import Callable
from functools import cache
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from querypilot.config import Settings, load_settings
from querypilot.database import Database, QueryError, Result
from querypilot.llm import ModelUnavailable
from querypilot.pipeline import QueryPilot, describe
from querypilot.sql_guard import UnsafeQuery, check_sql

READ_ONLY = ToolAnnotations(read_only_hint=True)


def build_server(db: Database, pilot: Callable[[], QueryPilot]) -> MCPServer:
    """`pilot` is a function, so the embedding model loads only if `ask` is used."""
    server = MCPServer(
        "QueryPilot",
        instructions=(
            f"Read-only access to one {db.dialect} database. To write SQL yourself, call "
            "list_tables, then describe_tables, then run_sql. Or pass a question to ask."
        ),
    )

    @server.tool(annotations=READ_ONLY)
    def list_tables() -> list[str]:
        """List the tables that can be queried."""
        return db.tables

    @server.tool(annotations=READ_ONLY)
    def describe_tables(tables: list[str]) -> str:
        """Show the columns, types, keys and common values of the given tables."""
        unknown = sorted(set(tables) - set(db.tables))
        if unknown:
            raise ToolError(
                f"Unknown tables: {', '.join(unknown)}. Call list_tables for the names."
            )
        return db.schema_for(tables)

    @server.tool(annotations=READ_ONLY)
    def run_sql(sql: str) -> dict[str, Any]:
        """Run one SELECT query. Writes and tables outside the allowed list are refused."""
        try:
            checked = check_sql(sql, db.dialect, db.tables)
            return {"sql": checked, **_table(db.run(checked))}
        except (UnsafeQuery, QueryError) as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=READ_ONLY)
    def ask(question: str) -> dict[str, Any]:
        """Answer a plain-English question. Returns the rows and the SQL that produced them."""
        try:
            answer = pilot().ask(question)
        except (ValueError, ModelUnavailable) as error:
            raise ToolError(str(error)) from error
        if answer.refusal:
            raise ToolError(f"The data cannot answer this: {answer.refusal}")
        if answer.error:
            raise ToolError(f"No working query was found: {answer.error}")
        return {"answer": describe(answer.result), "sql": answer.sql, **_table(answer.result)}

    return server


def _table(result: Result) -> dict[str, Any]:
    return {
        "columns": result.columns,
        "rows": [list(row) for row in result.rows],
        "truncated": result.truncated,
    }


def from_settings(settings: Settings) -> MCPServer:
    db = Database(
        settings.database_url,
        settings.allowed_tables,
        settings.max_rows,
        settings.timeout_seconds,
        settings.sample_values,
    )
    return build_server(db, cache(lambda: QueryPilot.from_settings(settings)))


if __name__ == "__main__":
    from_settings(load_settings()).run()
