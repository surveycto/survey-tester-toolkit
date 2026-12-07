"""Project structured interviews into the evidenced console-wide CSV profile."""

import csv
from datetime import datetime
import io
from itertools import zip_longest
import warnings

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
TRAILING = ("instanceID", "formdef_version", "KEY")


def wide_column(field, path=(), code=None):
    """A column name in SurveyCTO's wide export: the field, then a choice code for a per-choice
    column (its minus sign written as _, so -91 gives field__91), then each one-based repeat index,
    outermost first (field_1_2). The same names the console-wide projection writes. The one rule
    for these names: the projection here and the saved-record comparison both call it."""
    name = field if code is None else "%s_%s" % (field, str(code).replace("-", "_"))
    return name + "".join("_%d" % int(part["index"] if isinstance(part, dict) else part) for part in path)


def zip_equal(*columns):
    """``zip`` that refuses columns of unequal length (``zip(strict=True)`` needs Python 3.10)."""
    missing = object()
    for items in zip_longest(*columns, fillvalue=missing):
        if any(item is missing for item in items):
            raise ValueError("Expected columns of equal length")
        yield items


def date_text(value, layout=None):
    """Write a date in the default layout, or in a strftime layout the session read from an export."""
    if layout:
        return value.strftime(layout)
    return f"{MONTHS[value.month - 1]} {value.day}, {value.year:04d}"


def datetime_text(value, zone, layout=None):
    """Write the clock reading in ``zone``; ``layout`` is an optional strftime pattern to imitate an export."""
    if value.utcoffset() is None:
        raise ValueError("Expected a timezone-aware datetime")
    value = value.astimezone(zone)
    if layout:
        return value.strftime(layout)
    meridiem = "PM" if value.hour >= 12 else "AM"
    return f"{date_text(value)} {value.hour % 12 or 12}:{value.minute:02d}:{value.second:02d} {meridiem}"


def check_sequential_interviews(interviews, *, unit="deviceid", start="starttime", end="endtime"):
    """Validate exclusive use of a collection unit when the generation plan requires it."""
    by_unit = {}
    for number, interview in enumerate(interviews, 1):
        resource, begins, ends = (interview.get(field) for field in (unit, start, end))
        if (not resource or not all(isinstance(t, datetime) and t.utcoffset() is not None
                                    for t in (begins, ends)) or ends.timestamp() < begins.timestamp()):
            raise ValueError(f"Invalid {unit} interview interval at record {number}")
        by_unit.setdefault(resource, []).append((begins.timestamp(), ends.timestamp(), number))
    for intervals in by_unit.values():
        previous_end, previous_number = float("-inf"), None
        for begins, ends, number in sorted(intervals):
            if begins < previous_end and ends > begins:
                raise ValueError(f"Overlapping {unit} interviews at records {previous_number} and {number}")
            if ends > previous_end:
                previous_end, previous_number = ends, number


def form_tree(fields):
    root = []
    stack = [root]
    for position, field in enumerate(fields, start=1):
        kind = field["type"]
        if kind in ("begin_group","begin_repeat","end_group","end_repeat"):
            kind = kind.replace("_", " ")
        if kind in ("end group", "end repeat"):
            stack.pop()
            continue
        node = dict(field, type=kind)
        if kind in ("begin group", "begin repeat") and not (node.get("name") or "").strip():
            # Local structural key, outside the XLSForm field-name alphabet.
            node["name"] = f"@{kind.split()[1]}-{position}"
            node["unnamed_opening"] = True
        stack[-1].append(node)
        if kind in ("begin group", "begin repeat"):
            node["children"] = []
            stack.append(node["children"])
    if len(stack) != 1:
        raise ValueError("Unclosed groups or repeats")
    return root


