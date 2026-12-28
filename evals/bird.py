"""Measure QueryPilot on BIRD Mini-Dev, a public text-to-SQL benchmark.

    python -m evals.bird build               # merge the 11 BIRD databases into one
    python -m evals.bird tables              # does schema search find the right tables? (no API)
    python -m evals.bird run --schema search # accuracy, tables found by schema search
    python -m evals.bird run --schema all    # accuracy, every table in the prompt

BIRD gives each question its own database. Here all of them are merged into one
with prefixed table names, so the right tables have to be found first. That is
harder than the published setting, so scores are not comparable to a leaderboard.

Data: see "Accuracy" in the README for the two downloads that go in data/bird/.
"""

import argparse
import json
import random
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path

import sqlglot
from sqlglot import exp

from evals.run import paced
from evals.scoring import same_answer
from querypilot.config import load_settings
from querypilot.database import Database, Result
from querypilot.llm import LLM, KeyRejected, ModelUnavailable, gemini
from querypilot.pipeline import QueryPilot
from querypilot.retrieval import embedding_model
from querypilot.schema_search import build_table_search

HERE = Path(__file__).parent
DATA = HERE.parent / "data" / "bird"
QUESTIONS = DATA / "mini_dev_sqlite.jsonl"
MERGED = DATA / "merged.db"
SEPARATOR = "__"
TIMEOUT = 30  # seconds, the limit BIRD uses
MAX_ROWS = 100_000
# The reference query finds nothing in the public copy of the database.
EXCLUDED = {16, 37, 44}


def load_questions() -> list[dict]:
    with QUESTIONS.open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines]


def sample(split: str) -> list[dict]:
    """10 test questions per database, and 3 others for trying out changes.

    Prompt changes are judged on `dev` only, so the `test` score stays blind.
    """
    by_db = defaultdict(list)
    for item in load_questions():
        if item["question_id"] not in EXCLUDED:
            by_db[item["db_id"]].append(item)
    picked = []
    for db_id in sorted(by_db):
        items = by_db[db_id]
        random.Random(f"bird-{db_id}").shuffle(items)
        picked += items[:10] if split == "test" else items[10:13]
    return picked


