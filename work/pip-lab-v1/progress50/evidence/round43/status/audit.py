"""Five nested counts for the sealed anonymous window. Keep every repeat."""
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "steps/window/Plan.md": "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76",
    "steps/window/Rows.json": "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
    "steps/window/Counts.json": "a833a6975fa16a3b81689a20b6ac76b010692feadf8865e2801ce1fe5a8de2f7",
    "steps/window/Agreement.json": "724dbfd07b735e746301c99b56ace4b7a428e9979746a775c3fa114f66b2b5b6",
}
START = int(datetime(2026, 12, 29, 23, 23, tzinfo=UTC).timestamp())
END = START + 1800
MARKET = ("dex", "source", "confirmed", "covered", "same_mint", "same_pool")
FLAGS = MARKET + ("migration", "rug", "quote", "macro", "veto")


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _read():
    documents = {}
    for name, pin in SOURCES.items():
        path = ROOT / name
        _require(path.resolve() == path and path.is_relative_to(ROOT), "unexpected evidence path")
        raw = path.read_bytes()
        _require(sha256(raw).hexdigest() == pin, "changed source " + name)
        if path.suffix == ".json":
            documents[path.name] = json.loads(raw, parse_float=Decimal)
    return documents


def _time(value):
    return type(value) is int or (type(value) is Decimal and value.is_finite())


def _positive(value):
    return type(value) is int and value > 0


def _stages(row):
    _require(all(type(row.get(k)) is bool for k in FLAGS), "missing or ambiguous flag")
    _require(all(_positive(row.get(k)) for k in ("asset", "pool", "principal")), "invalid identity or size")
    at, migration = row["at"], row["migration_at"]
    _require(_time(at) and START <= at < END and (migration is None or _time(migration)), "invalid time")
    if row["quote"]:
        _require(_positive(row["amount"]) and row["amount"] == row["principal"]
                 and _positive(row["back"]), "incomplete or mismatched retained price")
    else:
        _require(row["amount"] is None and row["back"] is None, "unusable row carries a price")
    market = (all(row[k] for k in MARKET) and row["asset"] != row["pool"]
              and migration is not None and 0 <= at - migration <= 90)
    preliminary = market and row["migration"] and row["rug"]
    usable = preliminary and row["quote"]
    qualifies = usable and row["macro"] and not row["veto"]
    return True, market, preliminary, usable, qualifies


def _counts(stages):
    """Count every first exclusion once, then independently check nested totals."""
    passed = [0] * 5
    exits = [0] * 5
    for flags in stages:
        _require(len(flags) == 5 and flags[0] and all(a >= b for a, b in zip(flags, flags[1:])),
                 "stages are not nested")
        for i, value in enumerate(flags):
            passed[i] += int(value)
        exits[sum(flags) - 1] += 1
    _require(exits == [a - b for a,b in zip(passed, passed[1:] + [0])]
             and sum(exits) == passed[0], "first exclusions do not reconcile")
    return passed


def _population(rows):
    _require(type(rows) is list and rows, "missing observations")
    buckets = defaultdict(list)
    stages, priced = [], []
    for index, row in enumerate(rows):
        _require(type(row) is dict and type(row.get("i")) is int and row["i"] == index,
                 "missing or duplicate observation index")
        flags = _stages(row)
        buckets[row["principal"]].append(flags)
        stages.append(flags)
        if row["quote"]:
            priced.append((index, row["principal"], row["back"]))
    totals = _counts(stages)
    sizes = {str(k): _counts(buckets[k]) for k in sorted(buckets)}
    _require(totals == [sum(values) for values in zip(*sizes.values(), strict=True)], "missing size")
    return dict(totals=totals, sizes=sizes), priced


def proof():
    docs = _read()
    counts, receipt = docs["Counts.json"], docs["Agreement.json"]
    _require(receipt["rows"] == counts["rows"] == SOURCES["steps/window/Rows.json"]
             and receipt["counts"] == SOURCES["steps/window/Counts.json"]
             and counts["attempt"] == receipt["attempt"], "unlinked evidence")
    result, priced = _population(docs["Rows.json"])
    study = counts["study"]
    overall, guard = study["all"], study["guard"]
    _require(result["totals"] == [overall["rows"], overall["markets_verified"], guard["rows"],
                                  guard["usable"], guard["approved"]], "total mismatch")
    _require(set(study["sizes"]) == set(result["sizes"]), "size groups differ")
    for size, summary in study["sizes"].items():
        _require(result["sizes"][size][2:] == [summary["rows"], summary["usable"], summary["approved"]],
                 "preliminary counts disagree")
    _require(study["sizes"]["500000"] == study["guard50"], "50-cent subset differs")
    _require(priced == [(r["i"], r["principal"], r["back"]) for r in study["comparisons"]]
             and len(priced) == overall["usable"] == result["totals"][3]
             and sum(p == 500_000 for _, p, _ in priced) == result["sizes"]["500000"][3],
             "retained prices disagree")
    return result
