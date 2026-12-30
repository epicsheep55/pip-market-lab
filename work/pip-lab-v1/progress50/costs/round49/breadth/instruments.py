"""PIP-397. Record the denomination and original lot constraints of PIP-388."""

from decimal import Decimal, InvalidOperation
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path


RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
FEEDS = ("kucoin", "binance")
FIELDS = ("minimum", "maximum", "step", "tick", "quote_min", "quote_max", "quote_step", "min_funds")


def _require(ok, label):
    if not ok:
        raise ValueError(label)


def _read(path, pin):
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == pin, "changed source " + path.name)
    return json.loads(data)


def _positive(value):
    _require(type(value) in (str, Decimal), "expected original decimal")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError("invalid lot value") from None
    _require(number.is_finite() and number > 0, "nonpositive or nonfinite lot value")
    return number


def _summarize(rules, sales):
    _require(tuple(rules) == SYMBOLS, "instrument universe")
    limits = {}
    records = {}
    extrema = {}
    for symbol, saved in rules.items():
        _require(set(saved) == set(FIELDS), "incomplete recorded terms")
        limits[symbol] = {key: Fraction(_positive(saved[key])) for key in FIELDS}
        records[symbol] = dict(
            pair=symbol + "-USDT", denomination="USDT", unit=symbol,
            terms_source="KuCoin", **{key: str(saved[key]) for key in FIELDS},
            count=0, min_units=None, max_units=None,
            feed_counts={feed: 0 for feed in FEEDS},
            ledger_counts={f"{window}/{feed}/{charge}": 0 for window in ("full", "restart")
                           for feed in FEEDS for charge in ("0", "200")},
        )

    for row in sales:
        symbol, feed = row["symbol"], row["feed"]
        _require(symbol in limits and feed in FEEDS, "unrecognized coin or feed")
        record, bounds = records[symbol], limits[symbol]
        key = f"{row['window']}/{feed}/{row['micro']}"
        _require(key in record["ledger_counts"], "unexpected ledger")
        units = _positive(row["units"])
        qty = Fraction(units)
        _require(bounds["minimum"] <= qty <= bounds["maximum"], "base quantity bounds")
        _require(qty % bounds["step"] == 0, "base increment")
        for side in ("buy", "sell"):
            price = Fraction(_positive(row[side]))
            _require(price % bounds["tick"] == 0, side + " tick")
            # The archived instruction was base-sized. Quote increment was
            # documented separately and does not round the gross or fees.
            _require(max(bounds["min_funds"], bounds["quote_min"]) <= qty * price
                     <= bounds["quote_max"], side + " gross quote bounds")
        low, high = extrema.get(symbol, (units, units))
        extrema[symbol] = min(low, units), max(high, units)
        record["count"] += 1
        record["feed_counts"][feed] += 1
        record["ledger_counts"][key] += 1

    for symbol, (low, high) in extrema.items():
        records[symbol].update(min_units=format(low, "f"), max_units=format(high, "f"))
    return records


def check(p: Path, sales: list[dict]):
    """The caller supplies the full authenticated CSV rows, without exclusions."""
    source = p / "ideas" / "round47"
    release = _read(source / "Release.json", RELEASE)
    freeze = _read(source / "Freeze.json", release["files"]["Freeze.json"])
    _require(release["accepted_for_live_use"] is False and release["new_quote_pairs"] == 0,
             "unexpected provenance")
    rules = _read(p.parent / "teams" / "quantity_hold" / "Rules.json", freeze["rules"])
    return _summarize(rules, sales)


def tests():
    """Synthetic lot checks only. No archived ledger rows are accessed."""
    rule = dict(minimum="0.1", maximum="2", step="0.01", tick="0.05",
                quote_min="0.015", quote_max="1", quote_step="0.01", min_funds="0.02")
    terms = {s: rule.copy() for s in SYMBOLS}
    row = dict(window="full", feed="kucoin", micro="0", symbol="BTC",
               units="0.10", buy="4.25", sell="4.05")
    reverse = row | dict(window="restart", feed="binance", micro="200", units="0.20")
    high = row | dict(symbol="ETH", units="2", buy="0.50", sell="0.50")
    result = _summarize(terms, [row, reverse, high])
    btc = result["BTC"]
    controls = {
        "USDT and base unit": btc["denomination"] == "USDT" and btc["unit"] == "BTC",
        "two observed lots": (btc["count"], btc["min_units"], btc["max_units"]) == (2, "0.10", "0.20"),
        "different feeds": btc["feed_counts"] == dict(kucoin=1, binance=1),
        "overlap visible": btc["ledger_counts"]["full/kucoin/0"] ==
                           btc["ledger_counts"]["restart/binance/200"] == 1,
        "unobserved": result["TAO"]["count"] == 0 and result["TAO"]["min_units"] is None
                      and result["TAO"]["max_units"] is None,
        "inclusive upper bound": result["ETH"]["max_units"] == "2",
        "plain data": json.loads(json.dumps(result, allow_nan=False)) == result,
    }
    for name, ok in controls.items():
        _require(ok, name)
    bad = [dict(symbol="OTHER"), dict(feed="other"), dict(window="rolling"),
           dict(micro="201"), dict(units="0.09"), dict(units="2.01", buy="0.2", sell="0.2"),
           dict(units="0.101"), dict(units="NaN"), dict(units=None),
           dict(buy="4.26"), dict(sell="4.06"), dict(buy="0.15"),
           dict(sell="0.15"), dict(buy="10.05"), dict(sell="10.05")]
    for changes in bad:
        try:
            _summarize(terms, [row | changes])
        except ValueError:
            continue
        raise AssertionError(changes)
    return len(controls) + len(bad)