def project(tree, choices, interviews, zone, *, date_layout=None, datetime_layout=None):
    """Ordinary groups share their parent's record. Repeat lists distinguish [] from absence.

    ``date_layout`` and ``datetime_layout`` are optional strftime patterns; without them the default layout is kept.
    """
    interviews = list(interviews)
    layout = []
    rows = [{} for _ in interviews]

    owners = {}
    def column(header, path, indices, kind, values, **details):
        owner = path + (f" (choice {details['indicator']})" if 'indicator' in details else '')
        if header in owners:
            raise ValueError(f"Duplicate console header {header}: {owners[header]} and {owner}. Rename one of the form fields and regenerate.")
        owners[header] = owner
        layout.append(dict(header=header, path=path, indices=list(indices), type=kind, **details))
        for row, value in zip_equal(rows, values):
            row[header] = value

    def visit(nodes, contexts, indices=(), parent=""):
        for node in nodes:
            name, kind = node["name"], node["type"]
            path = f"{parent}/{name}"
            if kind == "begin group":
                visit(node["children"], contexts, indices, path)
                continue
            if kind == "note":
                continue
            values = [context.get(name) for context in contexts]
            if kind == "begin repeat":
                coded_count = node.get("repeat_count")
                if coded_count is not None and str(coded_count).strip() and node.get("unnamed_opening"):
                    warnings.warn(f"{path}: omitted count column; opening repeat has no verified export name",
                                  stacklevel=2)
                elif coded_count is not None and str(coded_count).strip():
                    column(wide_column(f"{name}_count", indices), path, indices, "repeat_count",
                           (len(value) if value is not None else "" for value in values))
                width = max((len(value) for value in values if value is not None), default=0)
                for index in range(width):
                    children = [value[index] if value and index < len(value) else {} for value in values]
                    visit(node["children"], children, (*indices, index + 1), path)
                continue
            if kind in ("start", "end", "datetime"):
                rendered = [datetime_text(value, zone, datetime_layout) if value is not None else "" for value in values]
            elif kind == "date":
                if any(isinstance(value, datetime) for value in values):
                    raise ValueError(f"Expected calendar dates at {path}")
                rendered = [date_text(value, date_layout) if value is not None else "" for value in values]
            else:
                rendered = [value if value is not None else "" for value in values]
            column(wide_column(name, indices), path, indices, kind, rendered)
            if kind.startswith("select_multiple "):
                list_name = kind.split()[1]
                # A present field with no selection has an empty set. An omitted field was irrelevant.
                selections = [set(value.split()) if name in context else None
                              for context, value in zip_equal(contexts, rendered)]
                for code in choices[list_name]:
                    column(wide_column(name, indices, code), path, indices, kind,
                           (int(code in selected) if selected is not None else "" for selected in selections),
                           indicator=code)

    column("SubmissionDate", "SubmissionDate", (), "datetime",
           (datetime_text(row["SubmissionDate"], zone, datetime_layout) for row in interviews))
    visit(tree, interviews)
    for name in TRAILING:
        column(name, name, (), "metadata", (row[name] for row in interviews))
    return layout, rows


def write_csv(path, layout, rows):
    # Quote embedded CR and LF, then replace only the writer's record terminator.
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    headers = [entry["header"] for entry in layout]

    def encode(cells):
        buffer.seek(0)
        buffer.truncate()
        writer.writerow(cells)
        return buffer.getvalue()[:-2]

    with path.open("w", encoding="utf-8", newline="") as output:
        output.write(encode(headers))
        for row in rows:
            output.write("\n")
            output.write(encode(row[name] for name in headers))


def csv_shape(path):
    """v0.4.17 (I-041): the finished CSV's data rows, columns and SHA-256, read from the file itself, so the summary
    quotes what was written rather than what was planned."""
    import hashlib
    from pathlib import Path
    path = Path(path)
    with path.open(encoding="utf-8", newline="") as stream:
        table = list(csv.reader(stream))
    return {"rows": max(len(table) - 1, 0), "columns": len(table[0]) if table else 0,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
