"""Deterministic private inventory audit. No adapter imports or acquisition."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
WORLD = HERE.parent
PINS = {
    "dataset": ("02262e9fd2b79f35ee3f35948a0ed4a531733a353d5e1dc9c949b3224cac90c9",
                "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2"),
    "opportunity": ("076c736d27bb546454063e4b318f5c7665d61f8a014720ec0c0d69ad951a6434",
                    "7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b"),
    "execution": ("580cd423f9afce993f860644c82586fa9beb53872660d040ef8efe783640164d",
                  "ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe"),
}
HISTORY = {
    "first": "001ac399d90b3b0baadebde099fb3e7d97e85bdf7201e3fd2e1b879018aadef3",
    "second": "9f440f327b61a396c83b00e2ed993d006ac2616dc4c76ed0d0ac2256e4acb4e8",
    "third": "34587820d55e81e93ee40b0719a08affd76b16def9bc056746200784d35549bc",
    "fourth": "535c20d29a2e68d67073930851f40909f7ec2999b3b0d32f2ee41c5885c9e22f",
}
ADDITIONS = {"symbol_collision", "name_collision", "issuer_multi_listing"}


def local(name):
    return run_path(str(HERE / name))


def expand(team):
    directory = WORLD / team / "first"
    head, lines = [(directory / f).read_bytes() for f in ("source.json", "rows.jsonl")]
    if (sha256(head).hexdigest(), sha256(lines).hexdigest()) != PINS[team]:
        raise ValueError(f"Source changed for {team}. Preserve and review this new snapshot separately.")
    meta = json.loads(head)
    rows = [json.loads(line) for line in lines.splitlines()]
    assert len(rows) == meta["rows"]
    return rows, meta["status"]


def groups(rows, field):
    result = defaultdict(set)
    for i, r in enumerate(rows):
        if r.get(field):
            result[r[field]].add(i)
    return result


def compare_previous(rows, current):
    before = local("fourth/identity.py")["resolve"](rows)
    for old, new in zip(before, current, strict=True):
        assert set(new) - set(old) == ADDITIONS
        assert {key: value for key, value in new.items() if key not in ADDITIONS} == old


def observed(resolve):
    rows, sources = [], {}
    for team in PINS:
        part, status = expand(team)
        rows.extend(part)
        sources[team] = dict(status=status, rows=len(part))
    output = resolve(rows)
    assert len(rows) == len(output) == 10795
    keys = {o["listing_id"] for o in output}
    assert len(keys) == len(rows) and None not in keys
    assert resolve(reversed(rows)) == list(reversed(output))
    compare_previous(rows, output)
    by_market = defaultdict(Counter)
    by_code = {}
    for r, o in zip(rows, output, strict=True):
        assert not any(o[k] for k in ("identity_conflict", "price_conflict", "prior_conflict",
                                     "dual_listed", "duplicate", "prior_usable"))
        assert o["issuer_id"] == r["issuer_id"] and o["symbol"] == r["symbol"]
        assert o["security_id"] is r["isin"] is None
        assert o["price_usable"] == (r["price"] is not None)
        if o["price_usable"]:
            assert r["currency"] == "TWD" and r["price_kind"] == "close"
        by_market[o["country"]].update(dict(rows=1, comparable=int(o["price_usable"]),
            missing=int(not o["price_usable"]), common=int(r["kind"] == "common"),
            priced_common=int(o["price_usable"] and r["kind"] == "common")))
        by_code[o["venue"], o["symbol"]] = o
    ids, names, tickers = (groups(rows, k) for k in ("issuer_id", "name", "symbol"))
    for raw, mapping, label in (("symbol", tickers, "symbol_collision"), ("name", names, "name_collision"),
                                ("issuer_id", ids, "issuer_multi_listing")):
        for r, o in zip(rows, output):
            assert o[label] == (len(mapping.get(r[raw], ())) > 1)
    shared = [v for v in tickers.values() if len(v) > 1]
    assert all({rows[i]["country"] for i in indices} == {"US", "IL"} for indices in shared)
    assert len(shared) == 93 and sum(len(v)>1 for v in names.values()) == 301
    assert len(ids) == 5882 and sum(len(v)>1 for v in ids.values()) == 815
    assert by_code["NYSE", "T-PC"]["issuer_id"] != by_code["NYSE", "TPC"]["issuer_id"]
    assert by_code["XNAS", "GOOG"]["issuer_id"] == by_code["XNAS", "GOOGL"]["issuer_id"]
    assert all(by_code[venue, sym]["symbol_collision"] for venue, sym in
               (("XNAS", "NICE"), ("XTAE", "NICE"), ("NYSE", "TEVA"), ("XTAE", "TEVA")))
    for sym in ("006205", "006206", "009802"):
        other = str(int(sym))
        assert by_code["XTAI", sym]["listing_id"] != by_code["XTAI", other]["listing_id"]
        assert rows[next(iter(tickers[sym]))]["kind"] == "fund"
        assert rows[next(iter(tickers[other]))]["kind"] == "common"
    total = sum(by_market.values(), Counter())
    assert total["comparable"] == 1368 and total["priced_common"] == 1075
    return dict(sources=sources, markets=dict(by_market), total=dict(total), unique_keys=len(keys),
                distinct_issuer_ids=len(ids), rows_with_issuer_id=sum(map(len,ids.values())),
                issuer_ids_multiple_listings=sum(len(v)>1 for v in ids.values()),
                repeated_literal_names=sum(len(v)>1 for v in names.values()),
                cross_market_symbols=len(shared), dual_supported=0, prior_usable=0,
                comparable_by_kind=dict(Counter(r["kind"] for r, o in zip(rows, output) if o["price_usable"])))


def label_checks(resolve):
    a = dict(country="US", venue="XNAS", source="fixture", symbol="Alpha-A", name="Lab",
             issuer_id="mock:12", kind="common", price="1", currency="USD",
             asof="2026-12-30", price_kind="close")
    cases = [
        ([a, a.copy()], (False, False, False)),
        ([a, a | dict(venue="XNYS")], (True, True, True)),
        ([a, a | dict(symbol="alpha-A", issuer_id="mock:13")], (False, True, False)),
        ([a, a | dict(venue="XNYS", name="LAB", issuer_id=None)], (True, False, False)),
        ([a, a | dict(venue=None)], (False, False, False)),
    ]
    for items, expected in cases:
        actual = resolve(items)
        assert resolve(items[::-1]) == actual[::-1]
        compare_previous(items, actual)
        for o in actual:
            assert tuple(o[f] for f in ("symbol_collision", "name_collision", "issuer_multi_listing")) == expected
            assert not o["dual_listed"]
    return len(cases)


def check():
    owners = json.loads((HERE / "Owners.json").read_text(encoding="utf-8"))
    assert [o["id"] for o in owners] == ["routing", "barriers", "critic"]
    assert all((HERE/o["file"]).is_file() for o in owners)
    for revision, digest in HISTORY.items():
        assert sha256((HERE/revision/"identity.py").read_bytes()).hexdigest() == digest
    resolve = local("identity.py")["resolve"]
    barriers = local("barriers/check.py")
    observed_result, independent = observed(resolve), barriers["observed"]()
    assert independent["rows"] == independent["unique_listings"] == observed_result["unique_keys"]
    controls = dict(labels=label_checks(resolve), venue=barriers["check"](),
                    critic=local("critic/check.py")["check"]())
    return dict(observed=observed_result, synthetic=controls,
                resolver_sha256=sha256((HERE/"identity.py").read_bytes()).hexdigest())


if __name__ == "__main__":
    result = check()
    stored = json.loads((HERE/"Result.json").read_text(encoding="utf-8"))
    if json.loads(json.dumps(result)) != stored:
        raise ValueError("Changed audit result")
    print(json.dumps(result["observed"], sort_keys=True))
