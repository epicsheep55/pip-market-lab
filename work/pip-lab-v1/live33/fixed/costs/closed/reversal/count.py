"""Read-only anonymous amount audit of the sealed, closed first study."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3] / "operator" / "study"
_SEALS = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
_SOURCE = "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897"


def _require(ok):
    if not ok:
        raise ValueError("Study seal or aggregate consistency check failed")


def _read(path, digest):
    raw = path.read_bytes()
    _require(sha256(raw).hexdigest() == digest)
    return json.loads(raw)


def _key(item):
    p, s = item["position"], item["slot"]
    _require(type(p) is int and 1 <= p <= 12 and type(s) is int and 1 <= s <= 3)
    return p, s


def _index(items):
    rows = {_key(r): r for r in items}
    _require(len(rows) == len(items))
    return rows


def tests() -> dict:
    seals = _read(_ROOT / "Seals.json", _SEALS)
    files = {name: _read(_ROOT / "one" / name, digest) for name, digest in seals.items()}
    _require(files["Research.json"]["code"] == _SOURCE ==
             sha256((_ROOT / "release.py").read_bytes()).hexdigest())
    detail = files["Detail.json"]
    cycles = files["Observations.json"]["cycles"]
    previous = seals["Research.json"]
    sends = []
    for i in range(3):
        name = f"Round{i + 1}.json"
        part = files[name]
        _require(part["previous"] == previous and part["cycles"] == cycles[4*i:4*i+4])
        previous = seals[name]
        sends.extend(part["requests"])
    _require(previous == detail["terminal"] and sends == detail["requests"])
    _require([c["position"] for c in cycles] == list(range(1, 13)))
    rows = _index([dict(r, position=c["position"]) for c in cycles for r in c["rows"]])
    diag, legs = _index(detail["diagnostics"]), _index(detail["details"])
    _require(rows.keys() == diag.keys() == legs.keys())

    dispatch = defaultdict(list)
    for item in sends:
        kind = item["kind"]
        if kind == "price":
            _require(item["slot"] == 0)
            continue
        key = _key(item)
        _require(kind in ("entry", "sale") and key in rows)
        dispatch[key].append(kind)

    totals, groups = Counter(), defaultdict(Counter)
    for key, row in rows.items():
        review, item = diag[key], legs[key]
        amount, target = row["amount"], review["target_8"]
        _require(type(amount) is int and type(target) is int)
        _require(row["selected"] is True and type(row["started"]) is bool)
        assigned = row["preflight"] is True
        _require(assigned == (review["reason"] == "assigned"))
        calls = dispatch.get(key, [])
        _require(calls in ([], ["entry"], ["entry", "sale"]))
        _require(item["dispatches"] == len(calls) and (not calls or assigned))
        attempt = row["attempt"]
        if attempt is not None:
            _require(attempt["amount"] == amount and assigned)
        pair = attempt is not None and attempt["event"] == "pair"
        _require(not pair or calls == ["entry", "sale"])
        _require((item["measures"] is not None) == pair)
        counts = dict(reviews=1, repeats=int(review["reason"] == "repeat"),
                      preflight_true=int(assigned), request_entries=calls.count("entry"),
                      request_exits=calls.count("sale"), pair_events=int(pair))
        groups[amount, target].update(counts)
        totals.update(counts)
        totals["started_false_entries"] += int("entry" in calls and not row["started"])
    for kind, key in (("entry", "request_entries"), ("sale", "request_exits")):
        _require(detail["counts"].get(kind, 0) == totals[key])
    return {**totals, "fee": None, "by_tier": [
        dict(reference_raw=amount, target8_raw=target, **counts)
        for (amount, target), counts in sorted(groups.items())
    ]}
