"""Offline three-file check of the year's 23 revenue-qualified common listings."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re

WORLD = Path(__file__).resolve().parents[3] / "world33"
PINS = {
    "operator/Listings.json": "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21",
    "sector/rows.jsonl": "039f683aec9311e03a74515bce549284954f4ae6cc95efe0fed29c55ba4b8ee6",
    "sector/sales.jsonl": "ab6b820a12e902bbec872c51afd87f94cbceeb87be7843329083bb7da47195c2",
}
PERIOD = "2026-06-30"
EXPECTED = {
    "Agriculture, forestry and fishing": "TULP",
    "Manufacturing": "ALMU FKWL FLUX FOXX IBIO INBS ISPR NEOV PDEX PLUR POCI PTN",
    "Mining": "ABAT",
    "Services": "AMST BTLN CAST EGAN GEG NTWK RSSS",
    "Transport, communications and utilities": "QNME",
    "Wholesale trade": "RAVE",
}


def _load(path):
    raw = (WORLD / path).read_bytes()
    if sha256(raw).hexdigest() != PINS[path]:
        raise ValueError("frozen input changed: " + path)
    if path.endswith(".jsonl"):
        return (json.loads(b) for b in raw.splitlines())
    return json.loads(raw)


def _key(r):
    return r["source"], r["venue"], r["symbol"], r["issuer_id"]


def _industry(sic):
    assert re.fullmatch("[0-9]{4}", sic)
    prefix = int(sic[:2])
    for lo, hi, name in (
        (1, 9, "Agriculture, forestry and fishing"), (10, 14, "Mining"),
        (20, 39, "Manufacturing"), (40, 49, "Transport, communications and utilities"),
        (50, 51, "Wholesale trade"), (70, 87, "Services"), (89, 89, "Services")
    ):
        if lo <= prefix <= hi:
            return name
    raise ValueError("unexpected industry in cohort")


def run():
    if not __debug__:
        raise RuntimeError("checks require assertions")
    eligible = {}
    seen = set()
    for sale in _load("sector/sales.jsonl"):
        cik = sale["issuer_id"]
        assert re.fullmatch(r"sec:cik:[0-9]{10}", cik) and int(cik[8:]) and cik not in seen
        seen.add(cik)
        assert sale["currency"] == "USD" and sale["period"] == PERIOD
        assert date(2026, 7, 1) <= date.fromisoformat(sale["filed"]) <= date(2026, 9, 30)
        revenue = Decimal(sale["revenue_usd"])
        assert revenue.is_finite() and revenue > 0
        assert sale["below_100m"] is (revenue < 100_000_000)
        if revenue < 100_000_000:
            eligible[cik] = sale
    assert len(seen) == 61 and len(eligible) == 23

    sectors = {}
    for row in _load("sector/rows.jsonl"):
        if row.get("issuer_id") not in eligible or row["kind"] != "common":
            continue
        assert row["status"] == "matched" and row["sector"] == _industry(row["sic"])
        assert _key(row) not in sectors
        sectors[_key(row)] = row
    assert len(sectors) == len(eligible) and {k[-1] for k in sectors} == set(eligible)

    inventory = _load("operator/Listings.json")
    grouped, skipped, listings = defaultdict(list), {}, {}
    for r in inventory["rows"]:
        if r["country"] != "US":
            continue
        if r["kind"] != "common":
            if r.get("issuer_id") in eligible:
                skipped[r["symbol"]] = r["subtype"]
            continue
        if r.get("revenue_usd") is None or not 0 < Decimal(r["revenue_usd"]) < 100_000_000:
            continue
        assert r["venue"] == "XNAS" and r["source"] == "us_directory"
        assert r["industry_basis"] == "filing"
        assert r["revenue_source"] == r["sector_source"] == "sec_fsds_2026q3"
        sec = sectors[_key(r)]
        sale = eligible[r["issuer_id"]]
        assert all(r[k] == sec[k] for k in ("sic", "sector", "filed"))
        assert r["revenue_period"] == sale["period"] and r["filed"] == sale["filed"]
        assert Decimal(r["revenue_usd"]) == Decimal(sale["revenue_usd"])
        assert r["symbol"] not in listings
        listings[r["symbol"]] = r
        grouped[r["sector"]].append(r["symbol"])
    assert {_key(r) for r in listings.values()} == sectors.keys()
    assert skipped == {"FOXXW": "warrant", "GEGGL": "debt", "NEOVW": "warrant"}
    groups = {name: sorted(grouped[name]) for name in sorted(grouped)}
    assert groups == {name: symbols.split() for name, symbols in EXPECTED.items()}
    first = [tickers[0] for tickers in groups.values()]
    assert first == ["TULP", "ALMU", "ABAT", "AMST", "QNME", "RAVE"]
    keys = [dict(country="US", venue="XNAS", symbol=t, instrument_id=listings[t]["issuer_id"])
            for t in first]
    return dict(cohort=len(listings), issuers=len(eligible), period=PERIOD,
                generated_utc=inventory["generated_utc"], groups=groups,
                selected=first, sample_keys=keys, excluded=skipped, pins=PINS.copy())


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
