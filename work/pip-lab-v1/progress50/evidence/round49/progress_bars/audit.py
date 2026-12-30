"""PIP-398. Read-only checks for a grouped display model. No source access."""
from decimal import Decimal


_MODEL = {"version", "rows", "groups", "tracks", "totals"}
_TRACK = {"asset", "pool", "principal", "groups"}
_GROUP = {"first", "last", "indices", "count", "prior", "changed", "state"}
_STATES = ("unknown", "approved", "usable", "changed", "veto", "review")
_ROW = frozenset((
    "i cycle asset pool principal at migration_at dex confirmed source same_mint same_pool "
    "covered migration rug macro veto quote quote_reason macro_reason inferred base "
    "impact_kind band side route_also exit_skipped fee amount back threshold ceiling"
).split())
_COMPARE = _ROW - {"i", "cycle", "asset", "pool", "principal", "at"}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _shape(value, keys, name):
    _require(type(value) is dict and all(type(k) is str for k in value)
             and value.keys() == keys, "Invalid " + name + " fields")


def _key(record):
    return record["asset"], record["pool"], record["principal"]


def _index(value):
    return type(value) is int and value >= 0


def _time(value):
    _require(type(value) in (int, float, Decimal), "Source times must stay numeric")
    number = Decimal(str(value))
    _require(number.is_finite(), "Invalid source time")
    return number


def _row(row, i):
    _shape(row, _ROW, "row")
    _require(all(value is None or type(value) in (str, bool, int, float, Decimal)
                 for value in row.values()), "Unexpected nested claim in a source field")
    _require(_index(row["i"]) and row["i"] == i, "Incorrect original row ID")
    _require(all(_index(row[k]) for k in ("cycle", "asset", "pool", "principal")),
             "Ambiguous source identity")
    _time(row["at"])
    if row["migration_at"] is not None:
        _time(row["migration_at"])
    _require(all(type(row[k]) is bool for k in ("dex", "quote", "veto")),
             "Market, quote and veto flags must remain explicit booleans")


def _fresh(row):
    migration = row["migration_at"]
    return migration is not None and 0 <= _time(row["at"]) - _time(migration) <= 90


def _diff(left, right):
    return {k for k in _COMPARE if type(left[k]) is not type(right[k]) or left[k] != right[k]}


def _markers(group, rows):
    """Check display integrity. The separate state reader classifies unresolved inputs."""
    fields = group["changed"]
    _require(type(fields) is list and all(type(f) is str for f in fields)
             and len(fields) == len(set(fields)) and set(fields) <= _COMPARE | {"freshness"},
             "Unexpected changed fields")
    row = rows[group["first"]]
    prior, state = group["prior"], group["state"]
    if prior is None:
        _require(not fields, "No comparison for the first row of a track")
    else:
        before = rows[prior]
        _require(set(fields) - {"freshness"} == _diff(before, row),
                 "Changed fields must remain visible in every state")
        if _fresh(before) != _fresh(row):
            _require("freshness" in fields, "Missing freshness transition")
    if state == "changed":
        _require(bool(fields), "Change label without a changed field")
    if state in ("veto", "review"):
        _require(not fields and not row["quote"], "A change or quote was hidden")
    if state == "approved":
        _require(row["veto"] is False and _fresh(row)
                 and all(row[k] is True for k in ("dex", "confirmed", "source",
                                                  "same_mint", "same_pool", "covered",
                                                  "migration", "rug", "macro")),
                 "Unsupported approval label")
    if state == "usable":
        _require(row["quote"], "Usable label without a quote")
    _require(len(group["indices"]) == 1 or (state == "veto" and not fields),
             "Only unchanged veto groups can contain more than one observation")
    if state == "veto":
        for i in group["indices"]:
            item = rows[i]
            _require(item["veto"] and not item["quote"] and _fresh(item)
                     and all(item[k] is True for k in
                             ("dex", "confirmed", "source", "same_mint", "same_pool", "covered"))
                     and not _diff(row, item), "Unverified or changed veto merged")


def _partition(groups, ids, rows, previous):
    """Check adjacency in the selected sequence without renumbering source rows."""
    _require(type(groups) is list, "Expected an ordered group list")
    offset = 0
    for group in groups:
        _shape(group, _GROUP, "group")
        indices = group["indices"]
        _require(type(indices) is list and indices and all(map(_index, indices)),
                 "Expected nonempty source ID list")
        _require(_index(group["count"]) and group["count"] == len(indices),
                 "Wrong group denominator")
        _require(_index(group["first"]) and _index(group["last"])
                 and (group["first"], group["last"]) == (indices[0], indices[-1]),
                 "Incorrect group endpoints")
        _require(indices == ids[offset:offset + len(indices)], "Hidden, reordered or repeated ID")
        offset += len(indices)
        prior = group["prior"]
        _require((prior is None or _index(prior)) and prior == previous[indices[0]],
                 "Incorrect previous observation")
        _require(type(group["state"]) is str and group["state"] in _STATES,
                 "Unknown display state")
        _markers(group, rows)
        for a, b in zip(indices, indices[1:]):
            left, right = rows[a], rows[b]
            _require(_key(left) == _key(right) and right["cycle"] == left["cycle"] + 1,
                     "Wrong market, principal or cycle")
            gap = _time(right["at"]) - _time(left["at"])
            _require(0 < gap <= 120, "Invalid repeat interval")
    _require(offset == len(ids), "Missing source observations")


def check(model):
    """Return None if the displayed counts and detail links are consistent."""
    _shape(model, _MODEL, "model")
    _require(type(model["version"]) is int and model["version"] == 1, "Wrong version")
    rows, tracks = model["rows"], model["tracks"]
    _require(type(rows) is list and type(tracks) is list, "Expected row and track lists")
    previous, members = [], {}
    for i, row in enumerate(rows):
        _row(row, i)
        ids = members.setdefault(_key(row), [])
        previous.append(ids[-1] if ids else None)
        ids.append(i)
    _partition(model["groups"], list(range(len(rows))), rows, previous)
    totals = model["totals"]
    _shape(totals, {"rows", "groups", "joined"}, "total")
    n, g = len(rows), len(model["groups"])
    _require(all(map(_index, totals.values())) and totals == dict(rows=n, groups=g, joined=n-g),
             "Incorrect source or group totals")
    _require(len(tracks) == len(members), "Incorrect track count")
    for expected, track in zip(members, tracks):
        _shape(track, _TRACK, "track")
        key = _key(track)
        _require(all(type(x) is int for x in key) and key == expected,
                 "Unknown, duplicate or reordered track")
        _partition(track["groups"], members[key], rows, previous)
