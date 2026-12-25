"""Question in, checked SQL and database rows out."""

import re
from dataclasses import dataclass, field

from querypilot.config import Settings
from querypilot.database import Database, QueryError, Result
from querypilot.llm import LLM, gemini
from querypilot.retrieval import Retriever, build_retriever
from querypilot.sql_guard import UnsafeQuery, check_sql

MAX_ATTEMPTS = 3
REFUSAL = "CANNOT_ANSWER:"

SYSTEM_PROMPT = """You translate questions into one {dialect} SELECT query.

Rules:
- Use only the tables, columns and values in the schema below.
- Match the user's wording to the stored values listed in the schema, including misspellings.
- stock_quantity style columns hold units per row. Count units with SUM, not COUNT.
- Select only the columns the question asks for, plus the number used to rank or group them.
- Divide by 100.0, not 100, when working with percentages.
- If the question asks to change data, or the schema has no data that answers it, do not \
write a query. Reply with "{refusal}" and one short sentence saying why.
- Never refuse because a query would be complex. {dialect} supports CTEs, subqueries and window \
functions. Counts, gaps and comparisons that can be worked out from the columns are answerable.
- Otherwise reply with the SQL only. No explanation.

Schema:
{schema}"""


@dataclass
class Answer:
    question: str
    sql: str | None = None
    result: Result | None = None
    refusal: str | None = None  # why the model says the data cannot answer this
    error: str | None = None  # why every attempt failed
    failed_attempts: list[tuple[str, str]] = field(default_factory=list)  # (sql, reason)


class QueryPilot:
    def __init__(self, db: Database, llm: LLM, retrieve: Retriever):
        self.db = db
        self.llm = llm
        self.retrieve = retrieve

    @classmethod
    def from_settings(cls, settings: Settings, examples: int = 2) -> "QueryPilot":
        if not settings.google_api_key:
            raise ValueError("GOOGLE_API_KEY is not set.")
        return cls(
            db=Database(
                settings.database_url,
                settings.allowed_tables,
                settings.max_rows,
                settings.timeout_seconds,
            ),
            llm=gemini(settings.model, settings.google_api_key, settings.fallback_model),
            retrieve=build_retriever(examples),
        )

    def ask(self, question: str) -> Answer:
        answer = Answer(question)
        messages = self._first_messages(question)
        for _ in range(MAX_ATTEMPTS):
            reply = self.llm(messages).strip()
            if reply.startswith(REFUSAL):
                answer.refusal = reply.removeprefix(REFUSAL).strip()
                return answer
            sql = extract_sql(reply)
            try:
                sql = check_sql(sql, self.db.dialect, self.db.tables)
                answer.result = self.db.run(sql)
                answer.sql = sql
                return answer
            except (UnsafeQuery, QueryError) as error:
                answer.failed_attempts.append((sql, str(error)))
                messages += [
                    ("ai", reply),
                    ("human", f"That query failed: {error}\nReply with a corrected query only."),
                ]
        answer.error = answer.failed_attempts[-1][1]
        return answer

    def _first_messages(self, question: str) -> list[tuple[str, str]]:
        system = SYSTEM_PROMPT.format(
            dialect={"mysql": "MySQL", "sqlite": "SQLite"}[self.db.dialect],
            refusal=REFUSAL,
            schema=self.db.schema,
        )
        messages = [("system", system)]
        for example in self.retrieve(question):
            messages += [("human", example["question"]), ("ai", example["sql"])]
        return [*messages, ("human", question)]


def extract_sql(reply: str) -> str:
    """Take the SQL out of a Markdown code block if the model used one."""
    block = re.search(r"```(?:\w+\s)?(.*?)```", reply, re.DOTALL)
    return (block.group(1) if block else reply).strip()


def describe(result: Result) -> str:
    """One line for the user, built from the rows. The model never states a number."""
    if not result.rows or all(v is None for row in result.rows for v in row):
        return "No matching data."
    if len(result.rows) == 1 and len(result.columns) == 1:
        value = result.rows[0][0]
        return (
            f"{value:,.2f}".removesuffix(".00") if isinstance(value, (int, float)) else str(value)
        )
    if result.truncated:
        return f"Showing the first {len(result.rows)} rows."
    return f"{len(result.rows)} row{'s' if len(result.rows) != 1 else ''}."
