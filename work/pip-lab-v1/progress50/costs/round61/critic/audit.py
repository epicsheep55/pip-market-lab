"""Exact reconstruction of the three-day hold. No trading, resampling or new marks."""
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction as F
from itertools import product
import json
from math import ceil, floor


START = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}
END = "2026-12-01T00:00Z"
KEYS = tuple(product(START, ("kucoin", "binance"), (0, 200)))
H = timedelta(hours=1)
USD8, ZERO = F(8), F(0)


def _csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        assert len(set(reader.fieldnames)) == len(reader.fieldnames)
        for row in reader:
            assert None not in row and None not in row.values()
            yield row


def _key(row):
    return row["window"], row["feed"], int(row["micro"])


def _read(prior):
    accounts, sales, bars = {}, defaultdict(list), {}
    for r in _csv(prior / "Accounts.csv"):
        key = _key(r)
        assert key in KEYS and key not in accounts
        accounts[key] = r
    for r in _csv(prior / "Sales.csv"):
        key = _key(r)
        assert key in accounts
        sales[key].append(r)
    for r in _csv(prior / "recovery" / "Hours.csv"):
        key = r["feed"], r["symbol"], r["hour"]
        assert key not in bars
        bars[key] = r
    printed = json.loads((prior.parents[2] / "teams" / "quantity_hold" / "Rules.json").read_bytes())
    rules = {name: {k: F(v) for k, v in fields.items()} for name, fields in printed.items()}
    assert set(accounts) == set(KEYS)
    return accounts, sales, bars, rules


def _time(when):
    d = datetime.strptime(when, "%Y-%m-%dT%H:00Z")
    assert _stamp(d) == when
    return d


def _stamp(d):
    return d.strftime("%Y-%m-%dT%H:00Z")


class Hold(ValueError):
    def __init__(self, hour, reason, cash, paid, missing=False):
        self.hour = hour
        self.missing, self.invalid = int(missing), int(not missing)
        self.unresolved = int(paid > 0)
        self.remaining_cash, self.outstanding_debit = cash, paid
        super().__init__(hour, reason, cash, paid)


def _legal(rule, price, quantity):
    return (price > 0 and not price % rule["tick"] and not quantity % rule["step"]
            and rule["minimum"] <= quantity <= rule["maximum"]
            and max(rule["min_funds"], rule["quote_min"]) <= quantity * price <= rule["quote_max"])


def _event(kind, hour, value, base, symbol="", decision="", delay=0):
    return dict(kind=kind, at=_stamp(_time(hour)+delay*H) if delay else hour, hour=hour,
                symbol=symbol, decision=decision, equity=value, base=base)


def _lot(feed, r, fee, balance, bars, rule):
    symbol, decision, entry = r["symbol"], r["decision"], r["entry"]
    opened = _time(entry)
    tick, step = rule["tick"], rule["step"]
    paid = ZERO

    def fail(hour, why, missing=False):
        raise Hold(hour, why, balance - paid, paid, missing)

    def price(when, field):
        row = bars.get((feed, symbol, when))
        if not row or row.get(field) in ("", None):
            fail(when, field, True)
        try:
            value = F(row[field])
        except (ValueError, ZeroDivisionError, TypeError):
            fail(when, field)
        if value <= 0:
            fail(when, field)
        return value

    reference = price(entry, "open")
    buy = ceil(reference * 1001 / (1000*tick)) * tick
    cap = min(F(62, 100), balance / 10)
    q = floor((cap-fee) * 1000 / (1001*buy*step)) * step
    debit = q*buy*1001/1000 + fee
    trigger = buy*17/20
    stressed = floor(trigger * 999 / (1000*tick)) * tick
    if (not _legal(rule, buy, q) or not _legal(rule, stressed, q) or q*buy < F(42, 100)
            or debit > cap or any(F(r[k]) != v for k, v in
                                  dict(units=q, buy=buy, cap=cap, debit=debit).items())):
        fail(entry, "unreconciled purchase")
    paid = debit
    path = []
    for i in range(73):
        hour = _stamp(opened + i*H)
        opening = price(hour, "open")
        # At hour 72 use the open alone. For an opening gap the first possible
        # sale is already known, regardless of the later low or close.
        timed = i == 72
        gap = not timed and opening <= trigger
        if not timed and not gap:
            low = price(hour, "low")
            if low > opening:
                fail(hour, "low exceeds open")
            if low > trigger:
                close = price(hour, "close")
                if close < low:
                    fail(hour, "close below low")
                mark = floor(close * 999 / (1000*tick)) * tick
                value = q * mark * 999/1000 - fee
                if not _legal(rule, mark, q) or value <= 0:
                    fail(hour, "illegal mark")
                path.append(_event("mark", hour, balance-paid+value, balance, symbol, decision, 1))
                continue
        source = opening if timed or gap else trigger
        delay = int(not timed and not gap)
        sale = floor(source * 999 / (1000*tick)) * tick
        credit = q * sale * 999/1000 - fee
        gross = q * (source-reference)
        net = credit - paid
        settled = balance + net
        if (not _legal(rule, sale, q) or credit <= 0 or r["exit"] != hour
                or r["reason"] != ("time" if timed else "stop")
                or any(F(r[k]) != v for k, v in dict(sell=sale, credit=credit, net=net,
                                                       gross=gross, settled=settled).items())):
            fail(hour, "unreconciled sale")
        path.append(_event("sale", hour, settled, settled, symbol, decision, delay))
        stop = None
        if not timed and net < 0:
            stop = dict(loss=-net, drag=gross-q*(sale-buy), commissions=q*(buy+sale)/1000,
                        fixed=2*fee, gross_loss=-gross, decision=decision, entry=entry,
                        exit=hour, symbol=symbol, hours=i, delay=delay)
            assert stop["loss"] == sum(stop[k] for k in ("gross_loss", "drag", "commissions", "fixed"))
        return path, stop
    raise AssertionError("no exit by scheduled hour")


