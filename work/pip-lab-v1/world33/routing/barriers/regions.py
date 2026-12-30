"""Independent, local reconciliation of the four public inventories.

The checks compare literal source fields to their declarations before resolving
anything. Synthetic mutations never contribute to reported inventory counts.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
from urllib.parse import unquote


ROUTING = Path(__file__).resolve().parents[1]
WORLD = ROUTING.parent
FILES = (
    ("dataset/first", "us_directory", 8852, "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2"),
    ("opportunity/first", "openfigi_xtae", 537, "7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b"),
    ("execution/first", "twse", 1406, "ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe"),
    ("opportunity/regions/first", "openfigi_regions", 829, "4a89a8f7d0b6c9a0cbc11793efefc0fd5f2835da6b9ea4b02da99e2cb4f3f027"),
)


def _inventory():
    rows = []
    for folder, source, n, digest in FILES:
        raw = (WORLD / folder / "rows.jsonl").read_bytes()
        receipt = (WORLD / folder / "source.json").read_bytes()
        meta = json.loads(receipt)
        assert sha256(raw).hexdigest() == digest == meta["hashes"]["rows.jsonl"]
        part = [json.loads(line) for line in raw.splitlines()]
        assert len(part) == n and all(r["source"] == source for r in part)
        rows.extend(part)
    # The final receipt declares the per-venue omissions. Derive the actual
    # country and provider-code whitelist independently from the earlier plan.
    assert sha256(receipt).hexdigest() == "c9e6a221b8eec80f081cec7e671611f8b59c6cd984247635f44b955bba270704"
    plan = (WORLD / "opportunity/regions/Plan.md").read_bytes()
    assert sha256(plan).hexdigest() == meta["plan_sha256"]
    markets = {m: (country, codes.split(" or ")) for m, country, codes in
               re.findall(r"^\| ([A-Z]{4}) \| ([A-Z]{2}) \| ([A-Z]{2}(?: or [A-Z]{2})?) \|",
                          plan.decode("utf-8"), re.M)}
    assert len(markets) == meta["calls"] == 16 and markets.keys() == meta["venues"].keys()
    by_mic = Counter(r["venue"] for r in part)
    rejected = {}
    for mic, (country, codes) in markets.items():
        v = meta["venues"][mic]
        assert v["country"] == country and v["expected_codes"] == codes
        assert v["rows"] == by_mic[mic]
        missing = v["observed_records"] - v["rows"]
        assert v["excluded"] == ({"wrong_exchange": missing} if missing else {})
        if missing:
            rejected[mic] = missing
    assert rejected == {"BVMF": 32, "XLON": 23, "XMEX": 43}
    assert meta["observed_records"] == sum(rejected.values()) + meta["rows"] == 927
    assert markets.keys() - by_mic.keys() == {"XMIL"} and len(part) == meta["rows"]
    for r in part:
        country, codes = markets[r["venue"]]
        assert r["country"] == country and r["exch_code"] in codes
    assert Counter((r["country"], r["venue"], r.get("provider"), r.get("exch_code"))
                   for r in rows[:-len(part)]) == {
        ("US", "XNAS", "nasdaq", None): 5569, ("US", "NYSE", "sec", None): 3219,
        ("US", "CBOE", "sec", None): 50, ("US", "TXSE", "sec", None): 14,
        ("IL", "XTAE", None, "IT"): 537, ("TW", "XTAI", None, None): 1406,
    }
    return rows, part, markets, rejected


def _risks(rows, regional):
    def lost(transform):
        return len(rows) - len({(r["country"], r["venue"], transform(r["symbol"])) for r in rows})

    punctuation = Counter(c for r in rows for c in r["symbol"] if not c.isalnum())
    assert punctuation == {"-": 524, "*": 13, "/": 2}
    assert Counter((r["venue"], c) for r in regional for c in r["symbol"]
                   if not c.isalnum()) == {("XLON", "/"): 2, ("XMEX", "*"): 13}
    numeric = Counter(r["venue"] for r in rows if r["symbol"].isdecimal())
    zero = Counter(r["venue"] for r in rows if r["symbol"].startswith("0"))
    assert numeric == {"XTAI": 1266, "XHKG": 100, "XSHG": 49, "XTKS": 22}
    assert zero == {"XTAI": 278, "XAMS": 1}
    assert lost(lambda s: s) == 0
    stripped = lost(lambda s: re.sub("[^a-zA-Z0-9]", "", s))
    coerced = lost(lambda s: str(int(s)) if s.isdecimal() else s)
    overlap = {r["symbol"] for r in regional} & {r["symbol"] for r in rows[:-len(regional)]}
    assert (stripped, coerced, len(overlap)) == (1, 3, 140)
    return dict(punctuation=dict(punctuation), decimal_by_venue=dict(numeric),
                leading_zero_by_venue=dict(zero), regional_base_shared_symbols=len(overlap),
                lost_stripping_punctuation=stripped, lost_integer_conversion=coerced)


def _controls(resolve, rows, markets):
    # The same valid FIGI-shaped fields are used in isolated one-case calls.
    # This tests the admitted venue set, including unobserved IM, LI and AN.
    passed = failed_closed = native_separate = normalized = 0
    for mic, (country, codes) in (markets | {"XTAE": ("IL", ["IT"])}).items():
        seed = next((r for r in rows if r["venue"] == mic), rows[-1])
        for code in codes:
            vendor = seed | dict(venue=mic, country=country, exch_code=code, symbol="001/A*")
            native = dict(source="audit_native", country=country, venue=mic, symbol="001/A*", kind="common")
            a, b = resolve([vendor, native])
            assert a["scope"] == "openfigi" and a["shareclass_id"] and not a["identity_conflict"]
            assert b["scope"] == "exchange" and not b["shareclass_id"]
            assert a["listing_id"] and b["listing_id"] and a["listing_id"] != b["listing_id"]
            assert all(x["symbol_collision"] and not x["dual_listed"] for x in (a, b))
            passed += 1
            native_separate += 1
            alias = {"XTAE": "TASE", "XLON": "LONDON STOCK EXCHANGE",
                     "XTKS": "TOKYO STOCK EXCHANGE", "XHKG": "HONG KONG STOCK EXCHANGE"}
            same, = resolve([vendor | dict(country=country.lower(), venue=alias.get(mic, mic.lower()))])
            assert same["listing_id"] == a["listing_id"] and same["shareclass_id"] == a["shareclass_id"]
            normalized += 1
            wrong = "IT" if mic != "XTAE" else "IM"
            for mutation in (dict(exch_code=None), dict(exch_code=wrong), dict(exch_code=code.lower()),
                             dict(exch_code=code + " "), dict(country="US"), dict(venue="XJPX"),
                             dict(symbol=1), dict(symbol=True)):
                bad, = resolve([vendor | mutation])
                assert bad["identity_conflict"] and not bad["shareclass_id"] and not bad["listing_id"]
                failed_closed += 1
    return dict(allowed_codes=passed, normalized_labels=normalized, rejected_mutations=failed_closed,
                native_separate=native_separate)


def check():
    rows, regional, markets, rejected = _inventory()
    resolve = run_path(str(ROUTING / "regions/identity.py"))["resolve"]
    original = deepcopy(rows)
    out = resolve(rows)
    assert rows == original and len(out) == len(rows) == 11624
    assert len({o["listing_id"] for o in out}) == len(rows)
    symbols = Counter(r["symbol"] for r in rows)
    scopes = Counter(o["scope"] for o in out)
    assert scopes == {"openfigi": 1366, "exchange": 6975, "sec-label": 3283}
    classes = defaultdict(set)
    for r, o in zip(rows, out, strict=True):
        vendor = r["source"] in ("openfigi_regions", "openfigi_xtae")
        scope = "openfigi" if vendor else "sec-label" if r.get("provider") == "sec" else "exchange"
        assert o["scope"] == scope and all(o[k] == r[k] for k in ("country", "venue", "symbol"))
        country, family, mic, token = o["listing_id"].split(":")
        assert (country, family, mic, unquote(token)) == (r["country"], scope, r["venue"], r["symbol"])
        assert o["symbol_collision"] == (symbols[r["symbol"]] > 1)
        assert not any(o[k] for k in ("duplicate", "identity_conflict", "dual_listed", "prior_usable"))
        assert o["price_usable"] == (r["source"] == "twse" and r["price"] is not None)
        if vendor:
            assert o["shareclass_id"] == "figi:" + r["shareclass_figi"]
            assert not o["security_id"] and not o["issuer_id"]
            if not o["freshness_conflict"]:
                classes[r["shareclass_figi"]].add((country, mic))
        else:
            assert not o["shareclass_id"] and not o["shareclass_linked"]
    linked = {k for k, v in classes.items() if len(v) > 1}
    assert all(o["shareclass_linked"] == (not o["freshness_conflict"] and r.get("shareclass_figi") in linked)
               for r, o in zip(rows, out))
    counts = {k: sum(o[k] for o in out) for k in ("symbol_collision", "shareclass_linked",
               "freshness_conflict", "dual_listed", "price_usable", "prior_usable")}
    assert len(linked) == 8 and counts["shareclass_linked"] == 17 and counts["freshness_conflict"] == 2
    return dict(rows=len(rows), scopes=dict(scopes), regional_rows=len(regional),
                regional_by_mic={m: sum(r["venue"] == m for r in regional) for m in markets},
                excluded_by_code=rejected, shared_classes=len(linked), **counts,
                symbols=_risks(rows, regional), synthetic=_controls(resolve, rows, markets))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
