"""Talks to the server the way an AI app does, through an MCP client."""

import asyncio

import pytest
from mcp import Client

from querypilot.mcp_server import build_server
from querypilot.pipeline import QueryPilot


def call(db, tool, llm=None, **arguments):
    pilot = QueryPilot(db, llm, retrieve=lambda question: [])

    async def go():
        async with Client(build_server(db, lambda: pilot)) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(go())


def text(result):
    return " ".join(block.text for block in result.content)


def test_every_tool_is_marked_read_only(db):
    async def go():
        async with Client(build_server(db, lambda: None)) as client:
            return (await client.list_tools()).tools

    tools = asyncio.run(go())
    assert {t.name for t in tools} == {"list_tables", "describe_tables", "run_sql", "ask"}
    assert all(t.annotations.read_only_hint for t in tools)


def test_client_can_find_its_way_to_an_answer(db):
    tables = call(db, "list_tables").structured_content["result"]
    assert sorted(tables) == ["discounts", "t_shirts"]
    assert "pct_discount" in text(call(db, "describe_tables", tables=["discounts"]))
    result = call(db, "run_sql", sql="SELECT COUNT(*) AS n FROM discounts")
    assert result.structured_content["rows"] == [[18]]


@pytest.mark.parametrize(
    "sql",
    ["DROP TABLE discounts", "SELECT 1; DELETE FROM discounts", "SELECT * FROM sqlite_master"],
)
def test_unsafe_sql_is_refused(db, sql):
    assert call(db, "run_sql", sql=sql).is_error
    assert db.run("SELECT COUNT(*) FROM discounts").rows == [(18,)]


def test_unknown_table_is_an_error(db):
    result = call(db, "describe_tables", tables=["salaries"])
    assert result.is_error and "salaries" in text(result)


def test_ask_returns_rows_and_sql(db):
    result = call(
        db, "ask", llm=lambda m: "SELECT COUNT(*) FROM discounts", question="How many discounts?"
    )
    assert result.structured_content["answer"] == "18"
    assert "COUNT(*)" in result.structured_content["sql"]


def test_ask_reports_a_refusal(db):
    result = call(db, "ask", llm=lambda m: "CANNOT_ANSWER: no sales data", question="Sales?")
    assert result.is_error and "no sales data" in text(result)
