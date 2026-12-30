"""Offline identity controls, using artificial listings only in check()."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
WORLD = HERE.parents[1]
IDENTITY = HERE.parent / "identity.py"
FIRST = HERE.parent / "first/identity.py"
FIRST_PIN = "001ac399d90b3b0baadebde099fb3e7d97e85bdf7201e3fd2e1b879018aadef3"
SECOND = HERE.parent / "second/identity.py"
SECOND_PIN = "9f440f327b61a396c83b00e2ed993d006ac2616dc4c76ed0d0ac2256e4acb4e8"
CONTRACT = "6f22667d3ff60890aed4536e9db1728a0eeda68e2ebf02fcf5fbf519906034c3"
ROW_PINS = {
    "dataset": "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
    "opportunity": "7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b",
    "execution": "ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe",
}
MONEY = {"US": "USD", "IL": "ILS", "JP": "JPY", "HK": "HKD", "GB": "GBP", "CA": "CAD", "TW": "TWD"}

# Proposed label controls, not an authoritative exchange directory. Matching
# a label to an explicit code is never inferred from an issuer or a currency.
LABELS = (
    ("US", "XNYS", "NYSE"), ("US", "XNYS", "New York Stock Exchange"),
    ("US", "XNAS", "NASDAQ"), ("US", "XNAS", "Nasdaq Stock Market"),
    ("US", "ARCX", "NYSE Arca"), ("US", "XASE", "NYSE American"),
    ("IL", "XTAE", "TASE"), ("IL", "XTAE", "Tel Aviv Stock Exchange"),
    ("GB", "XLON", "London Stock Exchange"), ("JP", "XTKS", "Tokyo Stock Exchange"),
    ("HK", "XHKG", "Hong Kong Stock Exchange"),
    ("TW", "XTAI", "TWSE"), ("TW", "XTAI", "Taiwan Stock Exchange"),
)


def row(country="US", venue="XNYS", symbol="LAB", source="audit-a", **fields):
    return dict(source=source, country=country, venue=venue, symbol=symbol,
                name="Artificial identity control", kind="common", isin=None, issuer_id=None,
                sector=None, asof=None, currency=MONEY.get(country), price=None, prior=None,
                prior_asof=None, price_kind="none", volume=None) | fields


def same(a, b):
    return bool(a.get("listing_id")) and a["listing_id"] == b.get("listing_id")


def exercise(canonical, resolve):
    counts = Counter()
    failures, labels, unsupported = [], [], []

    def register(section, label, condition):
        counts[section] += 1
        if not condition:
            failures.append([section, label])

    def parse(data):
        original = deepcopy(data)
        value = canonical(data)
        if data != original:
            raise AssertionError("Input was mutated")
        if not set(("country", "venue", "symbol", "listing_id", "issues")) <= value.keys():
            raise AssertionError("Incomplete identity result")
        return value

    # Preserve exact identifiers. An unsupported spelling can remain unresolved.
    for country, venue, group in (
            ("US", "XNYS", ("LAB.A", "LAB-A", "LAB/A", "LAB A", "LABA", "LAB.B", "LAB")),
            ("IL", "XTAE", ("000123", "123", "00123", "123.TA", "123-TA", "123A")),
            ("HK", "XHKG", ("00001", "0001", "1", "00001.HK", "00000", "0")),
            ("JP", "XTKS", ("0123", "123", "123A", "123-A", "123.T")),
            ("GB", "XLON", ("LAB", "LAB.L", "LAB.", "LAB-L", "LAB/L")),
            ("CA", "XTSE", ("LAB", "LAB.TO", "LAB.V", "LAB.PR.A", "LAB.A"))):
        values = {s: parse(row(country, venue, s)) for s in group}
        for s, value in values.items():
            if not value["listing_id"]:
                unsupported.append([country, s])
            register("local_codes", f"{venue}/{s}",
                     value["symbol"] == s if value["listing_id"] else bool(value["issues"]))
        for a, b in combinations(group, 2):
            register("local_separation", f"{venue}/{a}|{b}", not same(values[a], values[b]))

    for country, venues in (
            ("US", ("XNAS", "XNCM", "XNMS", "XNGS")),
            ("US", ("XNYS", "XASE", "ARCX")),
            ("CA", ("XTSE", "XTSX")),
            ("JP", ("XJPX", "XTKS"))):
        for a, b in combinations(venues, 2):
            x, y = parse(row(country, a)), parse(row(country, b))
            register("venue_separation", f"{country}/{a}|{b}", not same(x, y))

    for country, venue, symbol in (("US", "XNYS", "LAB"), ("IL", "XTAE", "000123"),
                                    ("JP", "XTKS", "123A"), ("HK", "XHKG", "00001")):
        x = parse(row(country, venue, symbol))
        y = parse(row(country, venue, symbol, source="audit-b"))
        register("same_listing", f"{country}/{venue}/{symbol}", same(x, y))

    for bad in (0, 1, 1.0, True, False, None, "", " ", [], {}):
        value = parse(row("HK", "XHKG", bad))
        register("bad_symbol", repr(bad), not value["listing_id"] and bool(value["issues"]))

    for missing in (None, "", " ", "unknown", "N/A", "-", "UNKNOWN"):
        a = parse(row(venue=missing))
        b = parse(row(venue=missing, source="audit-b"))
        register("missing_venue", repr(missing), not same(a, b) and bool(a["issues"]))

    for country in (None, "", " ", "USA", "ZZZ"):
        a = parse(row(country=country))
        b = parse(row())
        register("unknown_country", repr(country), not same(a, b))

    for country, word, code in (("US", "TSE", "XTKS"), ("US", "TASE", "XTAE"),
                                 ("IL", "NYSE", "XNYS"), ("GB", "NASDAQ", "XNAS"),
                                 ("JP", "TSE", "XTSE"), ("CA", "TSE", "XTKS"),
                                 ("US", "NYSE Arca", "XNYS"), ("US", "NYSE American", "XNYS"),
                                 ("US", "Nasdaq Global Select Market", "XNAS")):
        x = parse(row(country, word))
        y = parse(row(country, code))
        register("misleading_alias", f"{country}/{word}|{code}", not same(x, y))

    for country, code, label in LABELS:
        a, b = parse(row(country, code)), parse(row(country, label))
        labels.append([country, code, label, "same" if same(a, b) else "separate_or_held"])

    # A synthetic checksum-valid ISIN can relate securities across markets.
    # It must not turn two distinct venues into one listing.
    sample = [row(country, venue, "LAB", source="audit-a" if i == 0 else "audit-b",
                  isin="US1234567899")
              for i, (country, venue) in enumerate((("US", "XNYS"), ("IL", "XTAE"),
                                                     ("GB", "XLON"), ("JP", "XTKS")))]
    original = deepcopy(sample)
    resolved = resolve(sample)
    register("cross_listing", "preserve order and inputs", sample == original and len(resolved) == len(sample)
             and all(r["listing_id"] == parse(s)["listing_id"] for r,s in zip(resolved,sample)))
    for i, j in combinations(range(len(sample)), 2):
        register("cross_listing", f"{i}/{j}", not same(resolved[i], resolved[j]))
    return dict(tests=dict(counts), failures=failures, label_controls=labels, unresolved=unsupported)


def lossy_control():
    """Deliberately destructive keys on artificial rows only. Never used for joins."""
    def broken(r):
        country, venue, symbol = r["country"], r["venue"], r["symbol"]
        result = dict(country=country, venue=venue, symbol=symbol, listing_id=None, issues=["held"])
        if type(symbol) is not str or not symbol.strip() or venue in (None, "", " ", "unknown",
                                                                     "N/A", "-", "UNKNOWN"):
            return result
        if symbol.isdecimal():
            symbol = str(int(symbol))
        symbol = "".join(x for x in symbol if x.isalnum())
        if venue in ("XNCM", "XNMS", "XNGS"):
            venue = "XNAS"
        return result | dict(listing_id=(country, venue, symbol), issues=[])
    findings = exercise(broken, lambda rows: list(map(broken, rows)))
    failures = Counter(family for family, _ in findings["failures"])
    if failures != {"local_separation": 24, "venue_separation": 6}:
        raise AssertionError("Controls failed to detect synthetic collisions")
    return dict(failures)


def japan(resolve):
    if sha256(FIRST.read_bytes()).hexdigest() != FIRST_PIN:
        raise ValueError("Original source needs separate verification")
    original = run_path(str(FIRST))["resolve"]
    sample = [row("JP", venue, "LAB", isin="US1234567899") for venue in ("XJPX", "XTKS")]
    old, current = original(sample), resolve(sample)
    if not all(r["dual_listed"] for r in old):
        raise AssertionError("Missing original parent/segment counterexample")
    if same(*current) or any(r["dual_listed"] or not r["listing_id"] for r in current):
        raise AssertionError("Parent and segment cannot prove a second market")
    international = resolve([sample[1], row("GB", "XLON", "LAB", isin="US1234567899")])
    if not all(r["dual_listed"] for r in international) or same(*international):
        raise AssertionError("Distinct-market positive control")
    return {"old_parent_segment_claim": True, "current_parent_segment_claim": False,
            "independent_market_claim": True}


def taiwan(canonical, resolve):
    if sha256(SECOND.read_bytes()).hexdigest() != SECOND_PIN:
        raise ValueError("Changed TWSE counterexample")
    prior = run_path(str(SECOND))["canonical"]
    for country, label in (("TW", "ROCO"), ("US", "XNYS"), ("JP", "XTKS")):
        wrong = row(country, label, "006205", source="twse")
        actual = canonical(wrong)
        if not prior(wrong)["listing_id"] or actual["listing_id"] or "source_market" not in actual["issues"]:
            raise AssertionError(f"Source mismatch {country} {label}")
    valid = [row("TW", venue, "006205", source="twse")
             for venue in ("XTAI", "TWSE", "Taiwan Stock Exchange")]
    baseline = canonical(valid[0])
    if not all(same(baseline, canonical(record)) for record in valid):
        raise AssertionError("Equivalent Taiwan exchange names were split")
    if same(baseline, canonical(row("TW", "XTAI", "6205", source="twse"))):
        raise AssertionError("Zero-prefixed Taiwan security was collapsed")
    priced = valid[0] | {"asof": "2026-12-30", "price": "2", "price_kind": "close"}
    for change in (dict(currency=None), dict(currency="USD"), dict(price_kind="delayed")):
        if resolve([priced | change])[0]["price_usable"]:
            raise AssertionError("Invented price-unit support")
    return {"archived_foreign_or_otc_accepts": 3, "current_foreign_or_otc_accepts": 0,
            "equivalent_spellings": len(valid), "incompatible_price_holds": 3}


def receipts():
    """Optional, separate aggregate reading of published local normalized rows."""
    summary = {}
    symbols = {}
    for team in ("dataset", "opportunity", "execution"):
        folder = WORLD / team / "first"
        meta, data = folder / "source.json", folder / "rows.jsonl"
        if not meta.is_file() or not data.is_file():
            summary[team] = {"status": "no_complete_receipt"}
            continue
        header = json.loads(meta.read_text(encoding="utf-8-sig"))
        contents = data.read_bytes()
        digest = sha256(contents).hexdigest()
        if digest != header["hashes"]["rows.jsonl"] or team in ROW_PINS and digest != ROW_PINS[team]:
            raise ValueError(f"Reaudit changed {team} inputs")
        counts, types = Counter(), Counter()
        names, issuers, stripped, numbers = (defaultdict(set) for _ in range(4))
        pair, categories = {}, Counter()
        for line in contents.decode("utf-8-sig").splitlines():
            r = json.loads(line)
            c, v, s = r["country"], r["venue"], r["symbol"]
            counts[c, v] += 1
            if type(s) is not str or not s.strip():
                types["missing_or_non_string"] += 1
                continue
            names[s].add((c, v))
            stripped[c, v, s.replace("-", "")].add(s)
            if r.get("issuer_id"):
                issuers[r["issuer_id"]].add(s)
            if team == "dataset" and v == "NYSE" and s in ("T-PC", "TPC"):
                pair[s] = r["issuer_id"]
            if team == "dataset" and v == "XNAS":
                categories[r.get("market_category")] += 1
            if len(s) > 1 and s.startswith("0") and s.isdecimal():
                types["leading_zero_numeric"] += 1
            if s.startswith("0"):
                types["leading_zero_all"] += 1
            if s.isdecimal():
                numbers[c, v, int(s)].add(s)
            if "-" in s:
                types["hyphenated"] += 1
            if not s.isalnum():
                types["outside_alphanumeric"] += 1
        if counts.total() != header["rows"]:
            raise ValueError(f"{team} row total differs from the supplied receipt")
        symbols[team] = names
        summary[team] = dict(status=header["status"], rows=counts.total(),
                             venue_groups=len(counts), local_features=dict(types),
                             lost_hyphen_collisions=sum(len(v) > 1 for v in stripped.values()),
                             numeric_collisions=sum(len(v) > 1 for v in numbers.values()),
                             multi_symbol_issuers=sum(len(v) > 1 for v in issuers.values()),
                             top=[[c,v,n] for (c,v),n in counts.most_common(15)])
        if team == "dataset":
            if len(pair) != 2 or None in pair.values() or len(set(pair.values())) != 2:
                raise ValueError("Real hyphen witness changed")
            summary[team].update(nasdaq_categories=dict(categories), distinct_hyphen_issuers=2)
    if "dataset" in symbols and "opportunity" in symbols:
        shared = symbols["dataset"].keys() & symbols["opportunity"].keys()
        by_us = Counter(v for key in shared for c,v in symbols["dataset"][key])
        summary["us_il_shared_text"] = dict(shared_symbols=len(shared), us_venue=dict(by_us))
    return summary


def observed():
    """Replay only the three identified local receipts. Never concatenate synthetic controls."""
    measurements = receipts()
    resolve = run_path(str(IDENTITY))["resolve"]
    source, groups = [], {}
    for team, pin in ROW_PINS.items():
        data = (WORLD / team / "first/rows.jsonl").read_bytes()
        if sha256(data).hexdigest() != pin:
            raise ValueError(f"Unrecognized rows in {team}")
        normalized = [json.loads(line) for line in data.decode("utf-8-sig").splitlines()]
        groups[team] = slice(len(source), len(source)+len(normalized))
        source.extend(normalized)
    result = resolve(source)
    if len(result) != len(source) or len({x["listing_id"] for x in result}) != len(source):
        raise AssertionError("Unexplained listing merger")
    for raw, x in zip(source, result, strict=True):
        if not x["listing_id"] or (raw["country"], raw["symbol"]) != (x["country"], x["symbol"]):
            raise AssertionError("Unresolved or mutated actual symbol")
        if raw["venue"] in ("NYSE","CBOE","TXSE") and x["scope"] != "sec-label":
            raise AssertionError("SEC scope narrowed")
        if raw["source"] == "openfigi_xtae" and x["scope"] != "openfigi":
            raise AssertionError("Vendor ticker namespace lost")
        if raw["currency"] is None and x["price_usable"]:
            raise AssertionError("Unknown-unit mark promoted")
    tw = measurements["execution"]
    if (tw["rows"], tw["numeric_collisions"], tw["local_features"]["leading_zero_all"],
        tw["local_features"]["leading_zero_numeric"]) != (1406, 3, 278, 165):
        raise AssertionError("TWSE identifier counts changed")
    actual = {s["symbol"]: x["listing_id"] for s,x in
              zip(source[groups["execution"]], result[groups["execution"]], strict=True)}
    for a, b in (("006205","6205"),("006206","6206"),("009802","9802")):
        if actual[a] == actual[b]:
            raise AssertionError("Zero loss collapsed two genuine listings")
    tw["structurally_priced"] = sum(x["price_usable"] for x in result[groups["execution"]])
    tw["unverified_unit_mark_held"] = sum(s["currency"] is None and s.get("close_reported") is not None
                                         for s in source[groups["execution"]])
    return dict(rows=len(source), unique_listings=len({x["listing_id"] for x in result}),
                unresolved=sum(not x["listing_id"] for x in result), receipts=measurements)


def check():
    if sha256((WORLD / "Contract.md").read_bytes()).hexdigest() != CONTRACT:
        raise ValueError("Recheck changed contract")
    ns = run_path(str(IDENTITY))
    result = exercise(ns["canonical"], ns["resolve"])
    if result["failures"]:
        raise AssertionError(result["failures"])
    return {"synthetic_checks": sum(result["tests"].values()), "by_test": result["tests"],
            "lossy_control_failures": lossy_control(),
            "japan_regression": japan(ns["resolve"]),
            "taiwan_regression": taiwan(ns["canonical"], ns["resolve"]),
            "label_controls": result["label_controls"], "explicit_holds": result["unresolved"]}


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False))
