"""PIP-444. Decode a closed set of metadata fields before checking eligibility."""

import json


_FIELDS = {
    "feed": str,
    "asset": str,
    "digest": str,
    "freeze_id": str,
    "open": int,
    "close": int,
    "published": int,
    "received": int,
    "decision": int,
    "revision": int,
    "final": bool,
}


def _row(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError("duplicate metadata key")
        if key not in _FIELDS or type(value) is not _FIELDS[key]:
            raise ValueError("unexpected metadata field or type")
        if type(value) is str:
            value.encode("utf-8")  # Reject lone surrogates after JSON unescaping.
        row[key] = value
    if len(row) != len(_FIELDS):
        raise ValueError("incomplete metadata row")
    return row


def _invalid_number(_):
    raise ValueError("metadata numbers must be JSON integers")


def parse(raw):
    """Return rows in source order. Identity, timing and coverage are separate checks."""
    if type(raw) is not str:
        raise ValueError("expected JSON text")
    try:
        rows = json.loads(
            raw,
            object_pairs_hook=_row,
            parse_constant=_invalid_number,
            parse_float=_invalid_number,
        )
    except RecursionError:
        raise ValueError("excessive JSON nesting") from None
    if type(rows) is not list or not rows or any(type(row) is not dict for row in rows):
        raise ValueError("expected a nonempty JSON array of metadata rows")
    return rows


def check():
    """Run deterministic synthetic probes without opening any dataset."""
    rows = []
    for hour in range(10 * 24):
        start = 1_800_057_600 + hour * 3600
        for feed in ("sample-a", "sample-b"):
            for asset in range(7):
                rows.append({
                    "feed": feed, "asset": f"sample-{asset}",
                    "digest": f"{len(rows):064x}", "freeze_id": "synthetic-444",
                    "open": start, "close": start + 3600, "published": start + 3601,
                    "received": start + 3602, "decision": start + 3603,
                    "revision": 0, "final": True,
                })
    batch = json.dumps(rows, indent=2)
    if parse(batch) != rows:
        raise AssertionError("metadata order or content changed")
    row = dict(rows[0], final=False)
    encoded = json.dumps(row)
    if parse("[" + encoded + "]") != [row]:
        raise AssertionError("a false flag must survive parsing")

    rejected = 0

    def reject(raw):
        nonlocal rejected
        try:
            parse(raw)
        except ValueError:
            rejected += 1
        else:
            raise AssertionError(f"accepted invalid synthetic case {rejected + 1}")

    for raw in (None, [row], b"[]", "", "[", "[]", "null", "{}", "[null]", "[[]]",
                encoded, "[" + encoded + ",]", batch + "[]", "[" * 3000 + "]" * 3000):
        reject(raw)
    for name, value in row.items():
        reject(json.dumps([{k: v for k, v in row.items() if k != name}]))
        # Identical duplicate values are ambiguous even if a normal decoder keeps one.
        reject('[{' + json.dumps(name) + ':' + json.dumps(value) + ',' + encoded[1:] + ']')
        for wrong in (None, [], {}, 1.0, True, 0, "1"):
            if type(wrong) is not type(value):
                reject(json.dumps([row, {**row, name: wrong}]))
    reject(r'[{"\u0066eed":"other",' + encoded[1:] + ']')
    reject("[" + encoded.replace("sample-a", r"\ud800") + "]")
    for token in ("NaN", "Infinity", "-Infinity", "1e0", "1e999"):
        reject("[" + encoded.replace('"revision": 0', '"revision": ' + token) + "]")
    for extra in ("price", "outcome", "unknown"):
        reject(json.dumps([row, {**row, extra: None}]))
    reject(json.dumps([*rows[:-1], {**rows[-1], "received": False}]))
    return {"synthetic_rows": len(rows), "accepted_batches": 2, "rejected_batches": rejected}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, allow_nan=False))
