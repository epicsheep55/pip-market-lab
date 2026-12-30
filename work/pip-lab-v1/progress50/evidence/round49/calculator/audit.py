"""Independent structural audit of an in-memory grouped display. No data sources."""
from fractions import Fraction
from math import isfinite


KEY = ("asset", "pool", "principal")
META = {"i", "at", "cycle"}
FLAGS = ("dex", "confirmed", "source", "same_mint", "same_pool", "covered")
LABELS = {"unknown", "approved", "usable", "changed", "veto", "review"}
GROUP = {"first", "last", "indices", "count", "prior", "changed", "state"}


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _fields(item, fields, name):
    _need(type(item) is dict and item.keys() == fields, "invalid " + name)


def _same(a, b):
    """Treat JSON booleans and numbers as distinct, including inside nested evidence."""
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return a.keys() == b.keys() and all(_same(v, b[k]) for k, v in a.items())
    if type(a) is list:
        return len(a) == len(b) and all(_same(v, w) for v, w in zip(a, b))
    return a == b


def _time(value):
    _need(type(value) is int or (type(value) is float and isfinite(value)), "invalid time")
    return Fraction(str(value))


def _key(row):
    return tuple(row[field] for field in KEY)


def _age_status(row):
    stamp = row["migration_at"]
    if stamp is None:
        return "unknown"
    age = _time(row["at"]) - _time(stamp)
    if age < 0:
        return "unknown"
    return "fresh" if age <= 90 else "stale"


def _changes(before, after):
    names = (before.keys() | after.keys()) - META - set(KEY)
    changed = {k for k in names if k not in before or k not in after or not _same(before[k], after[k])}
    if _age_status(before) != _age_status(after):
        changed.add("freshness")
    return changed


def _check_group(group, expected, offset, prior):
    _fields(group, GROUP, "group")
    members = group["indices"]
    _need(type(members) is list and members and all(type(i) is int for i in members), "invalid indices")
    stop = offset + len(members)
    _need(members == expected[offset:stop], "dropped, duplicated or reordered display row")
    for label, value in (("first", members[0]), ("last", members[-1]), ("count", len(members)),
                         ("prior", prior[members[0]])):
        _need(_same(group[label], value), "incorrect " + label)
    _need(type(group["state"]) is str and group["state"] in LABELS, "invalid state")
    return stop


def _check_join(rows, a, b):
    first, second = rows[a], rows[b]
    _need(_key(first) == _key(second), "merged different keys")
    _need(not _changes(first, second), "merged different evidence")
    _need(second["cycle"] == first["cycle"] + 1, "nonconsecutive cycles")
    _need(0 < _time(second["at"]) - _time(first["at"]) <= 120, "gap outside join limit")


def _partition(groups, expected, rows, prior):
    _need(type(groups) is list, "expected a group list")
    offset = 0
    for group in groups:
        offset = _check_group(group, expected, offset, prior)
        members, changed = group["indices"], group["changed"]
        _need(type(changed) is list and all(type(x) is str for x in changed)
              and len(set(changed)) == len(changed), "invalid change list")
        last = prior[members[0]]
        actual = set() if last is None else _changes(rows[last], rows[members[0]])
        _need(set(changed) == actual, "incorrect change list")
        if len(members) > 1:
            _need(group["state"] == "veto" and not actual, "joined a non-veto or changed row")
            for i in members:
                r = rows[i]
                _need(r["veto"] is True and r["quote"] is False and _age_status(r) == "fresh"
                      and all(r[f] is True for f in FLAGS),
                      "joined usable, stale or non-veto evidence")
            for a, b in zip(members, members[1:]):
                _need(prior[b] == a, "skipped a same-key row")
                _check_join(rows, a, b)
    _need(offset == len(expected), "incomplete partition")


def _validate(model):
    _fields(model, {"version", "rows", "groups", "tracks", "totals"}, "model")
    _need(_same(model["version"], 1), "unsupported version")
    rows, groups, tracks = model["rows"], model["groups"], model["tracks"]
    _need(type(rows) is list and type(tracks) is list, "invalid rows or tracks")
    by_key, prior = {}, []
    for i, row in enumerate(rows):
        _need(type(row) is dict and _same(row["i"], i), "row index mismatch")
        _need(all(type(row[k]) is int for k in (*KEY, "cycle")), "invalid ordinal")
        _time(row["at"])
        group = by_key.setdefault(_key(row), [])
        prior.append(group[-1] if group else None)
        group.append(i)
    _partition(groups, list(range(len(rows))), rows, prior)
    _need(len(tracks) == len(by_key), "track count mismatch")
    for track, (key, indices) in zip(tracks, by_key.items(), strict=True):
        _fields(track, set(KEY) | {"groups"}, "track")
        _need(all(_same(track[k], value) for k, value in zip(KEY, key)), "incorrect track order or key")
        _partition(track["groups"], indices, rows, prior)
    totals = dict(rows=len(rows), groups=len(groups), joined=len(rows)-len(groups))
    _need(_same(model["totals"], totals), "incorrect global totals")


def validate(model):
    """Check the supplied model without sorting, rewriting or consulting an external history."""
    try:
        _validate(model)
    except (TypeError, KeyError, IndexError, ArithmeticError, RecursionError):
        raise ValueError("malformed display model") from None
