"""Check links and coverage, not prices or sums. References require upstream provenance.

Amounts are integer millionths of a dollar. Explicit zero still needs a source.
refundable_setup is a potential recovery, never a credit to the account.
Role labels and hashes bind reviewed material but cannot authenticate an author.
"""
from common import digest


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _hash(value):
    return (type(value) is str and len(value) == 64
            and all(c in "0123456789abcdef" for c in value))


def _digest(value):
    try:
        return digest(value)
    except (TypeError, OverflowError, RecursionError) as exc:
        raise ValueError("Invalid proof data") from exc


def _items(status):
    return ("entry_fee", "setup", "refundable_setup") + (("exit_fee",) if status == "closed" else ())


def _snapshot(row, review=False):
    omit = {"review_ref"} if review else {"costs_ref", "review_ref"}
    return _digest({key: value for key, value in row.items() if key not in omit})


def _receipt(receipts, ref, keys, role):
    _require(_hash(ref), "Missing " + role + " reference")
    obj = receipts.get(ref)
    _require(type(obj) is dict and set(obj) == keys and obj["role"] == role,
             "Missing or malformed " + role + " receipt")
    _require(_digest(obj) == ref, "Changed " + role + " receipt")
    return obj


def validate(row, receipts):
    """Raise ValueError for missing or inconsistent cost evidence. Read-only."""
    _require(type(row) is dict and type(receipts) is dict, "Expected row and receipt map")
    _require({"status", "costs_ref", "review_ref"} <= row.keys(), "Missing proof fields")
    status, costs, review = row["status"], row["costs_ref"], row["review_ref"]
    _require(status in ("missed", "open", "closed"), "Unknown state")
    if status == "missed":
        _require(costs is None and review is None, "Missed case cannot claim a receipt")
        return
    _require({"id", "rule", "signal", "signal_ref", "entry", "entry_ref",
              "before", "after_entry", "after", "exit", "exit_ref"} <= row.keys(),
             "Incomplete receipt target")
    refs = [row["signal_ref"], row["entry_ref"]]
    if status == "closed":
        refs.append(row["exit_ref"])
    else:
        _require(review is None and row["exit_ref"] is None, "Open case must be entry only")
    _require(all(map(_hash, refs)) and costs not in refs and review not in refs,
             "Separate record references required")
    proof = _receipt(receipts, costs, {"role", "record", "items"}, "costs")
    _require(proof["record"] == _snapshot(row), "Costs belong to a different record")
    items = proof["items"]
    _require(type(items) is dict and set(items) == set(_items(status)), "Incomplete cost coverage")
    for key, item in items.items():
        _require(type(item) is dict and set(item) == {"amount", "source"}
                 and type(item["amount"]) is int and item["amount"] >= 0
                 and _hash(item["source"]) and item["source"] not in (costs, review),
                 "Unknown or untraceable " + key)
    if status == "closed":
        _require(review != costs, "Independent review required")
        signoff = _receipt(receipts, review, {"role", "record", "costs_ref", "confirmed"}, "evidence")
        _require(signoff["record"] == _snapshot(row, review=True)
                 and signoff["costs_ref"] == costs and signoff["confirmed"] is True,
                 "Missing independent confirmation for this cost record")


def examples(row):
    """Synthetic fixtures only. Replace the test row's two references in place."""
    row["costs_ref"] = row["review_ref"] = None
    if row["status"] == "missed":
        return {}
    record = _snapshot(row)
    items = {key: dict(amount=0, source=digest(["synthetic", record, key]))
             for key in _items(row["status"])}
    costs = dict(role="costs", record=record, items=items)
    row["costs_ref"] = digest(costs)
    result = {row["costs_ref"]: costs}
    if row["status"] == "closed":
        review = dict(role="evidence", record=_snapshot(row, review=True),
                      costs_ref=row["costs_ref"], confirmed=True)
        row["review_ref"] = digest(review)
        result[row["review_ref"]] = review
    return result
