"""Measure QueryPilot on the benchmark questions.

    python -m evals.run                 # as shipped: 2 retrieved examples
    python -m evals.run --examples 0    # without examples, to see what they add
    python -m evals.run --set hard      # 25 harder questions
    python -m evals.run --resume        # retry only the questions that hit API errors

Each run is saved to evals/results/ with every generated query, so a score can be
checked by hand.
"""

import argparse
import json
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path

from evals.scoring import same_answer
from querypilot.config import load_settings
from querypilot.llm import LLM
from querypilot.pipeline import QueryPilot

HERE = Path(__file__).parent


QUESTION_FILES = {"standard": "questions.json", "hard": "questions_hard.json"}


def load_questions(name: str = "standard") -> list[dict]:
    return json.loads((HERE / QUESTION_FILES[name]).read_text(encoding="utf-8"))


def paced(llm: LLM, per_minute: int) -> LLM:
    """Space calls evenly so a run stays under the API's requests-per-minute limit."""
    lock = threading.Lock()
    next_slot = 0.0

    def call(messages):
        nonlocal next_slot
        with lock:
            slot = max(next_slot, time.monotonic())
            next_slot = slot + 60 / per_minute
        time.sleep(max(0.0, slot - time.monotonic()))
        return llm(messages)

    return call


def grade(pilot: QueryPilot, item: dict) -> dict:
    record = {"id": item["id"], "category": item["category"], "question": item["question"]}
    try:
        answer = pilot.ask(item["question"])
    except Exception as error:  # API failure: not evidence about accuracy either way
        return {
            **record,
            "outcome": "api_error",
            "detail": str(error)[:300],
        }

    if item["sql"] is None:
        correct = answer.refusal is not None
    else:
        correct = answer.result is not None and same_answer(
            pilot.db.run(item["sql"]), answer.result, item.get("ordered", False)
        )
    return {
        **record,
        "outcome": "correct" if correct else "wrong",
        "sql": answer.sql,
        "refusal": answer.refusal,
        "error": answer.error,
        "retries": len(answer.failed_attempts),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=int, default=2, help="examples retrieved per question")
    parser.add_argument("--set", choices=QUESTION_FILES, default="standard")
    parser.add_argument("--rpm", type=int, default=12, help="requests per minute (free tier: 15)")
    parser.add_argument("--resume", action="store_true", help="keep answers from an unfinished run")
    args = parser.parse_args()

    # No fallback: a score has to belong to one model.
    settings = replace(load_settings(), fallback_model=None)
    try:
        pilot = QueryPilot.from_settings(settings, examples=args.examples)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    pilot.llm = paced(pilot.llm, args.rpm)

    name = f"{args.set}-{settings.model}-{pilot.db.dialect}-examples{args.examples}"
    out = HERE / "results" / f"{name}.json"
    unfinished = HERE / "results" / f"{name}.unfinished.json"
    out.parent.mkdir(exist_ok=True)
    done = {}
    if args.resume and unfinished.exists():
        saved = json.loads(unfinished.read_text(encoding="utf-8"))
        done = {r["id"]: r for r in saved if r["outcome"] != "api_error"}

    with ThreadPoolExecutor(8) as pool:
        records = list(
            pool.map(
                lambda item: done.get(item["id"]) or grade(pilot, item), load_questions(args.set)
            )
        )

    outcomes = Counter(r["outcome"] for r in records)
    totals = Counter(r["category"] for r in records)
    correct = Counter(r["category"] for r in records if r["outcome"] == "correct")
    for category, total in totals.items():
        print(f"{category:16} {correct[category]:2}/{total}")
    for r in records:
        if r["outcome"] != "correct":
            print(
                f"\n[{r['outcome']}] {r['id']}. {r['question']}\n  {r.get('sql') or r.get('refusal') or r.get('error') or r.get('detail')}"
            )

    if outcomes["api_error"]:
        unfinished.write_text(json.dumps(records, indent=2), encoding="utf-8")
        print(
            f"\nIncomplete: {outcomes['api_error']} questions hit API errors, so there is no score."
        )
        print("Run again with --resume to retry only those.")
        return 1

    summary = {
        "date": date.today().isoformat(),
        "set": args.set,
        "model": settings.model,
        "database": pilot.db.dialect,
        "examples": args.examples,
        "correct": outcomes["correct"],
        "total": len(records),
    }
    unfinished.unlink(missing_ok=True)
    out.write_text(json.dumps({**summary, "records": records}, indent=2), encoding="utf-8")
    print(
        f"\n{outcomes['correct']}/{len(records)} correct. Saved to {out.relative_to(HERE.parent)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