def _fall(path, end=END):
    # Keep the most recent equally high start. Strict updates retain the
    # earliest trough for equal losses. Index order preserves simultaneous events.
    high = peak = trough = 0
    worst = ZERO
    for i, point in enumerate(path):
        if point["equity"] >= path[high]["equity"]:
            high = i
        fall = path[high]["equity"] - point["equity"]
        if fall > worst:
            peak, trough, worst = high, i, fall
    p, t = path[peak], path[trough]
    recovery = next((e["at"] for e in path[trough:] if e["equity"] >= p["equity"]), None)
    return dict(drop=worst, peak=p, trough=t, recovery=recovery, censored=recovery is None,
                fall_hours=(_time(t["at"]) - _time(p["at"])) // H,
                underwater_hours=(_time(recovery or end) - _time(p["at"])) // H)


def _split(path, fall):
    high = path[0]["equity"]
    open_drop, lot_loss, open_at, lot_at = ZERO, ZERO, None, None
    for point in path:
        value = point["equity"]
        if point["kind"] != "mark":
            high = max(high, value)
        else:
            if high - value > open_drop:
                open_drop, open_at = high-value, point
            if point["base"] - value > lot_loss:
                lot_loss, lot_at = point["base"]-value, point
        if point is fall["trough"]:
            prior = high - point["base"]
            paper = fall["peak"]["equity"] - high
            current = point["base"] - value
    assert prior + paper + current == fall["drop"]
    return dict(open_drop=open_drop, lot_loss=lot_loss, open_at=open_at, lot_at=lot_at,
                prior_settled=prior, paper_peak=paper, current_loss=current)


def _account(key, original, trades, bars, rules):
    window, feed, micro = key
    first = START[window]
    path = [_event("start", first, USD8, USD8)]
    stops, gross = [], ZERO
    for row in trades:
        assert first <= row["decision"] < row["entry"] <= row["exit"] < END
        if len(path) > 1:
            assert path[-1]["hour"] < row["decision"]
        new, stop = _lot(feed, row, F(micro, 10**6), path[-1]["equity"], bars, rules[row["symbol"]])
        path.extend(new)
        if stop is not None:
            stops.append(stop)
        gross += F(row["gross"])
    assert all(a["at"] <= b["at"] for a, b in zip(path, path[1:]))
    settled = _fall([e for e in path if e["kind"] != "mark"])
    marked = _fall(path)
    cash = path[-1]["equity"]
    assert F(original["cash"]) == F(original["remaining_cash"]) == cash
    assert F(original["gross"]) == gross and F(original["cost"]) == gross + USD8 - cash
    assert F(original["drawdown"]) == settled["drop"] <= marked["drop"]
    assert F(original["outstanding_debit"]) == 0 and not original["problem"]
    assert int(original["missing"]) == int(original["unresolved"]) == 0
    assert int(original["sales"]) == len(trades) and int(original["stops"]) == len(stops)
    return dict(sales=len(trades), stops=len(stops), marks=len(path)-1-len(trades),
                missing=0, invalid=0, unresolved=0, cash=cash, settled=settled, marked=marked,
                hidden=_split(path, marked), worst_stop=max(stops, key=lambda s: s["loss"], default=None)), path


def _match(actual, expected, label):
    if isinstance(expected, dict):
        assert isinstance(actual, dict), label
        return sum(_match(actual[k], v, (label, k)) for k, v in expected.items())
    kind = Decimal if type(expected) is F else type(expected)
    assert type(actual) is kind and actual == expected, (label, actual, expected)
    return 1


def check(prior, rows, paths):
    accounts, sales, bars, rules = _read(prior)
    covered = Counter()
    seen = set()
    for row, actual_path in zip(rows, paths, strict=True):
        key = _key(row)
        assert type(row["micro"]) is int and key in KEYS and key not in seen
        seen.add(key)
        expected, path = _account(key, accounts[key], sales[key], bars, rules)
        covered["summary_fields"] += _match(row, expected, key)
        for i, (given, target) in enumerate(zip(actual_path, path, strict=True)):
            covered["path_fields"] += _match(given, target, (key, i))
            covered["events"] += 1
        covered["accounts"] += 1
        for field in ("sales", "marks", "stops", "missing", "invalid", "unresolved"):
            covered[field] += expected[field]
    assert set(KEYS) == seen and covered["sales"] == 420
    return dict(covered)


def tests():
    start = datetime(2025, 8, 1)
    def hour(i):
        return _stamp(start+i*H)

    entry = hour(1)
    rule = dict(minimum=F(1), maximum=F(100), step=F(1), tick=F(".00001"),
                quote_min=F(".01"), quote_max=F(10), min_funds=F(".01"))
    timed = dict(decision=hour(0), symbol="A", entry=entry, exit=hour(73), reason="time",
                 units="2", buy=".3003", sell=".31968", debit=".6012006", credit=".63872064",
                 net=".03752004", gross=".04", settled="8.03752004", cap=".62")
    bars = {("x", "A", hour(i)): dict(open=".30", low=".28", close=".31") for i in range(1, 73)}
    bars["x", "A", hour(73)] = dict(open=".32")
    def run(source, record=timed):
        return _lot("x", record, ZERO, USD8, source, rule)

    path, stop = run(bars)
    assert len(path) == 73 and stop is None and path[-1]["kind"] == "sale"
    assert path[-2]["at"] == path[-1]["at"] == hour(73)
    assert path[-1]["base"] == path[-1]["equity"] == F("8.03752004")
    hit = timed | dict(reason="stop", exit=hour(2), sell=".25499", credit=".50947002",
                       net="-.09173058", gross="-.08949", settled="7.90826942")
    crossed = bars | {("x", "A", hour(2)): dict(open=".30", low=".255255")}
    marks, stop = run(crossed, hit)
    assert len(marks) == 2 and marks[-1]["at"] == hour(3) and stop["delay"] == 1
    assert stop["loss"] == F(".09173058") and stop["hours"] == 1
    gap = bars | {("x", "A", hour(2)): dict(open=".255255")}
    marks, stop = run(gap, hit)
    assert marks[0]["at"] == marks[1]["at"] == hour(2) and stop["delay"] == 0
    bad = [
        (bars | {("x", "A", hour(1)): {}}, timed, 1, 1),
        (bars | {("x", "A", hour(6)): {}}, timed, 6, 1),
        (bars | {("x", "A", hour(4)): dict(open=".30", low=".28", close="6")}, timed, 4, 0),
        (bars | {("x", "A", hour(73)): {}}, timed, 73, 1),
        (crossed, timed, 2, 0), (bars, timed | dict(credit=".63872065"), 73, 0),
    ]
    for source, record, index, absent in bad:
        try:
            run(source, record)
        except Hold as exc:
            assert exc.hour == hour(index) and exc.missing == absent and exc.invalid == 1-absent
            assert exc.outstanding_debit == (ZERO if index == 1 else F(".6012006"))
            assert exc.remaining_cash + exc.outstanding_debit == 8
        else:
            raise AssertionError("missing or inconsistent observation accepted")
    points = [_event("start", hour(0), USD8, USD8),
              _event("mark", hour(1), F(9), USD8, delay=1),
              _event("mark", hour(2), F(9), USD8, delay=1),
              _event("mark", hour(3), F(7), USD8, delay=1),
              _event("sale", hour(4), F(7), F(7)),
              _event("mark", hour(9), F(9), F(7), delay=1)]
    fall = _fall(points)
    assert fall["peak"] == points[2] and fall["trough"] == points[3] and fall["fall_hours"] == 1
    assert fall["recovery"] == hour(10) and fall["underwater_hours"] == 7
    hidden = _split(points, fall)
    assert hidden["paper_peak"] == hidden["current_loss"] == 1 and hidden["prior_settled"] == 0
    assert hidden["lot_at"] == hidden["open_at"] == points[3]
    censored = _fall(points[:-1], hour(20))
    assert censored["censored"] and censored["recovery"] is None and censored["underwater_hours"] == 17
    zero = _fall(points[:3])
    assert zero["drop"] == 0 and zero["recovery"] == hour(0) and zero["peak"] == zero["trough"]
    try:
        _match(dict(equity=Decimal("8.000001")), {"equity": USD8}, "altered")
    except AssertionError:
        return 19
    raise AssertionError("altered path accepted")
