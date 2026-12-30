"""Independent exact-scope controls using a pinned local stock inventory only."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
INVENTORY = HERE.parents[3] / "world33" / "operator" / "Listings.json"
MATCH = HERE.parents[1] / "barriers" / "wire" / "match.py"
COMPANIES = {
    "AAPL": ("Apple Inc.", "sec:cik:0000320193"),
    "AMD": ("Advanced Micro Devices, Inc.", "sec:cik:0000002488"),
    "MSFT": ("Microsoft Corporation", "sec:cik:0000789019"),
    "TSEM": ("Tower Semiconductor Ltd.", "sec:cik:0000928876"),
}


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def frozen():
    raw = INVENTORY.read_bytes()
    need(sha256(raw).hexdigest() ==
         "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21", "inventory changed")
    source = json.loads(raw)
    need(source["mode"] == "observed" and len(source["rows"]) == 11624, "unexpected inventory")
    return source["rows"]


def sample(rows, country, symbol):
    value, = [r for r in rows if (r["country"], r["symbol"]) == (country, symbol)]
    return value


def exact(code, cik):
    return dict(country="US", venue="XNAS", symbol=code, instrument_id=cik)


def observed(rows):
    plain = [r for r in rows if r["country"] == "US" and r["kind"] == "common"
             and r["financial_status"] == "N" and r["issuer_id"]]
    names = Counter(r["name"].partition(" - ")[0] for r in plain)
    repeats = sum(n > 1 for n in names.values())
    need((len(plain), len(names), repeats) == (2732, 2716, 15), "repeated names")
    need(sum(n for n in names.values() if n > 1) == 31, "shared names")
    return dict(rows=len(rows), common_with_normal_status_and_cik=len(plain),
                repeated_names=repeats, associated_rows=31)


def nominal(match, rows):
    actual = 0
    for symbol, (name, cik) in COMPANIES.items():
        for venue in ("XNAS", "NASDAQ", "Nasdaq"):
            result = match(name, venue, symbol, rows)
            need(result == exact(symbol, cik), "missed exact reference " + symbol + " " + venue)
            actual += 1
    for symbol in ("AMD", "TSEM"):
        local = sample(rows, "IL", symbol)
        us = sample(rows, "US", symbol)
        name, cik = COMPANIES[symbol]
        need(match(name, "XTAE", symbol, rows) is None and match(local["name"], "XNAS", symbol, rows) is None,
             "cross-market substitution")
        need(match(name, "XNAS", symbol, [local]) is None, "invented US listing")
        need(match(name, "XNAS", symbol, [local, us]) == exact(symbol, cik), "market scope lost")
    for code in ("GOOG", "GOOGL", "BATRA", "BATRK", "ONCY", "AMST", "LGHL", "SHY", "AAAP", "TEVA"):
        r = sample(rows, "US", code)
        need(match(r["name"].partition(" - ")[0], r["venue"], code, rows) is None, "unsupported " + code)
    return dict(exact_controls=actual, cross_market_controls=8, unqualified_controls=10)


def references(match, rows):
    issuer, _ = COMPANIES["AMD"]
    row = sample(rows, "US", "AMD")
    controls = [
        ("Advanced Micro Devices Inc.", "XNAS", "AMD"),
        ("Advanced Micro Devices, Inc", "XNAS", "AMD"),
        ("Advanced Micro Devices", "XNAS", "AMD"),
        (issuer.upper(), "XNAS", "AMD"),
        (issuer.lower(), "XNAS", "AMD"),
        (issuer + " ", "XNAS", "AMD"),
        (" " + issuer, "XNAS", "AMD"),
        (issuer.replace(" ", "  "), "XNAS", "AMD"),
        (issuer.replace("A", "А"), "XNAS", "AMD"),
        (issuer.replace(" ", "\u00a0"), "XNAS", "AMD"),
        (row["name"], "XNAS", "AMD"),
        (issuer, "New York Stock Exchange", "AMD"),
        (issuer, "nasdaq", "AMD"), (issuer, "NASDAQ:", "AMD"),
        (issuer, "NYSE", "AMD"), (issuer, "XNAS ", "AMD"),
        (issuer, "XNAS", "AMＤ"), (issuer, "XNAS", "AMＤ".lower()),
        (issuer, "XNAS", "AMD."), (issuer, "XNAS", "AMD\n"),
        (issuer, "XNAS", "amd"), (issuer, "XNAS", "AMZN"),
        (issuer, "XNAS", "AMD:US"), ("Amiad Water Systems Ltd.", "XNAS", "AMD"),
    ]
    for field in range(3):
        for bad in (None, False, 0, [], {}, "", " "):
            args = [issuer, "XNAS", "AMD"]
            args[field] = bad
            controls.append(tuple(args))
    for i, tag in enumerate(controls):
        need(match(*tag, [row]) is None, "unsafe input " + str(i))
    return len(controls)


def altered_rows(match, rows):
    name, cik = COMPANIES["AAPL"]
    original = sample(rows, "US", "AAPL")
    changes = {
        "source": ("other", None), "provider": ("sec", None), "country": ("IL", "us", None),
        "venue": ("XTAE", "NASDAQ", None), "symbol": ("aapl", "AAPL ", None),
        "kind": ("unknown", "adr", "fund", None), "subtype": ("ordinary", "adr", "unknown", None),
        "timing": (None, "Historical identifier", "Fresh", "Inactive"),
        "financial_status": ("D", "E", "H", "n", True, None),
        "etf_flag": ("Y", None), "nextshares": ("Y", None),
        "issuer_id": (None, True, 320193, [], "sec:cik:0000000000", "sec:cik:320193",
                      "sec:cik:00003201930", "sec:cik:0000320193\n", "sec:cik:000032019３",
                      "sec:CIK:0000320193", "other:cik:0000320193", " " + cik),
        "name": (name, name + " - ", name + " - Common Stock - X",
                 name + " - Class B Common Stock", name + " - ADR", name + " - Common Stock Options",
                 name + " - Ordinary Shares", name + "  - Common Stock", None),
    }
    tested = 0
    for field, alternatives in changes.items():
        for value in alternatives:
            changed = original | {field: value}
            need(match(name, "XNAS", "AAPL", [changed]) is None, field + " accepted " + repr(value))
            tested += 1
    return tested


def duplicates(match, rows):
    name, cik = COMPANIES["AAPL"]
    original = sample(rows, "US", "AAPL")
    variants = (
        {}, {"issuer_id": COMPANIES["AMD"][1]}, {"name": "Second Company - Common Stock"},
        {"financial_status": "D"}, {"subtype": "ordinary"}, {"issuer_id": None},
        {"timing": "Stale"}, {"warning": "Unresolved"}, {"kind": "unknown"},
    )
    count = 0
    for patch in variants:
        changed = original | patch
        for pair in ([original, changed], [changed, original]):
            need(match(name, "XNAS", "AAPL", pair) is None, "duplicate hidden by filter")
            count += 1
    target = match(name, "XNAS", "AAPL", [original])
    target["instrument_id"] = "edited output"
    need(match(name, "XNAS", "AAPL", [original]) == exact("AAPL", cik), "aliased result")
    return count


def warnings(match, rows):
    row = sample(rows, "US", "AAPL")
    name = COMPANIES["AAPL"][0]
    flags = ("inactive", "historical", "stale", "freshness_conflict", "identity_conflict", "duplicate",
             "delisted", "suspended", "halted", "halt", "risk_hold", "is_stale")
    warnings = [{"active": True, label: True} for label in flags]
    warnings.extend([{"warning": "unresolved"}, {"warnings": ["stale"]}, {"blocks": ["halt"]},
                     {"active": False}, {"active": 1}, {"active": None}, {"status": "suspended"},
                     {"status": "inactive"}, {"status": None}, {"figi": "BBG0128Y7J20"}])
    for patch in warnings:
        need(match(name, "XNAS", "AAPL", [row | patch]) is None, "overridden warning")
    return len(warnings)


def trust_boundary(match, rows):
    row = sample(rows, "US", "AAPL")
    name = COMPANIES["AAPL"][0]
    replacement = COMPANIES["AMD"][1]
    changed = row | {"issuer_id": replacement}
    guessed = match(name, "XNAS", "AAPL", [changed])
    need(guessed in (None, exact("AAPL", replacement)), "unexplained substitution")
    extra = [{"issues": ["freshness_conflict"]}, {"stage": "risk_hold"}]
    need(all(not {"stage", "issues"} & r.keys() for r in rows), "wrappers now present in source")
    previous = MATCH.parent / "first" / "match.py"
    need(sha256(previous.read_bytes()).hexdigest() ==
         "9f464ce072b0105320b20013d29adf37c367a93faf6d3c499764b15184ee6f8d", "original code changed")
    older = run_path(str(previous))["match"]
    old_count = sum(older(name, "XNAS", "AAPL", [row | patch]) is not None for patch in extra)
    count = sum(match(name, "XNAS", "AAPL", [row | patch]) is not None for patch in extra)
    need(old_count == 2 and count == 0, "warning extension regression")
    return dict(consistent_format_wrong_cik_accepted=int(guessed is not None),
                first_ignored_warnings=old_count, extra_warning_fields_ignored=count)


def check():
    rows = frozen()
    before = deepcopy(rows)
    match = run_path(str(MATCH))["match"]
    controls = dict(**nominal(match, rows), malformed_references=references(match, rows),
                    malformed_rows=altered_rows(match, rows), duplicate_slots=duplicates(match, rows),
                    warning_controls=warnings(match, rows))
    result = dict(inventory=observed(rows), synthetic=controls,
                  trust_limits=trust_boundary(match, rows), wire_requests=0, confirmed_releases=0)
    need(rows == before, "input changed")
    return result


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
