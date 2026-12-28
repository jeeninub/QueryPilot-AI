import pytest

from querypilot.database import Result
from querypilot.pipeline import MAX_ATTEMPTS, QueryPilot, describe, extract_sql


class ScriptedLLM:
    """Replays fixed replies and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, messages):
        self.calls.append(list(messages))
        return self.replies.pop(0)


def pilot(db, *replies):
    llm = ScriptedLLM(*replies)
    return QueryPilot(db, llm, retrieve=lambda q: [{"question": "eg", "sql": "SELECT 1"}]), llm


def test_answer_comes_from_the_database(db):
    qp, llm = pilot(db, "```sql\nSELECT COUNT(*) FROM discounts\n```")
    answer = qp.ask("How many discounts?")
    assert answer.result.rows == [(18,)]
    system, example, example_sql, question = llm.calls[0]
    assert "'Van Huesen'" in system[1]
    assert (example, example_sql) == (("human", "eg"), ("ai", "SELECT 1"))
    assert question == ("human", "How many discounts?")


def test_database_error_is_sent_back_and_fixed(db):
    qp, llm = pilot(db, "SELECT colour FROM t_shirts", "SELECT COUNT(*) FROM t_shirts")
    answer = qp.ask("How many?")
    assert answer.result.rows == [(72,)]
    assert len(answer.failed_attempts) == 1
    assert "colour" in llm.calls[1][-1][1]


def test_unsafe_sql_never_runs(db):
    qp, _ = pilot(db, *["DROP TABLE discounts"] * MAX_ATTEMPTS)
    answer = qp.ask("Drop it")
    assert answer.result is None
    assert answer.error
    assert db.run("SELECT COUNT(*) FROM discounts").rows == [(18,)]


def test_empty_result_gets_a_second_look(db):
    wrong = "SELECT SUM(stock_quantity) FROM t_shirts WHERE color = 'Off-white'"
    right = "SELECT COUNT(*) FROM t_shirts WHERE color = 'White'"
    qp, llm = pilot(db, wrong, right)
    answer = qp.ask("White shirts?")
    assert answer.result.rows[0][0] > 0
    assert "found nothing" in llm.calls[1][-1][1]
    assert answer.failed_attempts == []


@pytest.mark.parametrize("second", ["{same}", "CANNOT_ANSWER: none", "SELECT nope FROM t_shirts"])
def test_an_answer_that_really_is_empty_is_kept(db, second):
    same = "SELECT t_shirt_id FROM t_shirts WHERE brand = 'Puma'"
    second = second.format(same=same)
    qp, llm = pilot(db, same, second, second)
    answer = qp.ask("Puma shirts?")
    assert answer.result.rows == []
    assert answer.error is None and answer.refusal is None
    assert len(llm.calls) <= MAX_ATTEMPTS


def test_refusal(db):
    qp, _ = pilot(db, "CANNOT_ANSWER: There is no sales history.")
    answer = qp.ask("Sales last month?")
    assert answer.refusal == "There is no sales history."
    assert answer.sql is None


@pytest.mark.parametrize(
    "reply",
    ["SELECT 1", "```sql\nSELECT 1\n```", "```\nSELECT 1\n```", "Here:\n```sql\nSELECT 1\n```"],
)
def test_extract_sql(reply):
    assert extract_sql(reply) == "SELECT 1"


@pytest.mark.parametrize(
    ("rows", "text"),
    [
        ([(1234,)], "1,234"),
        ([(1234.5,)], "1,234.50"),
        ([("Nike",)], "Nike"),
        # The prototype invented "54" for an empty result and reported only the
        # first of five rows. Neither can happen when the text is built from rows.
        ([], "No matching data."),
        ([(None,)], "No matching data."),
        ([(74,), (10,), (40,), (78,), (22,)], "5 rows."),
    ],
)
def test_describe(rows, text):
    assert describe(Result(columns=["x"], rows=rows)) == text
