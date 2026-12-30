"""Later Binance venue evidence only. Do not reprice or rescore any order."""
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import json


COINS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
PAIRS = tuple(coin + "USDT" for coin in COINS)
DETAILED = ("BNBUSDT", "BTCUSDT", "ETHUSDT", "XRPUSDT")
END = datetime(2026, 11, 30, 18, tzinfo=UTC)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique(pairs):
    record = dict(pairs)
    _require(len(record) == len(pairs), "Repeated JSON key")
    return record


def _minimums(values):
    # field/sample.py 65-71,141-151 keeps a positive notional from exchangeInfo.
    # A USDC alternative or a second reading of another pair cannot fill a gap.
    relevant = {k for k in values if k.endswith("USDT")}
    _require(relevant == set(PAIRS), "Expected seven exact USDT pairs")
    _require(all(type(values[p]) is str and Decimal(values[p]) == 5 for p in PAIRS),
             "Unexpected Binance minimum")
    return {pair: values[pair] for pair in PAIRS}


def _details(rows, rules):
    _require(len(rows) == len({r["symbol"] for r in rows}) == 12,
             "Expected twelve distinct detail records")
    matched = {r["symbol"]: r for r in rows if r["symbol"] in PAIRS}
    _require(set(matched) == set(DETAILED), "Unexpected overlap with study pairs")
    detail = {}
    for pair in DETAILED:
        row = matched[pair]
        asof = datetime.strptime(row["asof"], "%Y-%m-%d %H:%M:%S UTC").replace(tzinfo=UTC)
        server = datetime.fromtimestamp(row["server_time"] // 1000, UTC)
        _require(END < server <= asof and row["status"] == "TRADING" and row["permitted"] is True,
                 "Expected a later spot reference")
        rule, = row["notional"]
        lot, = row["size"]
        _require(rule["filterType"] == "NOTIONAL" and Decimal(rule["minNotional"]) == 5
                 and rule["applyMinToMarket"] is True and rule["avgPriceMins"] == 5
                 and lot["filterType"] == "LOT_SIZE", "Missing market or lot evidence")
        proxy = rules[pair[:-4]]
        different = [key for key, venue in (("minimum", "minQty"), ("maximum", "maxQty"),
                                            ("step", "stepSize"))
                     if Decimal(proxy[key]) != Decimal(lot[venue])]
        detail[pair] = dict(asof=row["asof"], minimum=rule["minNotional"],
                            applies_to_market=True, averaging_minutes=5,
                            lot_size=lot, differing_lot_fields=different)
    return detail


def verify(lab):
    """Verify saved filter extracts against their receipts, excluding quotes."""
    def digest(name):
        return sha256((lab / name).read_bytes()).hexdigest()

    def read(name):
        return json.loads((lab / name).read_bytes(), object_pairs_hook=_unique, parse_float=Decimal)

    rules = read("teams/quantity_hold/Rules.json")
    _require(tuple(rules) == COINS and all(Decimal(v["min_funds"]) == Decimal("0.1")
                                           for v in rules.values()), "Unexpected proxy rules")
    design = read("field/Design.json")
    terms = design["terms"]
    receipt = read("field/comparison-6.json")
    _require(digest("field/Design.json") == receipt["study"]
             and digest("field/sample.py") == terms["code"]["sample.py"]
             and tuple(s for s in terms["symbols"] if s.endswith("USDT")) == PAIRS,
             "Field plan or collector mismatch")
    snapshots = []
    for stage in ("0", "1"):
        path = "field/" + stage + ".json"
        _require(digest(path) == receipt["raw"][stage], "Unverified snapshot")
        saved = read(path)
        _require(saved["stage"] == stage and saved["halt"] is False
                 and saved["plan"] == receipt["study"], "Wrong snapshot stage or plan")
        request, = [item for item in saved["attempts"] if item["method"] == "exchangeInfo"]
        start, stop = terms["windows"][stage]
        at = datetime.fromtimestamp(int(request["end"]), UTC)
        _require(request["status"] == 200 and len(request["digest"]) == 64
                 and start <= request["at"] <= request["end"] <= stop and at > END,
                 "Unexpected exchange information timing or status")
        snapshots.append(dict(path=path, exchange_info_end_utc=at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                              minimum_usdt=_minimums(saved["min"])))
    source = read("three_places/Source.json")
    _require(digest("three_places/Reference.json") == source["sources"]["Reference.json"],
             "Detail extract digest mismatch")
    reference = read("three_places/Reference.json")
    _require(reference["provider"] == "Binance public spot exchange information, one symbol per request",
             "Wrong detail source")
    details = _details(reference["market"], rules)
    return dict(pairs=list(PAIRS), later_minimum_snapshots=snapshots,
                minimum_observations=sum(len(r["minimum_usdt"]) for r in snapshots),
                later_market_and_lot_details=details,
                without_market_flag_or_lot=[p for p in PAIRS if p not in details],
                proxy_minimum_usdt="0.1", later_minimum_usdt="5",
                complete_dated_binance_rule_sets_in_window=0,
                binance_fee_verified=False, binance_price_tick_verified=False,
                scope="The applied table is a KuCoin proxy. Later Binance records cannot date historical limits.")


def tests():
    """Only invented records. Check exact denominators, duplicates and conflicts."""
    minima = dict.fromkeys(PAIRS, "5")
    assert len(_minimums(dict(minima, SOLUSDC="1"))) == 7
    rules = {coin: dict(minimum="1", maximum="100", step="0.1") for coin in COINS}
    rows = [dict(symbol=p, asof="2026-12-10 00:00:00 UTC", server_time=1_796_860_800_000,
                 status="TRADING", permitted=True,
                 notional=[dict(filterType="NOTIONAL", minNotional="5",
                                applyMinToMarket=True, avgPriceMins=5)],
                 size=[dict(filterType="LOT_SIZE", minQty="1", maxQty="20", stepSize="1")])
            for p in DETAILED + tuple("OTHER" + str(i) for i in range(8))]
    result = _details(rows, rules)
    assert tuple(result) == DETAILED
    assert all(item["differing_lot_fields"] == ["maximum", "step"] for item in result.values())
    wrong = dict(minima)
    wrong["SOLUSDC"] = wrong.pop("SOLUSDT")
    cases = (
        (_minimums, (wrong,)),
        (_minimums, (dict(minima, TAOUSDT="0.1"),)),
        (_unique, ([("SOLUSDT", "5"), ("SOLUSDT", "5")],)),
        (_details, (rows[:-1], rules)),
        (_details, (rows[1:] + [rows[1]], rules)),
        (_details, ([dict(rows[0], symbol="ZECUSDT")] + rows[1:], rules)),
        (_details, ([dict(rows[0], server_time=1)] + rows[1:], rules)),
        (_details, ([dict(rows[0], notional=[dict(rows[0]["notional"][0],
                                                 applyMinToMarket=False)])] + rows[1:], rules)),
    )
    for function, args in cases:
        try:
            function(*args)
        except ValueError:
            continue
        raise AssertionError("An inconsistent synthetic record passed")
    return 3 + len(cases)
