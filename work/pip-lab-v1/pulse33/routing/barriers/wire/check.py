"""Independent coverage waterfall and synthetic negative controls for match.py."""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
PIN = "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"


def _audit(match, rows):
    groups = defaultdict(list)
    for r in rows:
        if r["country"] == "US":
            groups[r["symbol"]].append(r)
    assert len(groups) == 8852 and all(len(v) == 1 for v in groups.values())
    out, losses, types, timing = [], Counter(), Counter(), Counter()
    for symbol, batch in groups.items():
        r, = batch
        issuer, _, label = r["name"].partition(" - ")
        # One US symbol is an independently established group in this inventory.
        # The full unpartitioned catalog is tested separately below.
        key = match(issuer, r["venue"], symbol, batch)
        if r["venue"] != "XNAS":
            assert r["provider"] == "sec" and r["kind"] == "unknown"
            losses[r["venue"]] += 1
        elif r["kind"] != "common":
            losses["non_common_or_unknown"] += 1
        elif not r["issuer_id"]:
            losses["missing_cik"] += 1
        elif r["financial_status"] != "N":
            losses["financial_status"] += 1
        elif not re.fullmatch(r"(?:Common Stock|(?:Ordinary|Common) Shares?)", label, re.I):
            losses["descriptor"] += 1
        elif "  " in issuer or issuer != issuer.strip():
            losses["name"] += 1
        else:
            expected = dict(country="US", venue="XNAS", symbol=symbol, instrument_id=r["issuer_id"])
            assert key == expected and r["etf_flag"] == r["nextshares"] == "N"
            out.append((issuer, symbol, r["issuer_id"]))
            types[r["subtype"]] += 1
            timing[r["price_kind"]] += 1
            continue
        assert key is None, symbol
    assert losses == dict(NYSE=3219, TXSE=14, CBOE=50, non_common_or_unknown=2399,
                          missing_cik=117, financial_status=321, descriptor=663, name=58)
    assert sum(losses.values()) + len(out) == 8852
    assert len(out) == len(set(out)) == len({x[2] for x in out}) == 2011
    assert types == {"common": 1765, "ordinary": 246}
    assert timing == {"reference": 1347, "none": 664}
    return dict(accepted=len(out), by_type=dict(types), excluded=dict(losses), price_context=dict(timing))


def _synthetic(match, rows):
    apple, = (r for r in rows if r["country"] == "US" and r["symbol"] == "AAPL")
    a = ("Apple Inc.", "Nasdaq", "AAPL")
    ref = dict(country="US", venue="XNAS", symbol="AAPL", instrument_id="sec:cik:0000320193")
    positives, negatives = 0, 0
    for venue in ("Nasdaq", "NASDAQ", "XNAS"):
        assert match("Apple Inc.", venue, "AAPL", rows) == ref
        positives += 1
    for name, symbol, cik in (("Advanced Micro Devices, Inc.", "AMD", "0000002488"),
                              ("Tower Semiconductor Ltd.", "TSEM", "0000928876")):
        assert match(name, "NASDAQ", symbol, rows) == dict(
            country="US", venue="XNAS", symbol=symbol, instrument_id="sec:cik:" + cik)
        positives += 1
    for tag in (("AMIAD WATER SYSTEMS LTD", "NASDAQ", "AMD"),
                ("Advanced Micro Devices, Inc.", "XTAE", "AMD"),
                ("Alphabet Inc.", "XNAS", "GOOG"), ("Alphabet Inc.", "XNAS", "GOOGL"),
                ("Alphabet Inc.", "XNAS", "GOOGM"), ("Fox Corporation", "XNAS", "FOXA"),
                ("TEVA PHARMACEUTICAL INDUSTRIES LTD", "NYSE", "TEVA")):
        assert match(*tag, rows) is None
        negatives += 1
    values = [("Apple Inc", "Apple", "APPLE INC.", " Apple Inc.", "Apple Inc. ", "Apple  Inc.",
               "Apple, Inc.", "Apple\tInc.", "Apple Inc. - Common Stock", "Ａpple Inc.", "Apple Inc.\n"),
              ("NYSE", "XNYS", "NASDAQ ", "nasdaq", "XTAE", "XNGS", "NASDAQ:AAPL"),
              ("aapl", "AAPL ", "AAP-L", "AAPL\n", "AAPＬ", "MSFT")]
    for i, cases in enumerate(values):
        for value in (*cases, None, False, [], {}, ""):
            fields = list(a)
            fields[i] = value
            assert match(*fields, [apple]) is None
            negatives += 1
    dummy = apple | {"issuer_id": "sec:cik:0000002488"}
    for altered in ([apple, apple], [apple, dummy], [dummy, apple], [apple, apple | {"venue": "NYSE"}],
                    [apple, apple | {"stale": True}], [None, apple], [], None, {}):
        assert match(*a, altered) is None
        negatives += 1
    changes = {
        "country": ["IL"], "venue": ["NYSE", "NASDAQ"], "provider": ["sec"], "source": ["import"],
        "symbol": ["MSFT"], "kind": ["unknown", "adr", "fund", "preferred", "reit", "other"],
        "subtype": ["ordinary", "unresolved", "issuer_only", []], "nextshares": ["Y"], "etf_flag": ["Y"],
        "financial_status": ["D", "H", "E"], "timing": ["Historical identifier · inactive evidence", "stale"],
        "issuer_id": ["sec:cik:0000000000", "sec:cik:000032019", "sec:cik:000032019３", "sec:cik:0000320193 "],
        "name": ["Apple Inc. - Depositary Shares", "Apple Inc. - Class A Common Stock",
                 "Apple Inc. - Ordinary Shares", "Apple Inc.  - Common Stock", "Apple Inc. - Common Stock - Series A"],
    }
    for field, values in changes.items():
        removed = apple.copy()
        del removed[field]
        for row in [removed] + [apple | {field: value} for value in (*values, None, False)]:
            assert match(*a, [row]) is None, field
            negatives += 1
    for flag in ("stale", "inactive", "historical", "suspended", "delisted", "duplicate",
                 "halted", "identity_conflict", "freshness_conflict"):
        for reason in (True, None, 0):
            assert match(*a, [apple | {flag: reason}]) is None, flag
            negatives += 1
    for edit in ({"warning": "inactive"}, {"warnings": ["halt"]}, {"blocks": ["identity"]},
                 {"status": "stale"}, {"active": 0}, {"figi": "BBG0128Y7J20"},
                 {"stage": "risk_hold"}, {"stage": "archive"}, {"issues": ["freshness_conflict"]}):
        assert match(*a, [apple | edit]) is None
        negatives += 1
    assert match(*a, [apple | dict(price=None, prior=None, asof=None)]) == ref
    return dict(positive=positives + 1, negative=negatives)


def check():
    data = (LAB / "world33/operator/Listings.json").read_bytes()
    assert sha256(data).hexdigest() == PIN
    inventory = json.loads(data)
    assert inventory["generated_utc"] == "2026-12-30T15:44:27Z" and inventory["mode"] == "observed"
    rows = inventory["rows"]
    original = deepcopy(rows)
    match = run_path(str(HERE / "match.py"))["match"]
    coverage = _audit(match, rows)
    controls = _synthetic(match, rows)
    assert rows == original
    return dict(snapshot_utc=inventory["generated_utc"], inventory=len(rows), us=8852,
                coverage=coverage, controls=controls, external_requests=0, issuer_releases_verified=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
