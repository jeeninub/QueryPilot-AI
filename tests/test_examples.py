import re

import pytest

from evals.run import grade, load_questions
from evals.scoring import same_answer
from querypilot.database import Result
from querypilot.examples import EXAMPLES
from querypilot.pipeline import QueryPilot
from querypilot.sql_guard import check_sql

QUESTIONS = load_questions("standard") + load_questions("hard")


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e["question"][:40])
def test_example_queries_run(db, example):
    assert db.run(check_sql(example["sql"], db.dialect, db.tables)).rows


@pytest.mark.parametrize("item", [q for q in QUESTIONS if q["sql"]], ids=lambda q: str(q["id"]))
def test_benchmark_queries_have_an_answer(db, item):
    result = db.run(check_sql(item["sql"], db.dialect, db.tables))
    assert result.rows
    assert not result.truncated
    assert all(value is not None for row in result.rows for value in row)


def test_benchmark_does_not_repeat_the_examples():
    def words(text):
        return " ".join(re.findall(r"[a-z0-9]+", text.lower()))

    def flat(sql):
        return re.sub(r"\s", "", sql.lower())

    assert not {words(e["question"]) for e in EXAMPLES} & {words(q["question"]) for q in QUESTIONS}
    assert not {flat(e["sql"]) for e in EXAMPLES} & {flat(q["sql"]) for q in QUESTIONS if q["sql"]}


def test_reference_queries_score_full_marks(db):
    by_question = {q["question"]: q["sql"] or "CANNOT_ANSWER: no data" for q in QUESTIONS}
    qp = QueryPilot(db, lambda messages: by_question[messages[-1][1]], retrieve=lambda q: [])
    assert [grade(qp, q)["outcome"] for q in QUESTIONS] == ["correct"] * 75


def test_api_failure_is_not_scored_as_wrong(db):
    def broken(messages):
        raise ConnectionError("quota")

    qp = QueryPilot(db, broken, retrieve=lambda q: [])
    assert grade(qp, QUESTIONS[0])["outcome"] == "api_error"


def rows(*values):
    return Result(columns=["c"] * len(values[0]), rows=list(values))


def test_scoring():
    expected = rows(("Nike", 10), ("Levi", 5))
    assert same_answer(expected, rows(("Levi", 5), ("Nike", 10)))
    assert not same_answer(expected, rows(("Levi", 5), ("Nike", 10)), ordered=True)
    assert same_answer(expected, rows((10.001, "Nike", "x"), (5, "Levi", "y")))
    assert not same_answer(expected, rows(("Nike", 10)))
    assert not same_answer(expected, rows(("Nike", 5), ("Levi", 10)))
    assert not same_answer(rows((5,)), Result(columns=["c"], rows=[]))
