"""Picks the tables a question needs, for databases too big to describe in full.

Each table is described by several short texts: one for the table and one per
column. A table scores as high as its best text, so one matching column is enough
to find a wide table. Averaging would bury that column among fifty others.
"""

from collections.abc import Callable

import numpy as np

from querypilot.database import Database

Embed = Callable[[list[str]], list[list[float]]]  # must return unit-length vectors
TableSearch = Callable[[str], list[str]]


def build_table_search(db: Database, embed: Embed, k: int = 8) -> TableSearch:
    """Return a function from a question to the tables to put in the prompt."""
    if len(db.tables) <= k:
        return lambda question: db.tables

    owners, texts = [], []
    for table in db.tables:
        for text in _texts(table, db.columns[table]):
            owners.append(table)
            texts.append(text)
    vectors = np.array(embed(texts))

    def search(question: str) -> list[str]:
        closeness = vectors @ np.array(embed([question])[0])
        scores: dict[str, float] = {}
        for table, score in zip(owners, closeness, strict=True):
            scores[table] = max(score, scores.get(table, -1.0))
        best = sorted(scores, key=scores.__getitem__, reverse=True)[:k]
        return best + _connecting(best, db)

    return search


def _texts(table: str, columns: dict[str, list[str]]) -> list[str]:
    name = _words(table)
    listed = ", ".join(_words(c) for c in columns)
    return [f"{name}: {listed}"] + [
        f"{name} {_words(column)}" + (": " + ", ".join(values) if values else "")
        for column, values in columns.items()
    ]


def _connecting(chosen: list[str], db: Database) -> list[str]:
    """Tables that link two chosen ones. Their own names rarely match the question."""
    return [
        table
        for table in db.tables
        if table not in chosen and len(db.links[table] & set(chosen)) >= 2
    ]


def _words(name: str) -> str:
    return " ".join(name.replace("_", " ").split())
