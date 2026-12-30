"""Sum recorded purchase principal for whole and frozen net-leader exclusions."""
import csv
from decimal import Decimal, Inexact, InvalidOperation, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


RULES = ("daily", "25", "27", "29", "31", "35", "37", "41", "43")
FEEDS = ("kucoin", "binance")
KEYS = frozenset(product(RULES, ("full", "restart"), FEEDS, (0, 200)))
FROZEN = "a3e3b416867b55b13e3ad8e3dbe2898aa17d0619dced8a1997401487cc175387"


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _decimal(row, name):
    value = row.get(name)
    _require(type(value) is str and value.strip(), "Missing " + name)
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Malformed " + name) from exc
    _require(amount.is_finite(), "Nonfinite " + name)
    return amount


def _key(rule, row, feed):
    _require(row["micro"] in ("0", "200"), "Unexpected fee")
    key = rule, row["window"], feed, int(row["micro"])
    _require(key in KEYS, "Unexpected case")
    return key


def _principal(row, micro):
    units, buy = _decimal(row, "units"), _decimal(row, "buy")
    _require(units > 0 and buy > 0, "Nonpositive purchase quantity or price")
    amount = units * buy
    # The price already includes the archived price adjustment and tick.
    # The debit also includes commission and the extra per-side charge.
    _require(_decimal(row, "debit") == amount * Decimal("1.001") + Decimal(micro) / 1_000_000,
             "Recorded debit mismatch")
    return amount


def _sum(anchors, tables, expected):
    ledger, leaders = {}, {}
    for row in anchors:
        key = _key(row["rule"], row, row["feed"])
        _require(key not in leaders and type(row.get("net_leader")) is str,
                 "Duplicate case or missing frozen leader")
        leaders[key] = row["net_leader"]
        for scope in ("whole", "dropped"):
            ledger[key + (scope,)] = dict(sales=0, principal=Decimal(0))
    _require(leaders.keys() == expected, "Incomplete account coverage")

    seen = set()
    for rule, rows in tables:
        for row in rows:
            if rule == "daily":
                if row["signal"] != row["execution"] or row["mode"] != "daily":
                    continue
                feed = row["signal"]
            else:
                feed = row["feed"]
            key = _key(rule, row, feed)
            unique = key + (row["decision"],)
            _require(key in leaders and row["symbol"] and row["decision"] and unique not in seen,
                     "Invalid or duplicate sale")
            seen.add(unique)
            amount = _principal(row, key[3])
            for scope in ("whole", "dropped"):
                if scope == "dropped" and row["symbol"] == leaders[key]:
                    continue
                result = ledger[key + (scope,)]
                result["sales"] += 1
                result["principal"] += amount

    for anchor in anchors:
        key = _key(anchor["rule"], anchor, anchor["feed"])
        for scope, prefix in (("whole", ""), ("dropped", "net_drop_")):
            result = ledger[key + (scope,)]
            n = result["sales"]
            _require(str(n) == anchor[prefix + "sales"], "Retained count mismatch")
            _require(result["principal"] == _decimal(anchor, prefix + "buy_commission") * 1_000,
                     "Principal differs from recorded commission base")
            _require(_decimal(anchor, prefix + "buy_fixed") == Decimal(n * key[3]) / 1_000_000,
                     "Fixed fees do not match retained sales")
    return ledger


def totals(p: Path, anchors: list[dict[str, str]]):
    root = p.resolve()

    def read(name, pin):
        file = root / name
        _require(file.resolve() == file and file.is_file(), "Unexpected source path")
        blob = file.read_bytes()
        _require(sha256(blob).hexdigest() == pin, "Changed input " + name)
        return blob

    pins = json.loads(read("costs/round45/Frozen.json", FROZEN))["archived"]

    def tables():
        for rule in RULES:
            name = "source/Sales.csv" if rule == "daily" else f"ideas/round{rule}/Sales.csv"
            body = read(name, pins[name]).decode("utf-8-sig")
            yield rule, csv.DictReader(StringIO(body, newline=""), strict=True)

    with localcontext(prec=96) as ctx:
        ctx.traps[Inexact] = True
        return _sum(anchors, tables(), KEYS)


def tests():
    key = ("daily", "full", "kucoin", 200)
    a = dict(rule="daily", window="full", feed="kucoin", micro="200", net_leader="A",
             sales="3", buy_commission=".00145", buy_fixed=".0006",
             net_drop_sales="1", net_drop_buy_commission=".00045", net_drop_buy_fixed=".0002")
    x = dict(signal="kucoin", execution="kucoin", mode="daily", window="full", micro="200",
             decision="1", symbol="A", units=".25", buy="2", debit=".5007", cap=".62")
    y = dict(x, symbol="B", decision="2", units="3", buy=".15", debit=".45065")
    z = dict(x, decision="3")
    rows = [x, y, z, dict(x, execution="binance"), dict(x, mode="continuation")]
    ledger = _sum([a], [("daily", rows)], {key})
    assert ledger[key + ("whole",)] == dict(sales=3, principal=Decimal("1.45"))
    assert ledger[key + ("dropped",)] == dict(sales=1, principal=Decimal(".45"))
    assert rows[0] == x and a["net_leader"] == "A"
    other = dict(a, rule="25", net_leader="", micro="0", sales="1", buy_commission=".0005",
                 buy_fixed="0", net_drop_sales="1", net_drop_buy_commission=".0005",
                 net_drop_buy_fixed="0")
    sale = dict(x, micro="0", feed="kucoin", debit=".5005")
    ledger = _sum([other], [("25", [sale])], {("25", "full", "kucoin", 0)})
    assert all(r == dict(sales=1, principal=Decimal(".50")) for r in ledger.values())
    removed = dict(other, net_leader="A", net_drop_sales="0", net_drop_buy_commission="0")
    ledger = _sum([removed], [("25", [sale])], {("25", "full", "kucoin", 0)})
    assert ledger[("25", "full", "kucoin", 0, "dropped")] == dict(sales=0, principal=Decimal(0))
    count = 5
    invalid = [
        ([a, a], rows), ([], rows), ([a], rows + [x]), ([a], rows[:-3]),
        ([dict(a, buy_commission=".001450001")], rows),
        ([dict(a, net_drop_buy_commission=".000450001")], rows),
        ([dict(a, buy_fixed=".000599")], rows),
        ([dict(a, net_leader="B")], rows),
    ]
    for change in (dict(units=""), dict(units="-1"), dict(buy="NaN"), dict(buy="0"),
                   dict(debit=".500701"), dict(debit=".5005"), dict(micro="100")):
        invalid.append(([a], [dict(x, **change), y, z]))
    for anchors, sales in invalid:
        try:
            _sum(anchors, [("daily", sales)], {key})
        except ValueError:
            count += 1
        else:
            raise AssertionError("Inconsistent synthetic ledger accepted")
    return count
