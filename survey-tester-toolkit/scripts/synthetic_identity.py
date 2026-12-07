"""Deterministic identifiers and local fictional personnel rosters for generated surveys."""

import hashlib
import json
from pathlib import Path
import uuid

DEFAULT_SEED = 0


def dataset_namespace(workbook, seed, plan, *, inputs=None):
    """Fingerprint original bytes and a resolved, path-independent JSON generation plan.

    inputs maps stable logical roles to files, such as {"village lookup": lookup_path}.
    plan should contain decisions that affect records, excluding paths, run timestamps,
    secrets, personnel values and generated identifiers.
    """
    def fingerprint(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    identity = {
        "workbook_sha256": fingerprint(workbook),
        "seed": seed,
        "plan": plan,
        "inputs": {role: fingerprint(path) for role, path in (inputs or {}).items()},
    }
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return uuid.uuid5(uuid.NAMESPACE_URL, "surveycto:synthetic-dataset:v1:" + encoded)


def record_key(namespace, index):
    """Return the console-style synthetic key for a one-based record index."""
    if type(index) is not int or index < 1:
        raise ValueError("Expected a positive integer record index")
    return "uuid:" + str(uuid.uuid5(namespace, f"record:{index}"))


def fictional_roster(namespace, rows, id_column, label_column, *, id_candidates=None,
                      numeric_ids=False, account_columns=(), account_separator=None):
    """Return fictional working rows, leaving source rows and non-personnel cells intact.

    For a constrained ID field supply the ordered admissible candidates, with the same
    types/format as the working roster needs. Unknown constraints need an explicit
    modeling decision. Configure account columns carrying login/user identifiers
    separately from columns carrying non-personnel filter attributes.
    """
    rows = list(rows)
    account_columns = tuple(account_columns)
    if not id_column or not label_column or len(set(account_columns)) != len(account_columns) or set(account_columns) & {id_column,label_column}:
        raise ValueError("Roster identity columns must be distinct")
    source_ids = [str(row[id_column]) for row in rows]
    source_labels = [str(row[label_column]) for row in rows]
    if any(not code.strip() for code in source_ids):
        raise ValueError("Expected nonblank source personnel IDs")

    def safe_code(code):
        # Compare decimal codes numerically when a numeric field treats 01 and 1 alike.
        text = str(code)
        if numeric_ids:
            return int(text)
        return text

    reserved_ids = {safe_code(code) for code in source_ids}
    reserved_labels = {label.casefold() for label in source_labels}
    stamp = namespace.hex[:12]

    def default_candidates():
        i = 1
        while True:
            yield 1_000_000 + namespace.int % 1_000_000 + i if numeric_ids else f"SYN-ENUM-{stamp}-{i:03d}"
            i += 1

    ids = iter(default_candidates() if id_candidates is None else id_candidates)
    accounts = {}
    source_accounts = {token.casefold() for row in rows for column in account_columns
                       for token in str(row[column] or "").split(account_separator) if token}

    def fictional_accounts(value):
        if not value:
            return value
        tokens = str(value).split(account_separator)
        for token in tokens:
            if not token or token in accounts:
                continue
            number = len(accounts) + 1
            candidate = f"fictional-enumerator-{stamp}-{number}@example.invalid"
            while candidate.casefold() in source_accounts or candidate in accounts.values():
                number += 1
                candidate = f"fictional-enumerator-{stamp}-{number}@example.invalid"
            accounts[token] = candidate
        return (account_separator or " ").join(accounts.get(token, token) for token in tokens)

    pairs = {}
    for index, source_id in enumerate(dict.fromkeys(source_ids), 1):
        for code in ids:
            if str(code).strip() and safe_code(code) not in reserved_ids:
                reserved_ids.add(safe_code(code))
                break
        else:
            raise ValueError("Not enough admissible fictional personnel IDs disjoint from the source")
        label = f"Fictional Enumerator {stamp}-{index:03d}"
        while label.casefold() in reserved_labels:
            label += " (synthetic)"
        reserved_labels.add(label.casefold())
        pairs[source_id] = (code, label)
    working = []
    for row in rows:
        code, label = pairs[str(row[id_column])]
        copy = dict(row)
        copy[id_column] = code
        copy[label_column] = label
        for column in account_columns:
            copy[column] = fictional_accounts(row[column])
        working.append(copy)
    return working
