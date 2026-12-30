"""Aggregate-only cross-check of the closed US directory and reference supplement."""
from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import json
import re


ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    "dataset/history/rows.jsonl": "362509cb3a9cfe51e35034848a15bcd572454e2bfc71b8325cad9db86b167969",
    "dataset/history/source.json": "a066827d2997027091048af278243cc4d471352adccc3b29c7de5575b06cdf58",
    "dataset/first/rows.jsonl": "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
    "dataset/first/source.json": "02262e9fd2b79f35ee3f35948a0ed4a531733a353d5e1dc9c949b3224cac90c9",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    raw = (ROOT/path).read_bytes()
    require(sha256(raw).hexdigest() == SOURCES[path], "changed input")
    return list(map(json.loads, raw.splitlines())) if path.endswith(".jsonl") else json.loads(raw)


def previous(day):
    # Closed study's November calendar, including its stated holiday.
    day -= timedelta(days=1)
    while day.weekday() >= 5 or day == date(2026, 11, 26):
        day -= timedelta(days=1)
    return day


def price(s):
    return (type(s) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", s) is not None
            and any(d in "123456789" for d in s))


def key(row):
    return row["country"], row["venue"], row["symbol"]


def proof():
    history = read("dataset/history/rows.jsonl")
    receipt = read("dataset/history/source.json")
    inventory = read("dataset/first/rows.jsonl")
    first = read("dataset/first/source.json")
    require(receipt["status"] == "partial" and first["status"] == "ok", "coverage")
    require(len(inventory) == receipt["inventory_rows"] == first["rows"] and
            len(history) == receipt["rows"], "receipt totals")
    for suffix in ("rows.jsonl", "source.json"):
        require(receipt["hashes"]["../first/"+suffix] == SOURCES["dataset/first/"+suffix], "link")
    require(receipt["hashes"]["rows.jsonl"] == SOURCES["dataset/history/rows.jsonl"], "content")
    directory = {key(r): r for r in inventory}
    matched = {key(r) for r in history}
    require(len(directory) == len(inventory) and len(matched) == len(history), "duplicate listing")
    require(matched <= directory.keys() and len({r["security_ordinal"] for r in history}) == len(history),
            "unmatched listing or duplicate ordinal")
    require(all(r["source"] == first["source"] and r["price"] is None and
                r["price_kind"] == "none" for r in inventory), "directory price")
    stamps, prior_states = Counter(), Counter()
    for row in history:
        master = directory[key(row)]
        require(row["directory_line"] == master["line"] and
                all(row[k] == master[k] for k in ("issuer_id", "kind", "name", "subtype", "sector")), "link mismatch")
        require(row["source"] == receipt["source"] and row["volume"] is None and
                row["currency"] == "USD" and row["date_basis"] == "inferred_previous_us_session",
                "source or units")
        settlement = date.fromisoformat(row["settlement_date"])
        require(date(2026, 11, 16) <= settlement <= date(2026, 11, 30) and
                settlement.weekday() < 5 and settlement.day != 26, "settlement")
        prior_states[row["prior_status"]] += 1
        if row["price"] is None:
            require(row["price_kind"] == "none" and row["asof"] is None and
                    row["prior_status"] == "current_missing", "missing current")
        else:
            require(price(row["price"]) and row["price_kind"] == "reference" and
                    row["asof"] == previous(settlement).isoformat(), "unverified reference")
            stamps[row["asof"]] += 1
        if row["prior_status"] == "present":
            require(price(row["prior"]) and row["prior_settlement_date"] == row["asof"] and
                    row["prior_asof"] == previous(previous(settlement)).isoformat() and
                    row["prior_input_line"] < row["input_line"], "nonadjacent reference")
        else:
            require(all(row[k] is None for k in ("prior", "prior_asof", "prior_settlement_date")),
                    "unexpected prior")
    require(stamps == receipt["price_dates"] and stamps.total() == receipt["price_rows"] and
            prior_states == receipt["prior_status"] and prior_states["present"] == receipt["prior_rows"],
            "date or price totals")
    ages = {(date(2026, 12, 30)-date.fromisoformat(d)).days: n for d, n in stamps.items()}
    market = sum(r["price_kind"] in ("close", "delayed") for r in history)
    require(market == 0 and min(ages) > 7, "unexpected market or recent price")
    return dict(inventory=len(directory), rows=len(history), unique_keys=len(matched),
                duplicates=len(history)-len(matched), new_keys=len(matched-directory.keys()),
                uncovered_inventory=len(directory)-len(matched), inferred_references=stamps.total(),
                unpriced=len(history)-stamps.total(), inventory_without_reference=len(directory)-stamps.total(),
                prior_states=dict(prior_states), date_counts=dict(sorted(stamps.items())),
                reference_age_days=[min(ages), max(ages)],
                reference_older_than_7_days=sum(n for age,n in ages.items() if age > 7),
                market=market, dated_market=0, older_than_7_days=0, investable_verified=0,
                decision="Count this selective panel as historical reference coverage only.",
                disproof="Every supplement key is already in the later directory. Inferred session dates and earlier reference pairs cannot add a listing or a dated exchange mark.",
                next_test="Require source-attested trading dates, major units and listing identity before recognizing market coverage.")
