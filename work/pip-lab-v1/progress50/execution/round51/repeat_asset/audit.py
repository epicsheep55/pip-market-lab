"""Check the archived zero-lot listing and use aliases only in probes."""
from hashlib import sha256
from copy import deepcopy
import json
from pathlib import Path


def _archive():
    folder = Path(__file__).resolve().parents[3] / "costs/round49"
    raw = (folder / "Results.json").read_bytes()
    assert sha256(raw).hexdigest() == "64d738e079f619a1d95d6b1534d1115b09e9c7bbc5ece73ffaabff5596ead00b"
    data = json.loads(raw)
    assert sha256((folder / "Frozen.json").read_bytes()).hexdigest() == data["frozen"]
    terms = data["instruments"]
    missing, = [k for k, v in terms.items() if v["count"] == 0]
    assert missing == "TAO" and len(terms) == 7
    row = terms[missing]
    assert len(row["ledger_counts"]) == 8 and set(row["ledger_counts"].values()) == {0}
    assert len(row["feed_counts"]) == 2 and set(row["feed_counts"].values()) == {0}
    assert row["min_units"] is row["max_units"] is None
    assert not {"chain", "mint", "pool", "token_program", "migration_at"}.intersection(row)
    assert all(item["pair"] == key + "-USDT" for key, item in terms.items())
    assert sum(item["count"] for item in terms.values()) == 678
    other = data["separate_illustration"]
    assert other["transferable"] is False
    assert all(other[name] is None for name in ("instrument_match", "lot_match", "historical_exit_match"))
    assert other["quote_currency"] != row["denomination"]
    return dict(source="progress50/costs/round49/Results.json", listed=7, purchased=6,
                zero_lot_ledgers=8, zero_lot_feeds=2, identity_link=False,
                missing="No purchased quantity, network, mint, pool or dated link to the separate illustration.")


def check(fixture, compare):
    archive = _archive()
    counts = dict(cosmetic=0, missing=0, single_alias=0, coherent_alias=0, listing_only=0)
    sections = ("signal", "market", "risk", "buy", "sale")

    def probe(p, group):
        saved = deepcopy(p)
        result = compare(p)
        assert saved == p
        keep = group == "cosmetic"
        assert result["fictional_match"] is keep, group
        assert type(result["reasons"]) is list and bool(result["reasons"]) is not keep
        assert result["trusted"] is result["live_authority"] is False
        assert result["verified_trades"] == result["official_credit"] == 0
        counts[group] += 1

    probe(fixture(), "cosmetic")
    for side in ("signal", "market"):
        for key, value in (("ticker", "ALIAS"), ("ticker", "example"), ("ticker", "EXAMPLE-USDT"),
                           ("price", "0.500000"), ("price", "7.25")):
            p = fixture()
            p[side][key] = value
            probe(p, "cosmetic")

    # Both sides use the same plausible label and amount. Only the identity
    # evidence changes, never the historical price, fee or quote arithmetic.
    def alias():
        p = fixture()
        for key in ("signal", "market"):
            p[key].update(ticker="ALIAS", price="0.50")
        return p

    probe(alias(), "cosmetic")
    for section in sections:
        for key, replacement in (("mint", 3), ("pool", 4), ("mint", 2), ("pool", 1)):
            p = alias()
            p[section][key] = replacement
            probe(p, "single_alias")
        for key in ("mint", "pool", "source_ref"):
            for null in (True, False):
                p = alias()
                if null:
                    p[section][key] = None
                else:
                    del p[section][key]
                probe(p, "missing")
    for replacement in (dict(mint=3), dict(pool=4), dict(mint=3, pool=4),
                        dict(mint=2, pool=1), dict(mint=3, pool=3),
                        dict(source_ref="example-2"), dict(mint=None, pool=None)):
        p = alias()
        for section in sections:
            p[section].update(replacement)
        probe(p, "coherent_alias")
    for side in ("signal", "market"):
        for fields in (("mint", "pool"), ("mint", "pool", "network", "venue", "program", "lot")):
            p = alias()
            for key in fields:
                del p[side][key]
            probe(p, "listing_only")
    p = alias()
    p["signal"].update(origin="historical", quote="USDT", lot=None, mint=None, pool=None)
    probe(p, "listing_only")
    assert counts == dict(cosmetic=12, missing=30, single_alias=20, coherent_alias=7, listing_only=5)
    return dict(archive=archive, counts=counts, total=sum(counts.values()),
                expected_holds=sum(counts.values())-counts["cosmetic"], new_observations=0)
