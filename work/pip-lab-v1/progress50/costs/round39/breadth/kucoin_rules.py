"""PIP-364. Offline symbol limits and public fee metadata only."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
import re


SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FIELDS = {
    "step": "baseIncrement", "minimum": "baseMinSize", "maximum": "baseMaxSize",
    "quote_step": "quoteIncrement", "quote_min": "quoteMinSize",
    "quote_max": "quoteMaxSize", "tick": "priceIncrement", "min_funds": "minFunds",
}
URL = {"rules": "https://api.kucoin.com/api/v2/symbols",
       "fees": "https://api.kucoin.com/api/v1/market/allTickers"}


def _require(ok, label):
    if not ok:
        raise ValueError(label)


def _utc(dt):
    _require(dt.utcoffset() is not None, "missing offset")
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _capture(doc, kind):
    _require(doc.get("url") == URL[kind] and doc.get("status") == 200
             and doc.get("method") == "GET" and doc.get("total") == 969, kind)
    server = _utc(parsedate_to_datetime(doc["date"]))
    begin = _utc(datetime.fromisoformat(doc["start"]))
    end = _utc(datetime.fromisoformat(doc["end"]))
    expected = "13" if kind == "rules" else "15"
    _require(server == "2026-12-28T23:01:" + expected + "Z", "wrong server date")
    _require(begin.startswith("2026-12-28T23:01:") and begin <= end, "capture interval")
    result = dict(server_utc=server, requested_utc=begin, received_utc=end,
                  endpoint=doc["url"], listed=doc["total"])
    if kind == "fees":
        stamp = doc.get("time")
        _require(type(stamp) is int and stamp == 1_798_498_875_613, "ticker clock")
        seconds, ms = divmod(stamp, 1_000)
        result["exchange_utc"] = _utc(datetime.fromtimestamp(seconds, UTC) + timedelta(milliseconds=ms))
    return result


def _index(rows):
    _require(type(rows) is list and len(rows) == len(SYMBOLS), "row count")
    mapped = {row.get("symbol"): row for row in rows}
    _require(set(mapped) == {coin + "-USDT" for coin in SYMBOLS}, "missing or duplicate pair")
    return mapped


def _compare(printed, rule_rows, fee_rows):
    _require(tuple(printed) == SYMBOLS, "printed order")
    limits, fees = _index(rule_rows), _index(fee_rows)
    counts = {}
    for coin in SYMBOLS:
        pair = coin + "-USDT"
        rule, fee = limits[pair], fees[pair]
        _require(rule.get("baseCurrency") == coin and rule.get("quoteCurrency") == "USDT"
                 and rule.get("name") == fee.get("symbolName") == pair, pair + " identity")
        _require(rule.get("enableTrading") is True and rule.get("callauctionIsEnabled") is False,
                 pair + " trading flags")
        _require(rule.get("feeCurrency") == "USDT" and rule.get("takerFeeCoefficient") == "1.00"
                 and fee.get("takerCoefficient") == "1" and fee.get("takerFeeRate") == "0.001",
                 pair + " fee")
        _require(set(printed[coin]) == set(FIELDS), pair + " fields")
        counts[coin] = 0
        for name, source in FIELDS.items():
            value = rule.get(source)
            _require(type(value) is str and re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", value)
                     and any(n in "123456789" for n in value) and value == printed[coin][name],
                     pair + " " + name)
            counts[coin] += 1
    return counts


def verify(lab):
    """Compare retained files with the historical references, ignoring quote prices."""
    teams = Path(lab) / "teams"
    spot, hold = teams / "spot_fit_213", teams / "quantity_hold"
    spot_refs = json.loads((spot / "Receipt.json").read_bytes())["sha256"]
    inputs = json.loads((hold / "Freeze.json").read_bytes())["inputs"]
    outputs = json.loads((hold / "Receipt.json").read_bytes())["outputs"]
    hashes = {}

    def checked(path, *recorded):
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        _require(all(ref == digest for ref in recorded), "archive mismatch " + path.name)
        hashes[path.name] = digest
        return data

    def retained(name):
        return json.loads(checked(spot / name, spot_refs[name], inputs["teams/spot_fit_213/" + name]))

    rules, fees = retained("kucoin_rules.json"), retained("kucoin_quotes.json")
    printed = json.loads(checked(hold / "Rules.json", outputs["Rules.json"]))
    checked(spot / "Sources.md", spot_refs["Sources.md"])
    plan = checked(hold / "Plan.md", inputs["teams/quantity_hold/Plan.md"])
    _require(b"Each side charges 10 basis points in USDT." in plan, "modeled fee")
    counts = _compare(printed, rules["items"], fees["items"])
    return dict(
        checked_fields=sum(counts.values()), fields_per_symbol=counts, field_map=FIELDS.copy(),
        fee_pairs=len(counts), taker_rate="0.001", coefficient="1", fee_currency="USDT",
        rules_capture=_capture(rules, "rules"), fee_capture=_capture(fees, "fees"),
        retained_sha256=hashes,
        caveats=[
            "The December snapshot postdates the modeled decisions. Historical terms are unverified.",
            "The KuCoin rules applied to Binance closes are a proxy. Binance terms are separate.",
            "Account access, regional restrictions, effective fee, rounding and settlement remain unknown.",
            "Quote increment is recorded but does not quantize a base-sized instruction.",
            "Retained fields cannot recover discarded payloads or prove depth, fills or price-band eligibility.",
        ],
    )


def tests():
    """Reject isolated mutations of synthetic metadata without reading price inputs."""
    printed, rules, fees = {}, [], []
    for i, coin in enumerate(SYMBOLS):
        pair = coin + "-USDT"
        printed[coin] = {name: str(10 * i + j) for j, name in enumerate(FIELDS, 1)}
        rules.append(dict(symbol=pair, name=pair, baseCurrency=coin, quoteCurrency="USDT",
                          enableTrading=True, callauctionIsEnabled=False, feeCurrency="USDT",
                          takerFeeCoefficient="1.00",
                          **{source: printed[coin][name] for name, source in FIELDS.items()}))
        fees.insert(0, dict(symbol=pair, symbolName=pair, takerCoefficient="1", takerFeeRate="0.001"))
    if sum(_compare(printed, rules, fees).values()) != 56:
        raise AssertionError("out-of-order metadata")
    changes = [(1, 0, field, "999") for field in FIELDS.values()]
    changes.extend([
        (0, "BTC", "tick", "999"), (1, 0, "baseCurrency", "BTC"),
        (1, 0, "quoteCurrency", "USD"), (1, 0, "feeCurrency", "BNB"),
        (1, 0, "enableTrading", 1), (1, 0, "callauctionIsEnabled", True),
        (1, 0, "takerFeeCoefficient", "0.9"), (2, 0, "takerFeeRate", "0.002"),
        (2, 0, "takerCoefficient", "2"), (2, 0, "symbol", fees[1]["symbol"]),
        (2, 0, "symbolName", "OTHER-USDT"),
    ])
    for part, row, key, value in changes:
        inputs = deepcopy((printed, rules, fees))
        inputs[part][row][key] = value
        try:
            _compare(*inputs)
        except ValueError:
            continue
        raise AssertionError((part, row, key))

    capture = dict(url=URL["fees"], method="GET", status=200, total=969,
                   date="Mon, 28 Dec 2026 23:01:15 GMT", time=1_798_498_875_613,
                   start="2026-12-29T01:01:16+02:00", end="2026-12-29T01:01:17+02:00")
    if _capture(capture, "fees")["exchange_utc"] != "2026-12-28T23:01:15.613000Z":
        raise AssertionError("UTC conversion")
    edits = dict(status=403, url=URL["rules"], time=capture["time"]+1,
                 date="Tue, 29 Dec 2026 23:01:15 GMT")
    for key, value in edits.items():
        try:
            _capture(capture | {key: value}, "fees")
        except ValueError:
            continue
        raise AssertionError(key)
    return 2 + len(changes) + len(edits)
