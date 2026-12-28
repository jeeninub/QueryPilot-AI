"""Slow tests: the real embedding model and the real Streamlit page."""

import re

import pytest

pytest.importorskip("langchain_chroma")
pytest.importorskip("streamlit")

from langchain_core.exceptions import ModelAuthenticationError  # noqa: E402
from langchain_google_genai import ChatGoogleGenerativeAI  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from page_parts import answer_line, column_names  # noqa: E402
from querypilot import pipeline  # noqa: E402
from querypilot.llm import ModelUnavailable  # noqa: E402
from querypilot.retrieval import build_retriever  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch):
    import streamlit as st

    st.cache_resource.clear()
    st.cache_data.clear()
    monkeypatch.setenv("DATABASE_URL", "")


def html(page):
    return " ".join(e.proto.body for e in page.get("html"))


def test_retrieval_finds_the_related_example():
    retrieve = build_retriever(2)
    found = [e["sql"] for e in retrieve("Revenue from Adidas shirts once discounts are taken off?")]
    assert len(found) == 2
    assert "LEFT JOIN discounts" in found[0]


def test_page_answers_a_question(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setattr(pipeline, "build_retriever", lambda k: lambda q: [])
    monkeypatch.setattr(
        pipeline, "gemini", lambda *args: lambda messages: "SELECT COUNT(*) FROM discounts"
    )
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    page.text_input[0].set_value("How many discounts?")
    page.button[0].click().run()
    assert not page.exception
    assert "<mark>18</mark>" in html(page)
    assert "COUNT(*)" in " ".join(c.value for c in page.code)


def test_stock_wall_matches_the_database(monkeypatch, db):
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setattr(pipeline, "build_retriever", lambda k: lambda q: [])
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    shown = [int(n) for n in re.findall(r"<img [^>]+>(\d+)</td>", html(page))]
    assert len(shown) == 16
    assert "<svg" not in html(page)  # st.html would silently drop it
    assert sum(shown) == db.run("SELECT SUM(stock_quantity) FROM t_shirts").rows[0][0]


def test_column_names_are_readable_and_unique():
    assert column_names(["brand", "SUM(a * b)", "AVG(a)", "brand", "stock_quantity"]) == [
        "brand",
        "result",
        "result 2",
        "brand 2",
        "stock quantity",
    ]


def test_page_shows_a_table_with_repeated_columns(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setattr(pipeline, "build_retriever", lambda k: lambda q: [])
    sql = "SELECT a.brand, b.brand FROM t_shirts a JOIN t_shirts b ON a.t_shirt_id = b.t_shirt_id"
    monkeypatch.setattr(pipeline, "gemini", lambda *args: lambda messages: sql)
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    page.text_input[0].set_value("Pairs?")
    page.button[0].click().run()
    assert not page.exception
    assert list(page.dataframe[0].value.columns) == ["brand", "brand 2"]


def test_answers_are_escaped():
    assert "<script>" not in answer_line("<script>alert(1)</script>", is_value=True)


def test_page_says_when_the_model_is_busy(monkeypatch):
    def busy(messages):
        raise ModelUnavailable("503")

    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setattr(pipeline, "build_retriever", lambda k: lambda q: [])
    monkeypatch.setattr(pipeline, "gemini", lambda *args: busy)
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    page.text_input[0].set_value("How many discounts?")
    page.button[0].click().run()
    assert not page.exception
    assert "try again" in page.error[0].value


def test_a_changed_key_is_used_without_a_restart(monkeypatch):
    keys = []

    def fake_gemini(model, key, fallback, thinking=None):
        keys.append(key)
        return lambda messages: "SELECT 1"

    monkeypatch.setattr(pipeline, "build_retriever", lambda k: lambda q: [])
    monkeypatch.setattr(pipeline, "gemini", fake_gemini)
    monkeypatch.setenv("GOOGLE_API_KEY", "old")
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    page.run()
    monkeypatch.setenv("GOOGLE_API_KEY", "new")
    page.run()
    assert keys == ["old", "new"]


def test_a_rejected_key_is_not_called_busy(monkeypatch):
    def rejected(self, *args, **kwargs):
        raise ModelAuthenticationError("401")

    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setattr(pipeline, "build_retriever", lambda k: lambda q: [])
    monkeypatch.setattr(ChatGoogleGenerativeAI, "_generate", rejected)
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    page.text_input[0].set_value("How many discounts?")
    page.button[0].click().run()
    assert not page.exception
    assert "rejected the API key" in page.error[0].value


def test_page_explains_a_missing_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    assert not page.exception
    assert "GOOGLE_API_KEY" in page.error[0].value
