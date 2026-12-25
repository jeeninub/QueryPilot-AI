"""Execution accuracy: compare what the queries return, not how they are written."""

import math
from itertools import permutations

from querypilot.database import Result


def same_answer(expected: Result, actual: Result, ordered: bool = False) -> bool:
    """True if `actual` holds the expected rows.

    Column names and column order are ignored, and extra columns are allowed
    ("which brand has the most stock?" may also return the stock). Extra or
    missing rows are not. Row order counts only when the question asks for one.
    """
    if len(expected.rows) != len(actual.rows) or actual.truncated:
        return False
    for picked in permutations(range(len(actual.columns)), len(expected.columns)):
        candidate = [tuple(row[i] for i in picked) for row in actual.rows]
        left, right = expected.rows, candidate
        if not ordered:
            left, right = sorted(left, key=_sort_key), sorted(right, key=_sort_key)
        if all(_same_row(a, b) for a, b in zip(left, right, strict=True)):
            return True
    return False


def _same_row(a: tuple, b: tuple) -> bool:
    return all(_same_value(x, y) for x, y in zip(a, b, strict=True))


def _same_value(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, abs_tol=0.01)
    return a == b


def _sort_key(row: tuple) -> list:
    return [
        (str(type(v) is str), round(v, 1) if isinstance(v, float) else v)
        if v is not None
        else ("", 0)
        for v in row
    ]
