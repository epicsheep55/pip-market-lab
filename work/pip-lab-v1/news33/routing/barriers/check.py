"""Local inventory audit. Synthetic reference sets are never news events."""
from collections import Counter
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path


ROUTING = Path(__file__).resolve().parents[1]
LISTINGS = ROUTING.parents[1] / "world33/operator/Listings.json"
DIGEST = "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
SLOT = ("country", "venue", "symbol")
FIELDS = SLOT + ("instrument_id",)
OLD = "Historical identifier · inactive evidence"


def _ref(row):
    field = "issuer_id" if row["country"] == "US" else "figi"
    return {k: row[k] for k in SLOT} | {"instrument_id": row.get(field)}


def _event(*refs):
    return {"category": "filing", "listings": list(refs)}


def _key(ref):
    return tuple(ref[k] for k in FIELDS)


def _check_figi(code):
    assert re.fullmatch(r"BBG[0-9BCDFGHJKLMNPQRSTVWXYZ]{8}[0-9]", code)
    digits = "".join(str(int(c, 36) * (2 if i % 2 else 1)) for i, c in enumerate(code[:-1]))
    assert (sum(map(int, digits)) + int(code[-1])) % 10 == 0


def _audit(rows):
    us = [r for r in rows if r["country"] == "US"]
    il = [r for r in rows if r["country"] == "IL"]
    assert len({tuple(r[k] for k in SLOT) for r in rows}) == len(rows) == 11624
    assert Counter((r["venue"], r["provider"]) for r in us) == {
        ("XNAS", "nasdaq"): 5569, ("NYSE", "sec"): 3219, ("CBOE", "sec"): 50, ("TXSE", "sec"): 14}
    assert len(il) == len({r["figi"] for r in il}) == 537
    assert len({r["symbol"] for r in us} & {r["symbol"] for r in il}) == 93
    assert all(re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", r["symbol"]) for r in us + il)
    assert all("warning" not in r and "warnings" not in r for r in us + il)
    assert {(r["country"], r["venue"], r["symbol"], r["figi"]) for r in rows if r["timing"] == OLD} == {
        ("IL", "XTAE", "RADA", "BBG00Z2WSFL2"), ("CA", "XTSE", "AXU", "BBG000BB9KX2")}
    for r in il:
        assert (r["source"], r["venue"], r["exch_code"]) == ("openfigi_xtae", "XTAE", "IT")
        assert r["issuer_id"] is None and r["prior"] is None and r["prior_asof"] is None
        assert r["timing"] in (OLD, "Directory only · trading status unknown")
        ids = {r[k] for k in ("figi", "composite_figi", "shareclass_figi")}
        assert len(ids) == 3
        for code in ids:
            _check_figi(code)
    missing = []
    for r in us:
        assert r["source"] == "us_directory" and r.get("figi") is None
        if r["issuer_id"] is None:
            missing.append(r)
        else:
            assert re.fullmatch(r"sec:cik:[0-9]{10}", r["issuer_id"]) and int(r["issuer_id"][-10:])
        assert (r["prior"] is None) == (r["prior_asof"] is None)
        if r["prior"] is not None:
            assert date.fromisoformat(r["prior_asof"]) < date.fromisoformat(r["asof"])
    assert Counter((r["timing"], r["price_kind"]) for r in us) == {
        ("Older SEC reference · estimated session", "reference"): 3517,
        ("No verified market price", "none"): 5335}
    assert sum(r["prior"] is not None for r in us) == 1577
    assert max(r["asof"] for r in us if r["asof"]) == "2026-11-27"
    assert len(missing) == 1448
    assert Counter(r["subtype"] for r in us if r["kind"] == "unknown") == {
        "issuer_only": 3283, "unresolved": 23}
    assert {r["symbol"] for r in missing if r["kind"] == "unknown"} == {
        "ASML", "AXMVV", "FLEXV", "GAIN", "PSNYW"}
    ciks = Counter(r["issuer_id"] for r in us if r["issuer_id"])
    common = Counter(r["issuer_id"] for r in us if r["issuer_id"] and r["kind"] == "common")
    repeated = [sum(v > 1 for v in ids.values()) for ids in (ciks, common)]
    repeat_rows = [sum(v for v in ids.values() if v > 1) for ids in (ciks, common)]
    assert len(ciks) == 5882 and repeated == [815, 16] and repeat_rows == [2337, 33]
    eligible = [r for r in us if r["issuer_id"]] + [r for r in il if r["timing"] != OLD]
    assert len(eligible) == 7940
    codes = Counter(r["financial_status"] for r in eligible
                    if r["country"] == "US" and r["financial_status"] not in (None, "N"))
    assert codes == {"D": 352, "E": 24, "H": 14}
    return eligible, missing, dict(rows=len(rows), us=len(us), il=len(il), outside=len(rows)-len(us)-len(il),
        shared_symbols=93, us_ciks=len(ciks), repeated_ciks=repeated[0], repeated_rows=repeat_rows[0],
        repeated_common_ciks=repeated[1], repeated_common_rows=repeat_rows[1], us_unknown=3306,
        us_missing=len(missing), us_missing_by_kind=dict(Counter(r["kind"] for r in missing)),
        us_old_references=3517, us_prior=1577, il_historical=1, outside_historical=1,
        matched_us_other_status=dict(codes))


def _challenge(resolve, rows, missing):
    def reject(event, data):
        try:
            resolve(event, data)
        except ValueError:
            return
        raise AssertionError(("unexpected match", event))

    index = {(r["country"], r["symbol"]): r for r in rows if r["country"] in {"US", "IL"}}
    a, b = index["US", "AMD"], index["IL", "AMD"]
    x, y = _ref(a), _ref(b)
    assert _key(x) == ("US", "XNAS", "AMD", "sec:cik:0000002488")
    assert _key(y) == ("IL", "XTAE", "AMD", "BBG0128Y7J20")
    assert resolve(_event(x, y), rows) == [_key(y), _key(x)]
    for left, right in (("FOX", "FOXA"), ("GOOG", "GOOGL"), ("BRK-A", "BRK-B")):
        u, v = (index["US", s] for s in (left, right))
        assert u["issuer_id"] == v["issuer_id"] and u["issuer_id"]
        assert resolve(_event(_ref(u)), [u, v]) == [_key(_ref(u))]
    for r in missing:
        reject(_event(_ref(r)), [r])
        reject(_event(_ref(r) | {"instrument_id": x["instrument_id"]}), [r])
    wrong = [
        x | {"instrument_id": b["figi"]}, y | {"instrument_id": a["issuer_id"]},
        y | {"instrument_id": b["shareclass_figi"]}, y | {"instrument_id": b["composite_figi"]},
        x | {"country": "IL"}, y | {"venue": "XNAS"}, x | {"symbol": "amd"},
        x | {"symbol": " AMD"}, x | {"venue": "NASDAQ"}, x | {"instrument_id": "sec:cik:2488"},
        _ref(index["US", "T-PC"]) | {"symbol": "TPC"},
    ]
    for ref in wrong:
        reject(_event(ref), [a, b, index["US", "T-PC"], index["US", "TPC"]])
    outside = 0
    for r in rows:
        if r["country"] not in ("US", "IL"):
            reject(_event(_ref(r)), [r])
            outside += 1
        if r["timing"] == OLD:
            reject(_event(_ref(r)), [r])
            reject(_event(_ref(r)), [r | {"timing": b["timing"]}])
    for change in ({"kind": "unsupported"}, {"kind": None}, {"warning": "inactive"},
                   {"warnings": ["stale"]}, {"stale": True}, {"timing": OLD}):
        reject(_event(x), [a | change])
    reject(_event(x), [a, a])
    reject(_event(x, y), [a])
    reject(_event(x, x), [a])
    assert resolve({"category": "macro", "listings": []}, rows) == []
    return dict(amd_slots=2, isolated_sibling_pairs=3, missing_null_or_borrowed=2*len(missing),
                outside_scope=outside,
                wrong_reference=len(wrong), historical_or_relabelled=4, type_or_warning=6, ambiguous_or_missing=3)


def check():
    raw = LISTINGS.read_bytes()
    assert sha256(raw).hexdigest() == DIGEST
    snapshot = json.loads(raw)
    assert snapshot["mode"] == "observed" and snapshot["generated_utc"] == "2026-12-30T15:44:27Z"
    rows = snapshot["rows"]
    selected, missing, counts = _audit(rows)
    api = run_path(str(ROUTING / "identity.py"))
    resolve = api["resolve"]
    refs = [_ref(r) for r in selected]
    before = deepcopy(rows)
    event = _event(*refs)
    expected = sorted(map(_key, refs))
    assert resolve(event, rows) == expected
    neutral = [r | dict(price=None, prior=None, prior_asof=None, asof=None) for r in reversed(rows)]
    assert resolve(event, neutral) == expected
    descriptions = api["describe"](event, rows)
    assert [_key(d) for d in descriptions] == expected
    originals = {_key(_ref(r)): r for r in selected}
    for d in descriptions:
        r = originals[_key(d)]
        assert d["kind"] == r["kind"] and d["timing"] == r["timing"]
        assert d["kind_uncertain"] is (r["kind"] == "unknown") and d["active_verified"] is False
    kinds = Counter(r["kind"] for r in descriptions)
    assert kinds == {"common": 3589, "unknown": 3301, "other": 723, "adr": 174,
                     "preferred": 98, "fund": 52, "reit": 3}
    controls = _challenge(resolve, rows, missing)
    assert rows == before and event == _event(*(_ref(r) for r in selected))
    return counts | dict(matched=len(expected), kinds=dict(kinds), active_verified=0, synthetic=controls)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
