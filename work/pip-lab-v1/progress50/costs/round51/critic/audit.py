"""Independent exact replay. Only frozen choices, sparse hours and lot rules are read."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction as F
from itertools import product
import json
from math import ceil, floor


STARTS = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
FEEDS = ("kucoin", "binance")
KEYS = tuple(product(STARTS, FEEDS, (0, 200, 600, 30_000)))
H = timedelta(hours=1)
BUY, SALE = F(1001, 1000), F(999, 1000)
ZERO, INITIAL = F(0), F(8)


def _utc(d):
    return d.strftime("%Y-%m-%dT%H:00Z")


def _parse(s):
    d = datetime.strptime(s, "%Y-%m-%dT%H:00Z")
    assert _utc(d) == s
    return d


def _csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        assert len(reader.fieldnames) == len(set(reader.fieldnames))
        for r in reader:
            assert None not in r and None not in r.values()
            yield r


def _load(p):
    archive = p / "ideas" / "round47" / "critic"
    rules = json.loads((p.parent / "teams" / "quantity_hold" / "Rules.json").read_bytes())
    assert set(rules) == set("BNB BTC ETH SOL TAO XRP ZEC".split())
    for name, terms in rules.items():
        rules[name] = {k: F(v) for k, v in terms.items()}
        assert min(rules[name].values()) > 0
    choices, bars = {f: {} for f in FEEDS}, {f: {} for f in FEEDS}
    expected = STARTS["full"]
    for row in _csv(archive / "Choices.csv"):
        assert row["decision"] == _utc(expected)
        for feed in FEEDS:
            assert row[feed] == "" or row[feed] in rules
            choices[feed][expected] = row[feed]
        expected += 6 * H
    assert expected == END
    for row in _csv(archive / "Hours.csv"):
        book = bars[row["feed"]]
        k = row["symbol"], _parse(row["hour"])
        assert k[0] in rules and k not in book
        book[k] = tuple(F(row[x]) for x in ("open", "low", "close"))
    return choices, bars, rules


class Missing(ValueError):
    """No inferred proceeds. Keep the unrecovered debit in the diagnostic."""
    def __init__(self, key, available, paid):
        self.remaining_cash, self.outstanding_debit = available, paid
        self.missing, self.unresolved = 1, int(paid > 0)
        super().__init__(key, self.missing, self.unresolved, available, paid)


def _legal(rule, units, price):
    return (price > 0 and price % rule["tick"] == 0 and
            rule["minimum"] <= units <= rule["maximum"] and units % rule["step"] == 0
            and max(rule["quote_min"], rule["min_funds"]) <= units*price <= rule["quote_max"])


def _fit(reference, rule, cap, fee):
    step, tick = rule["step"], rule["tick"]
    buy = ceil(reference * BUY / tick) * tick
    per_lot = buy * step * BUY
    n = floor((cap - fee) / per_lot)
    units = n * step
    debit = units * buy * BUY + fee
    assert debit <= cap < debit + per_lot
    if n <= 0 or units * buy < F(42, 100) or not _legal(rule, units, buy):
        return None
    # Adjust the full buy before any downward rounding of the stressed sale.
    stress = floor(buy * F(17, 20) * SALE / tick) * tick
    return (units, buy, debit) if _legal(rule, units, stress) else None


def _replay(start, end, choices, bars, rules, micro):
    fee = F(micro, 1_000_000)
    balance, peak, drawdown = INITIAL, INITIAL, ZERO
    paid = ZERO
    pending = None
    sales, reviews = [], []
    data = Counter()
    totals = defaultdict(F)

    def bar(symbol, when):
        key = symbol, when
        row = bars.get(key)
        if not row or not (0 < row[1] <= min(row[0], row[2])):
            raise Missing(key, balance, paid)
        data["hour_checks"] += 1
        return row

    # Walk the clock instead of posting a sale early. An exit at D still
    # occupies that review. Blank nominations always take priority.
    d = start
    while d < end:
        if (d - start) % (6 * H) == timedelta():
            symbol = choices[d]
            review = dict(decision=_utc(d), symbol=symbol, available=balance,
                          cap="", close_units="", open_units="")
            if not symbol:
                status = "blank"
            elif pending is not None:
                status = "busy"
            elif d + 25*H >= end:
                status = "late"
            else:
                rule = rules[symbol]
                cap = review["cap"] = min(F(62, 100), balance / 10)
                planned = _fit(bar(symbol, d-H)[2], rule, cap, fee)
                status = "close"
                if planned:
                    review["close_units"] = planned[0]
                    raw_entry = bar(symbol, d+H)[0]
                    fill = _fit(raw_entry, rule, cap, fee)
                    status = "open"
                    if fill:
                        status = "bought"
                        units, buy, amount = fill
                        review["open_units"] = units
                        pending = (d+H, symbol, raw_entry, units, buy, amount, cap)
            review["status"] = status
            reviews.append(review)
            data[status] += 1

        if pending is not None and d >= pending[0]:
            bought, asset, opening, units, buy, debit, cap = pending
            if d == bought:
                assert not paid
                paid = debit
                balance -= debit
            raw, low, close = bar(asset, d)
            cut = F(17, 20) * buy
            timed = d == bought + 24*H
            tick = rules[asset]["tick"]
            if timed or low <= cut:
                ref = raw if timed else min(raw, cut)
                sell = floor(ref * SALE / tick) * tick
                credit = units * sell * SALE - fee
                if not _legal(rules[asset], units, sell) or credit <= 0:
                    raise Missing((asset, d, "invalid sale"), balance, paid)
                net = credit - paid
                balance += credit
                paid = ZERO
                gross = units * (ref - opening)
                assert gross >= net
                sales.append(dict(decision=_utc(bought-H), symbol=asset, entry=_utc(bought),
                                  exit=_utc(d), reason="time" if timed else "stop", units=units,
                                  buy=buy, sell=sell, debit=debit, credit=credit, net=net,
                                  gross=gross, settled=balance, cap=cap))
                peak = max(peak, balance)
                drawdown = max(drawdown, peak - balance)
                totals[asset] += net
                pending = None
            else:
                mark = floor(close * SALE / tick) * tick
                if not _legal(rules[asset], units, mark) or units * mark * SALE - fee <= 0:
                    raise Missing((asset, d, "invalid holding mark"), balance, paid)
        d += H

    assert not paid and pending is None and data["bought"] == len(sales)
    positive = [s for s in sales if s["net"] > 0]
    biggest = max(positive, key=lambda s: s["net"], default={"net": ZERO})["net"]
    leaders = [(-value, name) for name, value in totals.items() if value > 0]
    inverse, top = min(leaders, default=(ZERO, ""))
    gross_sum = sum((s["gross"] for s in sales), ZERO)
    assert balance == INITIAL + sum(totals.values(), ZERO)
    summary = dict(sales=len(sales), cash=balance, no_best=balance-biggest,
                   no_asset=balance+inverse, top=top, missing=0, unresolved=0,
                   positive=len(positive), stops=sum(s["reason"] == "stop" for s in sales),
                   gross=gross_sum, cost=gross_sum+INITIAL-balance, drawdown=drawdown,
                   refused_close=data["close"], refused_open=data["open"],
                   no_zec=balance-totals.get("ZEC", ZERO), outstanding_debit=paid,
                   remaining_cash=balance, problem="")
    return summary, reviews, sales, data


def _compare(actual, expected, key):
    for field, target in expected.items():
        value = actual[field]
        kind = Decimal if type(target) is F else type(target)
        assert type(value) is kind and value == target, (key, field, value, target)
    return len(expected)


def check(p, accounts, reviews, sales):
    choices, bars, rules = _load(p)
    groups = []
    for records in (accounts, reviews, sales):
        cases = {k: [] for k in KEYS}
        for row in records:
            key = row["window"], row["feed"], row["micro"]
            assert key in cases and type(key[2]) is int
            cases[key].append(row)
        groups.append(cases)
    coverage = Counter()
    for key in KEYS:
        window, feed, fee = key
        summary, trace, trades, counts = _replay(STARTS[window], END, choices[feed], bars[feed], rules, fee)
        coverage["hour_checks"] += counts["hour_checks"]
        coverage["stops"] += summary["stops"]
        coverage["missing"] += summary["missing"]
        coverage["unresolved"] += summary["unresolved"]
        for label, index, expected in (("accounts", 0, [summary]), ("reviews", 1, trace), ("sales", 2, trades)):
            actual = groups[index][key]
            assert len(actual) == len(expected), (key, label, len(actual), len(expected))
            for target, row in zip(expected, actual, strict=True):
                coverage["fields"] += _compare(row, target, (key, label, target.get("decision")))
                coverage[label] += 1
    return dict(coverage)


def tests():
    start = datetime(2025, 1, 1)
    end = start + 36*H
    choices = {start+i*H: "ZEC" for i in range(0, 36, 6)}
    choices[start+6*H] = ""
    rule = dict(minimum=F(1), maximum=F(100), step=F(1), tick=F(".00001"),
                quote_min=F(".01"), quote_max=F(100), min_funds=F(".01"), quote_step=F(1))
    bars = {("ZEC", start+i*H): (F(".30"), F(".29"), F(".30")) for i in range(-1, 26)}

    def replay(source, fee=0, schedule=choices):
        return _replay(start, end, schedule, source, {"ZEC": rule}, fee)

    # Directional stop threshold is 0.255255. A timed exit ignores its own low.
    bars["ZEC", start+25*H] = (F(".32"), F(".10"), F(".32"))
    case, trace, trades, _ = replay(bars)
    assert [x["status"] for x in trace] == ["bought", "blank", "busy", "busy", "busy", "late"]
    assert len(trades) == 1 and trades[0]["reason"] == "time" and trades[0]["gross"] == F(".04")
    assert case["cash"] > 8 and case["no_zec"] == case["no_best"] == case["no_asset"] == 8
    assert case["drawdown"] == 0
    stop = bars | {("ZEC", start+12*H): (F(".30"), F(".255255"), F(".30"))}
    summary, trace, trades, _ = replay(stop, 600)
    assert trace[2]["status"] == "busy" and trace[2]["available"] == 8 - trades[0]["debit"]
    assert trace[3]["status"] == "late" and trace[3]["available"] == summary["cash"]
    assert summary["stops"] == 1 and trades[0]["gross"] == 2 * (F(".255255") - F(".30"))
    assert summary["drawdown"] == 8 - summary["cash"] and summary["top"] == ""
    gap = bars | {("ZEC", start+H): (F(".30"), F(".25"), F(".30"))}
    assert replay(gap)[2][0]["entry"] == replay(gap)[2][0]["exit"]
    gap = bars | {("ZEC", start+2*H): (F(".24"), F(".23"), F(".24"))}
    assert replay(gap)[2][0]["gross"] == F("-.12")
    # Entry is sized again, even after prior-close sizing succeeds.
    changed = bars | {("ZEC", start-H): (F(".42"), F(".42"), F(".42"))}
    review = replay(changed)[1][0]
    assert review["close_units"] == 1 and review["open_units"] == 2
    refused = bars | {("ZEC", start+H): (F(".32"), F(".32"), F(".32"))}
    assert replay(refused)[1][0]["status"] == "open"
    assert replay(bars, 30_000)[1][0]["status"] == "close"
    blank, _, _, _ = replay({}, schedule=dict.fromkeys(choices, ""))
    assert blank["cash"] == 8 and blank["sales"] == 0
    for index in (-1, 1, 12, 25):
        incomplete = bars.copy()
        del incomplete["ZEC", start+index*H]
        try:
            replay(incomplete)
        except Missing as exc:
            assert exc.outstanding_debit == (F(".6012006") if index > 1 else 0)
            assert exc.remaining_cash + exc.outstanding_debit == 8
        else:
            raise AssertionError(("unavailable observation accepted", index))
    # Positive close and no stop, yet the two-unit sale exceeds quote_max.
    invalid = bars | {("ZEC", start+3*H): (F(".30"), F(".29"), F(51))}
    try:
        replay(invalid)
    except Missing as exc:
        assert exc.args[0][-1] == "invalid holding mark" and exc.outstanding_debit == F(".6012006")
    else:
        raise AssertionError("illegal holding mark accepted")
    try:
        _compare({"cash": Decimal("8.000001")}, {"cash": INITIAL}, "altered")
    except AssertionError:
        return 20
    raise AssertionError("one-millionth error accepted")
