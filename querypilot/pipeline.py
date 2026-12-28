"""Question in, checked SQL and database rows out."""

import re
from dataclasses import dataclass, field

from querypilot.config import Settings
from querypilot.database import Database, QueryError, Result
from querypilot.llm import LLM, gemini
from querypilot.retrieval import Retriever, build_retriever, embedding_model
from querypilot.schema_search import TableSearch, build_table_search
from querypilot.sql_guard import UnsafeQuery, check_sql

MAX_ATTEMPTS = 3
REFUSAL = "CANNOT_ANSWER:"
SECOND_LOOK = (
    "That query ran but found nothing. Compare each filter with the values in the schema: "
    "spelling, upper or lower case, date format. If one is wrong, reply with a corrected query "
    "only. If they are all right, reply with the same query."
)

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
    tables: list[str] = field(default_factory=list)  # the tables shown to the model
    failed_attempts: list[tuple[str, str]] = field(default_factory=list)  # (sql, reason)


class QueryPilot:
    def __init__(
        self,
        db: Database,
        llm: LLM,
        retrieve: Retriever,
        find_tables: TableSearch | None = None,
    ):
        self.db = db
        self.llm = llm
        self.retrieve = retrieve
        self.find_tables = find_tables or (lambda question: db.tables)

    @classmethod
    def from_settings(cls, settings: Settings, examples: int = 2) -> "QueryPilot":
        if not settings.google_api_key:
            raise ValueError("GOOGLE_API_KEY is not set.")
        db = Database(
            settings.database_url,
            settings.allowed_tables,
            settings.max_rows,
            settings.timeout_seconds,
            settings.sample_values,
        )
        return cls(
            db=db,
            llm=gemini(
                settings.model,
                settings.google_api_key,
                settings.fallback_model,
                settings.thinking,
            ),
            retrieve=build_retriever(examples),
            find_tables=build_table_search(
                db, lambda texts: embedding_model().embed_documents(texts), settings.schema_tables
            ),
        )

    def ask(self, question: str) -> Answer:
        """Answer from the tables that look relevant, or from all of them if those fall short."""
        tables = self.find_tables(question)
        answer = self._ask(question, tables)
        if answer.refusal and len(tables) < len(self.db.tables):
            return self._ask(question, self.db.tables)
        return answer

    def _ask(self, question: str, tables: list[str]) -> Answer:
        answer = Answer(question, tables=tables)
        messages = self._first_messages(question, tables)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            reply = self.llm(messages).strip()
            if reply.startswith(REFUSAL):
                if answer.result:  # it already ran a query, so keep what that found
                    return answer
                answer.refusal = reply.removeprefix(REFUSAL).strip()
                return answer
            sql = extract_sql(reply)
            try:
                sql = check_sql(sql, self.db.dialect, self.db.tables)
                result = self.db.run(sql)
                second_look = answer.result is not None
                answer.result, answer.sql = result, sql
                if second_look or attempt == MAX_ATTEMPTS or not found_nothing(result):
                    return answer
                messages += [("ai", reply), ("human", SECOND_LOOK)]
            except (UnsafeQuery, QueryError) as error:
                answer.failed_attempts.append((sql, str(error)))
                messages += [
                    ("ai", reply),
                    ("human", f"That query failed: {error}\nReply with a corrected query only."),
                ]
        if answer.result is None:
            answer.error = answer.failed_attempts[-1][1]
        return answer

    def _first_messages(self, question: str, tables: list[str]) -> list[tuple[str, str]]:
        system = SYSTEM_PROMPT.format(
            dialect={"mysql": "MySQL", "sqlite": "SQLite"}[self.db.dialect],
            refusal=REFUSAL,
            schema=self.db.schema_for(tables),
        )
        messages = [("system", system)]
        for example in self.retrieve(question):
            messages += [("human", example["question"]), ("ai", example["sql"])]
        return [*messages, ("human", question)]


def found_nothing(result: Result) -> bool:
    """No rows, or only empty and zero values, which is what a filter that matches nothing gives."""
    return all(not value for row in result.rows for value in row)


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
