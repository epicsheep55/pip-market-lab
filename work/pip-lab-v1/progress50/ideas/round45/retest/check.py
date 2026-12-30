"""PIP-383. Inventory public pair identities and retained sizing fields only."""
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

assert __debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
assert sys.flags.no_site and sys.dont_write_bytecode
LAB = Path(__file__).resolve().parents[4]
inputs = {}


def read(name):
    path = LAB/name
    assert path == path.resolve() and path.is_relative_to(LAB)
    body = path.read_bytes()
    inputs[name] = sha256(body).hexdigest()
    return json.loads(body) if name.endswith(".json") else body.decode("utf8")


for name in ("teams/quantity_hold/Plan.md", "teams/spot_fit_213/Sources.md",
             "sectors/Sources.md", "progress50/source/Plan.md", "progress50/transfer/Plan.md"):
    read(name)
major = set(read("inputs/majors.json")["symbols"])
other = set(read("inputs/solana.json")["symbols"])
baskets = read("sectors/Source-design.json")["data"]["groups"]
rules = read("teams/quantity_hold/Rules.json")
ku = read("teams/spot_fit_213/kucoin_rules.json")
kr = read("teams/spot_fit_213/kraken_rules.json")
bn = read("three_places/Reference.json")
assert ku["status"] == kr["status"] == 200
assert ku["start"][:10] == kr["start"][:10] == "2026-12-28"
names = "minimum maximum step tick quote_min quote_max min_funds quote_step".split()
fields = "baseMinSize baseMaxSize baseIncrement priceIncrement quoteMinSize quoteMaxSize minFunds quoteIncrement".split()
for row in ku["items"]:
    s = row["baseCurrency"]
    assert row["enableTrading"] and row["symbol"] == s+"-USDT" and row["quoteCurrency"] == "USDT"
    assert set(rules[s]) == set(names)
    assert all(D(rules[s][k]) == D(row[f]) > 0 for k,f in zip(names,fields,strict=True))
ku_pairs = {r["symbol"].replace("-","") for r in ku["items"]}
assert ku_pairs == major == {s+"USDT" for s in rules} and len(ku["items"]) == 7
kr_pairs = {s.replace("XBT","BTC") for s in kr["items"]}
assert len(kr_pairs)==5 and kr_pairs < major
assert all(D(r["costmin"])==D(".50") and D(r["ordermin"])>0 and D(r["tick_size"])>0
           and r["lot_decimals"]>=0 and r["lot_multiplier"]>0 for r in kr["items"].values())
assert "Binance public spot" in bn["provider"]
minimums = {}
for row in bn["market"]:
    assert row["asof"][:10] == "2026-12-28" and row["status"] == "TRADING" and row["permitted"]
    value, = row["notional"]
    size, = row["size"]
    assert size["filterType"]=="LOT_SIZE" and D(size["maxQty"])>=D(size["minQty"])>0 and D(size["stepSize"])>0
    assert value["filterType"]=="NOTIONAL" and value["applyMinToMarket"] and value["avgPriceMins"]==5
    assert "tickSize" not in row and "PRICE_FILTER" not in json.dumps(row)
    minimums[row["symbol"]] = str(D(value["minNotional"]).normalize())
assert len(minimums)==len(bn["market"])==12 and min(map(D,minimums.values()))>D(".62")
assert all(s.endswith("USDC") for s in other) and not other & (ku_pairs|kr_pairs|minimums.keys())


def coverage(pairs):
    pairs = set(pairs)
    bn_match = pairs & minimums.keys()
    constrained = sum(D(minimums[s]) > D(".62") for s in bn_match)
    # Binance records supply quantity and notional filters but no price ticks.
    rule_candidate = pairs <= ku_pairs or pairs <= kr_pairs or (pairs <= bn_match and not constrained)
    assert not rule_candidate
    return dict(size=len(pairs), pairs=sorted(pairs), kucoin_pair_matches=sorted(pairs & ku_pairs),
                kraken_pair_matches=sorted(pairs & kr_pairs), binance_lot_notional=sorted(bn_match),
                absent_from_binance_reference=sorted(pairs-bn_match),
                binance_minimum_above_cap=constrained, binance_tick_records=0,
                complete_sizing_and_exit_evidence=rule_candidate)


universe = {"solana":other, "upper":baskets["upper"], "next":baskets["next"], "three_places":minimums}
groups = {k:coverage(v) for k,v in universe.items()}
audit = dict(task="PIP-383", scope="06", inputs=inputs, rule_snapshot_utc="2026-12-28",
             size_model=dict(principal_floor="0.42", debit_cap="0.62", cash_fraction="0.10",
                             fixed_per_side_millionths=[0,200], commission="0.001", adverse="0.001",
                             stop_multiplier="0.85", sell_original_units=True),
             baseline_kucoin_usdt=sorted(ku_pairs), source_fields_reconciled=len(fields)*len(ku_pairs),
             kraken_usdt=sorted(kr_pairs), kraken_cost_minimum="0.5",
             binance_minimum_notional_usdt=minimums, binance_market_average_minutes=5,
             groups=groups,
             supported_nonbaseline_groups=[k for k,v in groups.items() if v["complete_sizing_and_exit_evidence"]],
             limitation="Dated pair rules do not establish historical filters, fills or actual fees.")
print(json.dumps(audit,sort_keys=True,indent=2))
