"""These bypass sql_guard on purpose: the database layer must hold on its own."""

import time

import pytest

from querypilot.database import Database, QueryError


def test_writes_fail_even_without_the_guard(db):
    before = db.run("SELECT COUNT(*) FROM t_shirts").rows
    with pytest.raises(QueryError):
        db.run("DELETE FROM discounts")
    assert db.run("SELECT COUNT(*) FROM t_shirts").rows == before


def test_slow_query_is_stopped(database_url):
    db = Database(database_url, timeout_seconds=1)
    joins = ", ".join(f"t_shirts t{i}" for i in range(6))
    started = time.monotonic()
    with pytest.raises(QueryError):
        db.run(
            f"SELECT COUNT(*) FROM {joins} WHERE t0.price + t1.price + t2.price + t3.price + t4.price + t5.price = 7"
        )
    assert time.monotonic() - started < 10


def test_row_cap_is_reported(database_url):
    result = Database(database_url, max_rows=5).run("SELECT t_shirt_id FROM t_shirts")
    assert len(result.rows) == 5
    assert result.truncated


def test_percent_sign_in_like(db):
    assert db.run("SELECT DISTINCT brand FROM t_shirts WHERE brand LIKE '%Hue%'").rows == [
        ("Van Huesen",)
    ]


def test_schema_lists_stored_values_and_keys(db):
    assert "'Van Huesen'" in db.schema
    assert "'XS'" in db.schema
    assert "-> t_shirts(t_shirt_id)" in db.schema


def test_allowed_tables_limits_the_schema(database_url):
    db = Database(database_url, allowed_tables=("t_shirts",))
    assert "discounts" not in db.schema
    with pytest.raises(ValueError):
        Database(database_url, allowed_tables=("nope",))
