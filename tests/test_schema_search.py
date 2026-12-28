import math

import pytest
from sqlalchemy import create_engine, text

from querypilot.database import Database
from querypilot.pipeline import QueryPilot
from querypilot.schema_search import build_table_search

WORDS = ["student", "course", "grade", "invoice", "price", "city", "player", "team"]


def embed(texts):
    """Counts known words, so closeness is easy to predict without a model."""
    vectors = []
    for t in texts:
        counts = [t.lower().count(w) + 1e-6 for w in WORDS]
        size = math.sqrt(sum(c * c for c in counts))
        vectors.append([c / size for c in counts])
    return vectors


@pytest.fixture
def school(tmp_path):
    path = tmp_path / "school.db"
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as conn:
        for sql in [
            "CREATE TABLE student (id INTEGER PRIMARY KEY, full_name TEXT)",
            "CREATE TABLE course (id INTEGER PRIMARY KEY, title TEXT)",
            "CREATE TABLE enrolled (sid INTEGER REFERENCES student(id), cid INTEGER REFERENCES course(id))",
            "CREATE TABLE invoice (id INTEGER PRIMARY KEY, price REAL)",
            'CREATE TABLE venue (id INTEGER PRIMARY KEY, a TEXT, b TEXT, c TEXT, "City Name" TEXT)',
            "INSERT INTO venue VALUES (1, 'x', 'y', 'z', 'Jaipur')",
            "INSERT INTO student VALUES (1, 'A'), (2, 'B')",
        ]:
            conn.execute(text(sql))
    engine.dispose()
    return Database(f"sqlite:///{path}")


def test_small_database_is_shown_in_full(school):
    assert build_table_search(school, embed, k=5)("anything") == school.tables


def test_one_matching_column_finds_a_wide_table(school):
    assert build_table_search(school, embed, k=1)("which city?") == ["venue"]


def test_linking_table_is_added(school):
    found = build_table_search(school, embed, k=2)("student and course")
    assert found == ["student", "course", "enrolled"] or found == ["course", "student", "enrolled"]


def test_awkward_column_names_are_quoted_in_the_schema(school):
    assert "\"City Name\" TEXT -- values: 'Jaipur'" in school.schema


def test_high_variety_columns_show_samples(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'many.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE usage (month TEXT, note TEXT)"))
        for i in range(30):
            conn.execute(text(f"INSERT INTO usage VALUES ('{201301 + i}', '{'long ' * 20}{i}')"))
    engine.dispose()
    url = f"sqlite:///{tmp_path / 'many.db'}"
    schema = Database(url).schema
    assert "month TEXT -- some of many values: '201301', '201302', '201303'" in schema
    assert "long" not in schema
    assert "may still be in the data" in schema
    assert "201301" not in Database(url, sample_values=0).schema


def test_only_the_found_tables_reach_the_model(school):
    seen = []

    def llm(messages):
        seen.append(messages[0][1])
        return "SELECT COUNT(*) FROM student"

    pilot = QueryPilot(school, llm, lambda q: [], build_table_search(school, embed, k=1))
    answer = pilot.ask("how many student rows?")
    assert answer.result.rows == [(2,)]
    assert answer.tables == ["student"]
    assert "Table student" in seen[0] and "Table invoice" not in seen[0]


def test_refusal_is_retried_with_every_table(school):
    replies = ["CANNOT_ANSWER: no such table", "SELECT COUNT(*) FROM venue"]
    pilot = QueryPilot(
        school, lambda m: replies.pop(0), lambda q: [], build_table_search(school, embed, k=1)
    )
    answer = pilot.ask("student money?")
    assert answer.refusal is None
    assert answer.tables == school.tables
