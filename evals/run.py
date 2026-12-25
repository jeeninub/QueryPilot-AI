"""Measure QueryPilot on the 50 benchmark questions.

    python -m evals.run                 # as shipped: 2 retrieved examples
    python -m evals.run --examples 0    # without examples, to see what they add

Each run is saved to evals/results/ with every generated query, so a score can be
checked by hand.
"""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from evals.scoring import same_answer
from querypilot.config import load_settings
from querypilot.pipeline import QueryPilot

HERE = Path(__file__).parent


def load_questions() -> list[dict]:
    return json.loads((HERE / "questions.json").read_text(encoding="utf-8"))


def grade(pilot: QueryPilot, item: dict) -> dict:
    record = {"id": item["id"], "category": item["category"], "question": item["question"]}
    try:
        answer = pilot.ask(item["question"])
    except Exception as error:  # API failure: not evidence about accuracy either way
        return {
            **record,
            "outcome": "api_error",
            "detail": f"{type(error).__name__}: {error}"[:300],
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
    parser.add_argument("--workers", type=int, default=4, help="lower this if you hit rate limits")
    args = parser.parse_args()

    settings = load_settings()
    try:
        pilot = QueryPilot.from_settings(settings, examples=args.examples)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    with ThreadPoolExecutor(args.workers) as pool:
        records = list(pool.map(lambda item: grade(pilot, item), load_questions()))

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
        print(f"\nIncomplete: {outcomes['api_error']} questions hit API errors. No score saved.")
        return 1

    summary = {
        "date": date.today().isoformat(),
        "model": settings.model,
        "database": pilot.db.dialect,
        "examples": args.examples,
        "correct": outcomes["correct"],
        "total": len(records),
    }
    out = HERE / "results" / f"{settings.model}-{pilot.db.dialect}-examples{args.examples}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({**summary, "records": records}, indent=2), encoding="utf-8")
    print(
        f"\n{outcomes['correct']}/{len(records)} correct. Saved to {out.relative_to(HERE.parent)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