def original(db_id: str) -> Path:
    return next(DATA.rglob(f"{db_id}.sqlite"))


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def build() -> None:
    """Copy every table, with its keys and indexes, into one SQLite file."""
    MERGED.unlink(missing_ok=True)
    out = sqlite3.connect(MERGED, isolation_level=None)
    out.execute("PRAGMA journal_mode = OFF")
    for db_id in sorted({q["db_id"] for q in load_questions()}):
        out.execute("ATTACH ? AS src", (str(original(db_id)),))
        names = [
            row[0]
            for row in out.execute(
                "SELECT name FROM src.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        real = {n.lower(): n for n in names}
        for name in names:
            _copy_table(out, db_id, name, real)
        out.execute("DETACH src")
    out.execute("ANALYZE")
    count = out.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
    out.close()
    print(f"{MERGED}: {count} tables, {MERGED.stat().st_size / 1e6:.0f} MB")


def _copy_table(out: sqlite3.Connection, db_id: str, name: str, real: dict[str, str]) -> None:
    new = db_id + SEPARATOR + name
    columns = out.execute(f"PRAGMA src.table_info({quote(name)})").fetchall()
    parts = [f"{quote(c[1])} {c[2]}" for c in columns]
    primary = [quote(c[1]) for c in sorted(columns, key=lambda c: c[5]) if c[5]]
    if primary:
        parts.append(f"PRIMARY KEY ({', '.join(primary)})")
    keys = defaultdict(list)
    for key in out.execute(f"PRAGMA src.foreign_key_list({quote(name)})").fetchall():
        keys[key[0]].append(key)
    for rows in keys.values():
        target = real.get(rows[0][2].lower())
        if target is None or any(r[4] is None for r in rows):
            continue
        parts.append(
            f"FOREIGN KEY ({', '.join(quote(r[3]) for r in rows)}) REFERENCES "
            f"{quote(db_id + SEPARATOR + target)} ({', '.join(quote(r[4]) for r in rows)})"
        )
    out.execute(f"CREATE TABLE {quote(new)} ({', '.join(parts)})")
    out.execute(f"INSERT INTO {quote(new)} SELECT * FROM src.{quote(name)}")
    for i, index in enumerate(out.execute(f"PRAGMA src.index_list({quote(name)})").fetchall()):
        info = out.execute(f"PRAGMA src.index_info({quote(index[1])})").fetchall()
        if all(c[2] for c in info):
            out.execute(
                f"CREATE INDEX {quote(f'ix_{new}_{i}')} ON {quote(new)} "
                f"({', '.join(quote(c[2]) for c in info)})"
            )


def tables_used(item: dict) -> set[str]:
    """The tables in the reference query, as named in the merged database."""
    tree = sqlglot.parse_one(item["SQL"], read="sqlite")
    ctes = {c.alias.lower() for c in tree.find_all(exp.CTE)}
    names = {t.name.lower() for t in tree.find_all(exp.Table)} - ctes
    return {f"{item['db_id']}{SEPARATOR}{n}".lower() for n in names}


def ask_text(item: dict) -> str:
    """BIRD supplies a line of domain knowledge with many questions."""
    hint = item.get("evidence")
    return f"{item['question']}\nHint: {hint}" if hint else item["question"]


def measure_tables(db: Database) -> None:
    """How often schema search returns every table the reference query needs."""
    items = load_questions()
    print("| tables asked for | all needed tables found | tables shown | schema size |")
    print("|---|---|---|---|")
    for k in (4, 6, 8, 10, 12, 15):
        search = build_table_search(db, _embed, k)
        found = [search(ask_text(item)) for item in items]
        hits = sum(
            tables_used(i) <= {t.lower() for t in f} for i, f in zip(items, found, strict=True)
        )
        shown = sum(map(len, found)) / len(items)
        size = sum(len(db.schema_for(f)) for f in found) / len(items) / len(db.schema)
        print(f"| {k} | {hits}/{len(items)} ({hits / len(items):.1%}) | {shown:.1f} | {size:.0%} |")


_vectors: dict[str, list[float]] = {}


def _embed(texts: list[str]) -> list[list[float]]:
    new = [t for t in dict.fromkeys(texts) if t not in _vectors]
    if new:
        _vectors.update(zip(new, embedding_model().embed_documents(new), strict=True))
    return [_vectors[t] for t in texts]


def reference_rows(item: dict) -> Result:
    """Run BIRD's own query on the original database, opened read-only."""
    conn = sqlite3.connect(original(item["db_id"]).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        cursor = conn.execute(item["SQL"])
        return Result([c[0] for c in cursor.description], cursor.fetchall())
    finally:
        conn.close()


def grade(pilot: QueryPilot, item: dict) -> dict:
    record = {k: item[k] for k in ("question_id", "db_id", "difficulty", "question")}
    start = time.monotonic()
    try:
        answer = pilot.ask(ask_text(item))
    except Exception as error:  # API failure: says nothing about accuracy
        return {**record, "outcome": "api_error", "detail": str(error)[:300]}
    expected = reference_rows(item)
    got = answer.result
    picked = pilot.find_tables(ask_text(item))
    # BIRD's own rule: the two sets of rows are identical.
    strict = got is not None and set(got.rows) == set(expected.rows)
    # The rule used for the t-shirt questions: extra columns are fine.
    lenient = strict or (got is not None and len(got.columns) <= 8 and same_answer(expected, got))
    return {
        **record,
        "outcome": "correct" if strict else "wrong",
        "correct_ignoring_extra_columns": lenient,
        # What schema search picked, even if a refusal then led to a retry with every table.
        "tables_found": tables_used(item) <= {t.lower() for t in picked},
        "tables_shown": len(picked),
        "retried_with_all_tables": len(answer.tables) > len(picked),
        "sql": answer.sql,
        "reference": item["SQL"],
        "refusal": answer.refusal,
        "error": answer.error,
        "retries": len(answer.failed_attempts),
        "seconds": round(time.monotonic() - start, 1),
    }


def patient(llm: LLM) -> LLM:
    """Wait out a busy API instead of losing the question."""

    def call(messages):
        for pause in (10, 30, 60, 90):
            try:
                return llm(messages)
            except KeyRejected:
                raise
            except ModelUnavailable:
                time.sleep(pause)
        return llm(messages)

    return call


def run(args) -> int:
    settings = replace(load_settings(), fallback_model=None)
    if not settings.google_api_key:
        print("GOOGLE_API_KEY is not set.", file=sys.stderr)
        return 2
    db = Database(f"sqlite:///{MERGED}", (), MAX_ROWS, TIMEOUT)
    find = build_table_search(db, _embed, args.tables) if args.schema == "search" else None
    llm = patient(
        paced(gemini(settings.model, settings.google_api_key, thinking=args.thinking), args.rpm)
    )
    pilot = QueryPilot(db, llm, lambda question: [], find)

    label = f"search{args.tables}" if args.schema == "search" else "all"
    name = f"bird-{args.split}-{settings.model}-{label}-thinking-{args.thinking or 'none'}"
    out = HERE / "results" / f"{name}.json"
    unfinished = HERE / "results" / f"{name}.unfinished.json"
    done = {}
    if args.resume and unfinished.exists():
        saved = json.loads(unfinished.read_text(encoding="utf-8"))
        done = {r["question_id"]: r for r in saved if r["outcome"] != "api_error"}

    items = sample(args.split)
    with ThreadPoolExecutor(6) as pool:
        records = list(pool.map(lambda i: done.get(i["question_id"]) or grade(pilot, i), items))

    outcomes = Counter(r["outcome"] for r in records)
    if outcomes["api_error"]:
        unfinished.write_text(json.dumps(records, indent=2), encoding="utf-8")
        print(f"Incomplete: {outcomes['api_error']} API errors. Run again with --resume.")
        print(next(r["detail"] for r in records if r["outcome"] == "api_error"))
        return 1

    summary = {
        "date": date.today().isoformat(),
        "benchmark": "BIRD Mini-Dev (SQLite), 11 databases merged into one",
        "split": args.split,
        "model": settings.model,
        "schema": label,
        "thinking": args.thinking,
        "total": len(records),
        "correct": outcomes["correct"],
        "correct_ignoring_extra_columns": sum(r["correct_ignoring_extra_columns"] for r in records),
        "tables_found": sum(r["tables_found"] for r in records),
        "retried_with_all_tables": sum(r["retried_with_all_tables"] for r in records),
        "average_tables_shown": round(sum(r["tables_shown"] for r in records) / len(records), 1),
    }
    unfinished.unlink(missing_ok=True)
    out.write_text(json.dumps({**summary, "records": records}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["build", "tables", "run"])
    parser.add_argument("--schema", choices=["search", "all"], default="search")
    parser.add_argument("--tables", type=int, default=8, help="tables schema search may pick")
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument("--thinking", choices=["low", "medium", "high"])
    parser.add_argument("--rpm", type=int, default=12, help="requests per minute (free tier: 15)")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.command == "build":
        build()
    elif args.command == "tables":
        measure_tables(Database(f"sqlite:///{MERGED}", (), MAX_ROWS, TIMEOUT))
    else:
        return run(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
