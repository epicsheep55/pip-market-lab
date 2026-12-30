"""PIP-398. Offline view of anonymous review statuses.

build(rows) preserves original input order, times and indices. from_bytes(raw)
adds strict UTF-8 JSON parsing. Neither function can schedule, vote or grant credit.
"""
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent


def _read(name):
    file = HERE / name / "audit.py"
    if file.resolve() != file:
        raise ValueError("Unexpected module path")
    return run_path(str(file))


IDENTITY = _read("controls")
CLOCK = _read("months")
STATUS = _read("status")
AMOUNTS = _read("fees")
EVIDENCE = _read("outliers")
WIRE = _read("regimes")
FIELDS = frozenset("i cycle asset pool at".split() + list(AMOUNTS["FIELDS"]) + list(EVIDENCE["FIELDS"]))
LIMIT = (1 << 53) - 1


def _copy(rows):
    """Take a detached, scalar-only snapshot. Reject hidden metadata or lossy numbers."""
    if type(rows) is not list or not 0 < len(rows) <= WIRE["MAX_ITEMS"]:
        raise ValueError("Expected the complete, nonempty review list")
    owned = []
    for row in rows:
        if type(row) is not dict or any(type(k) is not str for k in row) or row.keys() != FIELDS:
            raise ValueError("Expected exactly the anonymous review fields")
        for k, v in row.items():
            if type(v) not in (bool, int, float, str, type(None)):
                raise ValueError("Noncanonical field type")
            if type(v) in (int, float) and not -LIMIT <= v <= LIMIT:
                raise ValueError("Number outside safe display bounds")
            if type(v) is float and k not in ("at", "migration_at"):
                raise ValueError("Expected integral count or amount")
            if type(v) is str and len(v) > 64:
                raise ValueError("Unknown status")
        owned.append(row.copy())
    return owned


def _state(status, changed, veto):
    # State is a primary caption. The quote flag and change list are independent.
    if status["approved"]:
        return "approved"
    if status["usable"]:
        return "usable"
    if not status["verified"] or status["unknown"]:
        return "unknown"
    if changed:
        return "changed"
    return "veto" if veto else "review"


def _group(ids, rows, prior, changes, states):
    groups = []
    for i in ids:
        previous = prior[i]
        if (groups and states[i] == "veto" and groups[-1]["state"] == "veto"
                and previous == groups[-1]["last"] and not changes[i]
                and CLOCK["uninterrupted"](rows[previous], rows[i])):
            group = groups[-1]
            group["last"] = i
            group["count"] += 1
            group["indices"].append(i)
        else:
            groups.append(dict(first=i, last=i, indices=[i], count=1, prior=previous,
                               changed=list(changes[i]), state=states[i]))
    return groups


def build(rows):
    """Return a lossless global view and a separate index by asset, pool and size.

    No sorting, filtering or replacement is allowed. Reject a malformed input in
    full, including a malformed row that would have belonged to a repeat group.
    """
    records = _copy(rows)
    CLOCK["validate"](records)
    prior = IDENTITY["index"](records)
    by_key = {}
    changes, ages, states = [], [], []
    for i, row in enumerate(records):
        AMOUNTS["validate"](row)
        age = CLOCK["age"](row)
        status = STATUS["flags"](row, age)
        key = IDENTITY["key"](row)
        by_key.setdefault(key, []).append(i)
        previous = prior[i]
        delta = []
        if previous is not None:
            past = records[previous]
            delta = EVIDENCE["changes"](past, row, ages[previous], age)
            delta += AMOUNTS["changes"](past, row)
        ages.append(age)
        changes.append(delta)
        states.append(_state(status, delta, row["veto"]))
    groups = _group(range(len(records)), records, prior, changes, states)
    tracks = [dict(asset=asset, pool=pool, principal=principal,
                   groups=_group(indices, records, prior, changes, states))
              for (asset, pool, principal), indices in by_key.items()]
    return dict(version=1, rows=records, groups=groups, tracks=tracks,
                totals=dict(rows=len(records),groups=len(groups),joined=len(records)-len(groups)))


def from_bytes(raw):
    """Read only supplied bytes. Duplicate keys and noncanonical numbers fail here."""
    return build(WIRE["decode"](raw))
