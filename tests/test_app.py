"""Slow tests: the real embedding model and the real Streamlit page."""

import pytest

pytest.importorskip("langchain_chroma")
pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

from querypilot import pipeline  # noqa: E402
from querypilot.retrieval import build_retriever  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_cache(monkeypatch):
    import streamlit as st

    st.cache_resource.clear()
    monkeypatch.setenv("DATABASE_URL", "")


def test_retrieval_finds_the_related_example():
    retrieve = build_retriever(2)
    found = [e["sql"] for e in retrieve("Revenue from Adidas shirts once discounts are taken off?")]
    assert len(found) == 2
    assert "LEFT JOIN discounts" in found[0]


def test_page_answers_a_question(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "test")
    monkeypatch.setattr(pipeline, "build_retriever", lambda k: lambda q: [])
    monkeypatch.setattr(
        pipeline, "gemini", lambda model, key: lambda messages: "SELECT COUNT(*) FROM discounts"
    )
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    page.chat_input[0].set_value("How many discounts?").run()
    assert not page.exception
    assert any("18" in m.value for m in page.markdown)
    assert "COUNT(*)" in " ".join(c.value for c in page.code)


def test_page_explains_a_missing_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    page = AppTest.from_file("../main.py", default_timeout=30).run()
    assert not page.exception
    assert "GOOGLE_API_KEY" in page.error[0].value
