"""PIP-402. Check archived model aliasing without outputting identifiers."""
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def archive_checks():
    path = HERE.parents[2] / "ideas/round47/Sales.csv"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7"
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert len(rows) == 678
    principals = [Fraction(r["units"]) * Fraction(r["buy"]) for r in rows]
    assert not any(p == Fraction(1, 2) for p in principals)
    aliases = [p for p in principals if round(100*p) == 50]
    assert aliases == [Fraction(498640, 1000000)] * 2
    groups = defaultdict(list)
    for r in rows:
        keys = ("entry", "exit", "symbol", "units", "buy", "sell", "debit", "credit")
        groups[tuple(r[k] for k in keys)].append(r)
    doubles = [group for group in groups.values() if len(group) > 1]
    assert len(doubles) == 98 and all(len(group) == 2 for group in doubles)
    feeds = sum(len({r["feed"] for r in g}) > 1 for g in doubles)
    windows = sum(len({r["window"] for r in g}) > 1 for g in doubles)
    assert (feeds, windows) == (2, 96)
    key = ("window", "feed", "micro", "decision")
    assert len({tuple(r[k] for k in key) for r in rows}) == len(rows)
    regime = defaultdict(list)
    for r in rows:
        keys = ("window", "feed", "decision", "symbol", "units", "buy", "sell")
        regime[tuple(r[k] for k in keys)].append(r)
    dual = [g for g in regime.values() if len(g) > 1]
    assert len(dual) == 252 and all(len(g) == 2 and g[0]["micro"] != g[1]["micro"]
                                    and g[0]["debit"] != g[1]["debit"] for g in dual)
    return {"model_rows": len(rows), "exact_half_principals": 0,
            "cent_rounded_false_matches": len(aliases), "false_match_units_per_million": 498640,
            "matching_clock_lot_prices_and_cash_groups": len(doubles),
            "cross_feed_groups": feeds, "cross_window_groups": windows, "same_lot_different_debit": len(dual),
            "limit": "Unique model row keys locate simulations only. They cannot authenticate an execution."}


def check(fixture, compare):
    """Challenge source binding without substituting a new account or quote model."""
    counts = Counter()
    facts = archive_checks()
    parts = ("signal", "market", "risk", "buy", "sale")
    ref = fixture()
    assert all(ref[k]["source_ref"] == "example-1" for k in parts)

    def probe(group, case, match=False):
        snapshot = deepcopy(case)
        result = compare(case)
        assert snapshot == case and fixture() == ref, (group, "modified input")
        assert type(result) is dict and result["fictional_match"] is match, (group, "classification")
        assert type(result["reasons"]) is list and bool(result["reasons"]) is (not match), group
        assert result["trusted"] is False and result["live_authority"] is False, group
        assert all(type(result[k]) is int and result[k] == 0 for k in ("verified_trades", "official_credit")), group
        counts[group] += 1

    # Exact copies are indistinguishable to a structural matcher. A pasted
    # projection gets fictional equality only, never provenance or authority.
    probe("fictional_controls", deepcopy(ref), True)
    probe("fictional_controls", json.loads(json.dumps(ref, sort_keys=True)), True)
    for k in ("signal", "market"):
        for field, value in (("ticker", "RELABELED"), ("price", "0.498640")):
            p = fixture()
            p[k][field] = value
            probe("cosmetic_only", p, True)

    for k in parts:
        for new in (None, "EXAMPLE-1", "example-1 ", "example-1\u200b", "example-\uff11", 1):
            p = fixture()
            p[k]["source_ref"] = new
            probe("single_source_substitution", p)
        for field in ("source_ref", "mint", "pool"):
            p = fixture()
            del p[k][field]
            probe("missing_binding", p)
        for field, value in (("mint", True), ("pool", 2.0), ("mint", "1")):
            p = fixture()
            p[k][field] = value
            probe("type_alias", p)

    for k in ("signal", "market"):
        p = fixture()
        del p[k]["origin"]
        probe("missing_origin", p)
        for value in ("historical", "public", "first_party", ref[k]["origin"] + " "):
            p = fixture()
            p[k]["origin"] = value
            probe("unverified_origin", p)
    p = fixture()
    p["market"]["origin"], p["signal"]["origin"] = p["signal"]["origin"], p["market"]["origin"]
    probe("swapped_origins", p)

    # Pairwise agreement alone would incorrectly accept coherent rewrites.
    for fields in ({"source_ref":"example-2"}, {"source_ref":"EXAMPLE-1"},
                   {"mint":2,"pool":1}, {"mint":3,"pool":4}, {"mint":1,"pool":1},
                   {"mint":True,"pool":2.0}, {"quote":"USDT"}, {"network":"other"},
                   {"venue":"other"}, {"program":"other"}):
        p = fixture()
        for key in parts:
            p[key].update({k:v for k,v in fields.items() if k in p[key]})
        probe("coherent_rewrite", p)
    for offset in (-1, 1, -86400000, 86400000):
        p = fixture()
        for k in parts:
            for field, number in p[k].items():
                if field.endswith("_ms") and type(number) is int:
                    p[k][field] += offset
        probe("clock_translation", p)
    p = fixture()
    p["market"]["captured_ms"] -= 1
    p["market"]["migration_ms"] -= 1
    probe("stale_market_join", p)
    p = fixture()
    p["signal"]["decision_ms"] -= 1
    p["signal"]["known_ms"] -= 1
    probe("foreign_decision", p)

    # The two real archive false matches both show 0.50 at cent precision.
    # Use the aggregate amount only, with fictional labels and invented keys.
    p = fixture()
    p["signal"]["principal"] = p["market"]["principal"] = p["buy"]["input_raw"] = facts["false_match_units_per_million"]
    probe("rounded_principal", p)
    p = fixture()
    p["signal"]["origin"] = "historical"
    p["signal"]["quote"] = "USDT"
    p["signal"]["principal"] = facts["false_match_units_per_million"]
    probe("historical_overlay", p)
    probe("fictional_controls", fixture(), True)
    return {"archive": facts, "checks": sum(counts.values()), "groups": dict(counts),
            "credit": 0, "boundary": "Copied fixture content can be structurally identical. Independent capture is still required."}


if __name__ == "__main__":
    print(json.dumps(archive_checks(), sort_keys=True))
