"""Offline controls. Fraction and integer-cent calculations independent of Decimal sizing."""
from fractions import Fraction as F
from math import ceil, floor
from pathlib import Path
from collections import Counter
from hashlib import sha256
import json
import re
import runpy


TEAM = Path(__file__).resolve().parents[1]
PLACES = {"BTC-USD": 8, "ETH-USD": 8, "SOL-USD": 3}


def raw_units(units, places):
    whole, decimal = divmod(units, 10**places)
    return f"{whole}.{decimal:0{places}d}"


def independent(capital, bps, market, first, last, *, precision=8, minimum="1"):
    """Compute expected economic fields without invoking the implementation."""
    cash = capital * 100
    result = dict(status="no_entry", quantity=F(0), residual=F(0), cash=F(capital),
                  entry_cost=None, exit_proceeds=None, pnl=None,
                  entry_gross=None, entry_fee=None, exit_gross=None, exit_fee=None)
    if first is None:
        return result
    scale = 10**min(precision, PLACES[market])
    fee = F(bps, 10_000)
    ask, size = F(first["ask"]), F(first["ask_size"])
    budget = F(cash//3, 100)
    quantity = F(floor(scale*min(size, budget/((1+fee)*ask))), scale)
    gross = ask*quantity
    if gross < max(F(1), F(minimum)):
        return result
    debit = ceil(gross*(1+fee)*100)
    assert 0 < debit <= cash//3
    result.update(status="open", quantity=quantity, residual=quantity, entry_gross=gross,
                  entry_fee=gross*fee, entry_cost=F(debit, 100), cash=F(cash-debit, 100))
    if last is None or F(last["bid_size"]) < quantity:
        return result
    sale = F(last["bid"])*quantity
    if sale < max(F(1), F(minimum)):
        return result
    credit = floor(sale*(1-fee)*100)
    result.update(status="closed", residual=F(0), exit_gross=sale, exit_fee=sale*fee,
                  exit_proceeds=F(credit, 100), pnl=F(credit-debit, 100),
                  cash=F(cash-debit+credit, 100))
    return result


def compare(result, expected, name):
    assert result["research_only"] is True and type(result["orders"]) is int and result["orders"] == 0
    for field, value in expected.items():
        observed = result[field]
        if field != "status" and value is not None:
            assert type(observed) is str, (name, field)
            observed = F(observed)
        assert observed == value, (name, field)


def synthetic(evaluate):
    counts = Counter()
    for capital in (8, 40_000):
        cap = raw_units(capital*100//3, 2)
        for bps in (60, 120):
            for market, p in PLACES.items():
                first = dict(market=market, seen_ms=2_000_000, source_ms=1_999_000,
                             ask="10.01", bid="9.75", ask_size="9000", bid_size="7000")
                last = dict(first, seen_ms=2_045_000, source_ms=2_044_000,
                            ask="11.2", bid="10.099", ask_size="0.00001")
                qty = independent(capital, bps, market, first, None)["quantity"] * 10**p
                assert qty.denominator == 1
                exact = dict(last, bid_size=raw_units(int(qty), p))
                short = dict(last, bid_size=raw_units(int(qty)-1, p))
                for name, buy, sell, valid_buy, valid_sell in (
                    ("nominal", first, last, True, True),
                    ("exact_bid", first, exact, True, True),
                    ("short_bid", first, short, True, True),
                    ("missing_bid", first, None, True, False),
                    ("late_bid", first, dict(last, seen_ms=last["source_ms"]+15001), True, False),
                    ("future_bid", first, dict(last, seen_ms=last["source_ms"]-1), True, False),
                    ("short_gap", first, dict(last, source_ms=2_028_999, seen_ms=2_030_000), True, False),
                    ("boundary", first, dict(last, source_ms=2_029_000, seen_ms=2_044_000), True, True),
                    ("bad_first", dict(first, ask_size=True), last, False, True),
                    ("small_first", dict(first, ask_size="0.099"), last, True, True),
                    ("small_sale", dict(first, ask_size="0.1"), dict(last, bid="9.99"), True, True),
                    ("no_resizing", dict(first, ask_size="0.107123459"), last, True, True),
                ):
                    observed = evaluate(buy, sell, capital=capital, cap=cap, fee_bps=bps)
                    expected = independent(capital, bps, market, buy if valid_buy else None,
                                           sell if valid_sell else None)
                    compare(observed, expected, (name, capital, bps, market))
                    counts[expected["status"]] += 1
    return dict(counts)


def _unique(pairs):
    assert len(pairs) == len(dict(pairs))
    return dict(pairs)


def _load(name, pin=None):
    raw = (TEAM / name).read_bytes()
    if pin:
        assert sha256(raw).hexdigest() == pin
    record = json.loads(raw, object_pairs_hook=_unique)
    assert record["research_only"] is True and type(record["orders"]) is int and record["orders"] == 0
    assert record["venue"] == "Bitstamp"
    return record


def _receipts(record, name):
    assert record["visit"] == name
    if record["status"] == "stopped":
        return {}
    assert record["status"] == "complete"
    rules = record["rules"]
    assert set(rules) == set(PLACES)
    assert [b["market"] for b in record["books"]] == list(PLACES)
    cutoff = record["started_ns"]
    def advance(r, path):
        nonlocal cutoff
        assert r["path"] == path and r["status"] == 200
        assert re.fullmatch("[a-f0-9]{64}", r["sha256"])
        assert all(type(r[k]) is int for k in ("start_ns", "seen_ns", "elapsed_ns", "bytes"))
        assert cutoff <= r["start_ns"] <= r["seen_ns"] <= record["finished_ns"]
        assert 0 < r["bytes"] <= 4*1024**2 and r["elapsed_ns"] > 0
        cutoff = r["seen_ns"]
    advance(record["rules_receipt"], "/api/v2/markets/")
    eligible = {}
    for item in record["books"]:
        market, r, point = item["market"], item["receipt"], item["point"]
        symbol = market.replace("-", "").lower()
        advance(r, "/api/v2/order_book/"+symbol+"/")
        rule = rules[market]
        identity = (symbol, market.replace("-","/"), "SPOT", market[:3], "USD")
        assert tuple(rule[k] for k in ("market_symbol","name","market_type","base_currency","counter_currency")) == identity
        assert point["market"] == market
        assert all(type(item[k]) is int for k in ("source_seconds","source_us","age_ns"))
        assert item["source_us"]//10**6 == item["source_seconds"]
        assert point["seen_ms"] == r["seen_ns"]//10**6 and point["source_ms"] == item["source_us"]//1000
        assert item["age_ns"] == r["seen_ns"]-1000*item["source_us"]
        assert all(type(point[k]) is str and F(point[k])>0 for k in ("ask","bid","ask_size","bid_size"))
        assert F(point["bid"]) < F(point["ask"])
        if not 0 <= item["age_ns"] <= 15_000_000_000:
            continue
        if not all(rule[k] == "Enabled" for k in ("matching","trading","instant_and_market_orders")):
            continue
        if rule["base_decimals"] != {"BTC-USD":8,"ETH-USD":6,"SOL-USD":5}[market]:
            continue
        if rule["minimum_order_value"] is None or F(rule["minimum_order_value"]) != 10:
            continue
        if any(rule[k] is not None for k in ("minimum_order_amount","maximum_order_amount","maximum_order_value","tick_size")):
            continue
        eligible[market] = item
    return eligible


def _aligned(one, two):
    if one is None or two is None:
        return False
    source = (two["source_us"]-one["source_us"])*1000
    local = two["receipt"]["seen_ns"]-one["receipt"]["seen_ns"]
    return all(30*10**9 <= gap <= 3600*10**9 for gap in (source,local))


def _text(value):
    if value is None or type(value) is str:
        return value
    # All decimal products in the frozen calculations terminate.
    scaled = abs(value)
    for places in range(64):
        if scaled.denominator == 1:
            return ("-" if value < 0 else "") + (raw_units(int(scaled),places) if places else str(int(scaled)))
        scaled *= 10
    raise AssertionError("unexpected nonterminating amount")


def _predictions(evaluate):
    failed = _load("First.json", "8f55a037cc01a45f13d4ec940bb6104ce1f280b2106cbcb06e79c71af072fbcf")
    assert failed["status"] == "stopped" and failed["issue"] == "market_match" and failed["books"] == []
    first = _load("FirstBook.json", "bd6ac051626b9c621053cbe5e9c9911e5a82808c3400d9fa27f8ee9678dcb4bb")
    initial = _receipts(first, "First")
    assert len(initial) == 3
    second = _load("SecondBook.json") if (TEAM/"SecondBook.json").is_file() else None
    later = _receipts(second,"Second") if second else {}
    matching = {m:v for m,v in later.items() if _aligned(initial.get(m),v)
                and first["rules"][m]==second["rules"][m]}
    predictions = []
    for capital in (8, 40000):
        for fee_bps in (60, 120):
            for market in PLACES:
                precision = {"BTC-USD":8,"ETH-USD":6,"SOL-USD":3}[market]
                one = initial[market]["point"]
                two = matching[market]["point"] if market in matching else None
                gross_min = first["rules"][market]["minimum_order_value"]
                result = independent(capital, fee_bps, market, one, two, precision=precision, minimum=gross_min)
                observed = evaluate(one, two, capital=capital, cap=raw_units(capital*100//3,2),
                                    fee_bps=fee_bps, min_notional=gross_min, base_step=raw_units(1,precision))
                compare(observed, result, (market, capital, fee_bps))
                assert capital != 8 or result["status"]=="no_entry"
                predictions.append(dict(market=market,capital=capital,fee_bps=fee_bps,
                                        **{k:_text(v) for k,v in result.items()}))
    return dict(covered_first=len(initial),covered_second=len(later),matched=len(matching),
                second_status=second["status"] if second else "unobserved",
                predictions=predictions, observed_states=dict(Counter(r["status"] for r in predictions)))


def check():
    evaluate = runpy.run_path(str(TEAM / "stop_gap/forward.py"))["evaluate"]
    states = synthetic(evaluate)
    assert sum(states.values()) == 144
    witness = runpy.run_path(str(TEAM / "critic/parser.py"))["controls"]()
    return dict(synthetic_cases=sum(states.values()), synthetic_states=states, orders=0,
                research_only=True, **witness, **_predictions(evaluate))
