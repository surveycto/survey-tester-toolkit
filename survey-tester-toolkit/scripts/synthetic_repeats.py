"""Repeat planning and structured/wide verification for offline generation."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from synthetic_console_wide import project, zip_equal

DEFAULT_OPEN_COUNT = 3


def _count(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Expected a nonnegative integer repeat count") from None
    if not number.is_finite() or number < 0 or number != number.to_integral_value():
        raise ValueError("Expected a nonnegative integer repeat count")
    return int(number)


def resolve_repeat_count(repeat_count, *, applies, evaluate=None, requested=None,
                         minimum=0, maximum=None, rng=None):
    """Return None for a skipped repeat, otherwise the admissible planned count.

    evaluate resolves a coded expression against controlling answers, without inspecting
    the repeat being counted. A requested range is a pair of inclusive bounds.
    """
    if not applies:
        return None
    low = _count(minimum)
    high = _count(maximum) if maximum is not None else None
    if high is not None and high < low:
        raise ValueError("Contradictory repeat bounds")
    coded = str(repeat_count).strip() if repeat_count is not None else ""
    if coded:
        try:
            literal = Decimal(coded)
        except InvalidOperation:
            if evaluate is None:
                raise ValueError(f"Unresolved repeat_count {coded!r}") from None
            try:
                result = _count(evaluate(coded))
            except (ValueError, KeyError, ArithmeticError) as error:
                raise ValueError(f"Unresolved repeat_count {coded!r}: {error}") from error
        else:
            result = _count(literal)
    elif isinstance(requested, (tuple, list)):
        first, last = map(_count, requested)
        first = max(first, low)
        last = last if high is None else min(last, high)
        if first > last or rng is None:
            raise ValueError("A requested repeat range needs admissible counts and a seeded random source")
        result = rng.randint(first, last)
    elif requested is not None:
        result = _count(requested)
    else:
        result = max(DEFAULT_OPEN_COUNT, low)
        if high is not None:
            result = min(result, high)
    if result < low or (high is not None and result > high):
        raise ValueError(f"Repeat count {result} is outside the form bounds")
    return result


@dataclass(frozen=True)
class RepeatMismatch:
    record_key: str
    repeat_path: str
    parent_indices: tuple
    expected: int | None
    observed: int | None

    def __str__(self):
        parent = "/".join(map(str, self.parent_indices)) or "root"
        expected = "skipped" if self.expected is None else self.expected
        observed = "skipped" if self.observed is None else self.observed
        return (f"{self.record_key} {self.repeat_path} parent={parent}: "
                f"expected {expected}, observed {observed}")


def check_repeat_counts(tree, interviews, expected_count):
    """Return all count mismatches, with one-based parent repeat indices.

    expected_count(record, parent, path, parent_indices, node) must read the workbook
    rules, ancestor relevance and controlling answers or recorded open count choice.
    It returns None for skipped and an integer (including 0) for applicable. The
    observed side counts actual lists, including entries with no populated answers.
    """
    mismatches = []
    for record in interviews:
        key = record["KEY"]

        def visit(nodes, parent, prefix, indices):
            for node in nodes:
                name = node["name"]
                path = f"{prefix}/{name}"
                if node["type"] == "begin group":
                    visit(node["children"], parent, path, indices)
                elif node["type"] == "begin repeat":
                    expected = expected_count(record, parent, path, indices, node)
                    if expected is not None:
                        expected = _count(expected)
                    entries = parent.get(name)
                    if name in parent and (not isinstance(entries, list) or
                                           any(not isinstance(item, dict) for item in entries)):
                        raise ValueError(f"{key} {path} parent={indices}: expected a list of repeat entries")
                    observed = len(entries) if entries is not None else None
                    if expected != observed:
                        mismatches.append(RepeatMismatch(key, path, indices, expected, observed))
                    if entries and expected:
                        for index, child in enumerate(entries[:expected], 1):
                            visit(node["children"], child, path, (*indices, index))

        visit(tree, record, "", ())
    return mismatches


def verify_wide_projection(path, tree, choices, interviews, zone):
    """Compare the saved CSV with the ordered projection of the checked structured records."""
    layout, expected_rows = project(tree, choices, interviews, zone)
    headers = [item["header"] for item in layout]
    with open(path, encoding="utf-8", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        if next(rows, None) != headers:
            raise ValueError("Saved CSV columns differ from the ordered structured projection")
        for actual, expected in zip_equal(rows, expected_rows):
            if len(actual) != len(headers):
                raise ValueError(f"{expected['KEY']}: saved CSV row width differs from the projection")
            for value, item in zip_equal(actual, layout):
                cell = expected[item["header"]]
                if value != (str(cell) if cell is not None else ""):
                    raise ValueError(f"{expected['KEY']} {item['path']} indices={item['indices']}: "
                                     f"saved cell {item['header']} differs from the structured projection")
