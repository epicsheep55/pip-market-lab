"""SOL-M1 independent calculation. Integer amounts and exact fixed-point prices."""
from calendar import monthrange
from csv import reader
from datetime import datetime, timedelta, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
PLAN = HERE.parent / "Plan.md"
ARCHIVE = HERE.parents[4] / "teams/tape/output/SOLUSDC.csv.gz"
PLAN_PIN = "3c2221c218b0a889bf6e4f4730a98b21423e68e5d561fdb02f41e9c7ac6132e6"
TAPE_PIN = "921b629edee13fe4470fef5da626c59c1edeb6e68a381caa6aa48fb9f216a953"
FIRST = datetime(2024, 10, 1, tzinfo=timezone.utc)
LAST = datetime(2026, 11, 30, 23, tzinfo=timezone.utc)
END = (LAST - FIRST) // timedelta(hours=1)
PRICE = 10**8                   # exact stored decimals
DOLLAR = PRICE * 10**9          # lamport times a price integer
MICRO = DOLLAR // 10**6
NATIVE = 10_000_000
PRINCIPAL = 400_000
HARD_CAP = 800_000 * MICRO
TERMS = (("favorable", 0, 0), ("illustrative", 50, 21000), ("stress", 150, 50000))


def _need(condition, detail):
    if not condition:
        raise AssertionError(detail)


def _fmt(n, places=17):
    digits = str(abs(n)).zfill(places + 1)
    text = (digits[:-places] + "." + digits[-places:]).rstrip("0").rstrip(".")
    return ("-" if n < 0 else "") + text


def _utc(i):
    return (FIRST + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00Z")


def _fixed(s):
    whole, dot, tail = s.partition(".")
    _need(whole.isdigit() and len(tail) <= 8 and (not dot or tail.isdigit()), "invalid decimal")
    return int(whole + tail.ljust(8, "0"))


def _read():
    _need(sha256(PLAN.read_bytes()).hexdigest() == PLAN_PIN, "plan changed")
    _need(sha256(ARCHIVE.read_bytes()).hexdigest() == TAPE_PIN, "archive changed")
    bars = []
    with gzip.open(ARCHIVE, "rt", encoding="ascii", newline="") as f:
        rows = reader(f)
        _need(next(rows) == list("tohlcqnb"), "wrong hourly schema")
        for i in range(END + 1):
            row = next(rows, None)
            _need(row is not None and len(row) == 8, ("missing row", i))
            t, op, hi, lo, close, volume, trades, buy = row
            _need(int(t) == int(FIRST.timestamp()) + 3600 * i, ("hour gap", i))
            o = _fixed(op)
            _need(o > 0 and int(trades) > 0 and _fixed(volume) > 0
                  and _fixed(buy) <= _fixed(volume), ("inactive", i))
            if i == END:
                bars.append((o, None, None))   # never use the terminal low
            else:
                h, l, c = map(_fixed, (hi, lo, close))
                _need(0 < l <= min(o, c) <= max(o, c) <= h, ("bad prices", i))
                bars.append((o, l, c))
    return bars


def _calendar(bars, starting_cash):
    months = []
    start = 0
    while start <= END:
        stamp = FIRST + timedelta(hours=start)
        d = start + 24 * monthrange(stamp.year, stamp.month)[1]
        if d > END:
            break
        opening, mark = bars[start][0], bars[d - 1][2]
        marked = starting_cash * MICRO + NATIVE * mark
        cost = PRINCIPAL * MICRO + 5050000 * mark
        passes = cost <= HARD_CAP and 10 * cost <= marked
        _need(not passes, ("unexpected binding eligibility", _utc(d)))
        months.append((d, dict(decision=_utc(d), prior_open=_fmt(opening, 8),
                               prior_close=_fmt(mark, 8), up=mark > opening,
                               reservation_usd=_fmt(cost),
                               limit_usd=_fmt(min(10 * HARD_CAP, marked), 18),
                               fits=passes)))
        start = d
    _need(len(months) == 25, "unexpected calendar")
    return months


def _exit(bars, entry, planned):
    # Compare entire percentages as integers. Proxy is in 10^-10 USDC per SOL.
    hurdle = bars[entry][0] * 85
    for i in range(entry, planned):
        if 100 * bars[i][1] <= hurdle:
            return i + 1, min(hurdle, bars[i + 1][0] * 100), i
    return planned, bars[planned][0] * 100, None


def _dates(months, bars):
    # Search only until the next nonpositive review, then shorten for stops.
    timeline, through = [], -1
    for index, (d, fields) in enumerate(months):
        if d <= through:
            fields["action"] = "occupied" if d == through else ("keep" if fields["up"] else "sell")
            continue
        if not fields["up"]:
            fields["action"] = "cash"
            continue
        fields["action"] = "buy"
        due = next((k + 1 for k, later in months[index + 1:] if not later["up"]), END)
        entered = d + 1
        through, value, low_hour = _exit(bars, entered, due)
        _need(entered < through <= due <= END, "invalid exposure")
        timeline.append((d, entered, through, value, low_hour))
    return timeline


def _book(name, bps, fee, initial, bars, timeline):
    cash, native = initial, NATIVE
    rows, nets = [], []
    keep = 10000 - bps
    total_cost = total_hours = total_fees = 0
    for d, entered, exited, value, low_hour in timeline:
        buy, sell_open = bars[entered][0], bars[exited][0]
        paid = PRINCIPAL * MICRO + fee * buy
        capital = cash * MICRO + native * buy
        _need(paid <= HARD_CAP and 10 * paid <= capital and cash >= PRINCIPAL
              and native >= max(1200000, 2 * fee), ("unaffordable assumed lot", name, _utc(d)))
        units = PRINCIPAL * 1000 * keep * PRICE // (buy * 10000)
        proceeds = units * value * keep // (1000 * 100 * PRICE * 10000)
        _need(units > 0 and proceeds > 0, "empty quote")
        no_loss_units = PRINCIPAL * 1000 * PRICE // buy
        no_loss_sale = no_loss_units * value // (1000 * 100 * PRICE)
        native_value = fee * (buy + sell_open)
        net = (proceeds - PRINCIPAL) * MICRO - native_value
        cost = (no_loss_sale - proceeds) * MICRO + native_value
        _need(cost >= 0 and cost + net == (no_loss_sale - PRINCIPAL) * MICRO, "cost reconciliation")
        cash += proceeds - PRINCIPAL
        native -= fee * 2
        _need(native >= 0 and cash >= 0, "borrowed cash")
        total_cost += cost
        total_fees += native_value
        total_hours += exited - entered
        nets.append(net)
        rows.append(dict(decision=_utc(d), entry=_utc(entered), exit=_utc(exited),
                         stop_hour=None if low_hour is None else _utc(low_hour),
                         reason="stop" if low_hour is not None else "terminal" if exited == END else "month",
                         hours=exited - entered, raw_entry=_fmt(buy, 8), raw_exit=_fmt(sell_open, 8),
                         proxy_exit=_fmt(value, 10), units_lamports=units, sale_micro=proceeds,
                         fee_usd=_fmt(native_value), cost_vs_favorable_usd=_fmt(cost),
                         net_usd=_fmt(net), cash_micro=cash, native_lamports=native))
    best = max([0] + nets)
    total = sum(nets)
    last = bars[END][0]
    finish = cash * MICRO + native * last
    hold = initial * MICRO + NATIVE * last
    excess = finish - hold
    _need(total == (cash - initial) * MICRO - total_fees, "event reconciliation")
    _need(excess == total + total_fees - (NATIVE - native) * last, "reserve reconciliation")
    return rows, dict(bps=bps, lamports_per_leg=fee, sales=len(rows), wins=sum(n > 0 for n in nets),
                      stops=sum(r["reason"] == "stop" for r in rows), hours=total_hours,
                      fees_lamports=NATIVE - native, event_fees_usd=_fmt(total_fees),
                      cost_vs_favorable_usd=_fmt(total_cost), event_net_usd=_fmt(total),
                      best_usd=_fmt(best), best_exit=rows[nets.index(best)]["exit"] if best else None,
                      no_best_usd=_fmt(total - best), cash_micro=cash, native_lamports=native,
                      terminal_usd=_fmt(finish), excess_hold_usd=_fmt(excess),
                      excess_cash_usd=_fmt(finish - 8 * DOLLAR),
                      all_positive=min(total, total - best, excess, finish - 8 * DOLLAR) > 0)


def check():
    # Exact barrier, worse opening gap, and prohibition on inspecting the sale hour's low.
    _need(_exit([(100, 85, 96), (98, None, None)], 0, 1) == (1, 8500, 0), "threshold")
    _need(_exit([(100, 84, 90), (82, None, None)], 0, 1) == (1, 8200, 0), "gap")
    _need(_exit([(100, 86, 90), (94, None, None)], 0, 1) == (1, 9400, None), "scheduled")
    bars = _read()
    starting, fraction = divmod(8 * DOLLAR - NATIVE * bars[0][0], MICRO)
    _need(fraction == 0 and starting > 0, "invalid initial split")
    months = _calendar(bars, starting)
    timeline = _dates(months, bars)
    events, totals = {}, {}
    for name, bps, fee in TERMS:
        events[name], totals[name] = _book(name, bps, fee, starting, bars, timeline)
    return dict(plan_sha256=PLAN_PIN, source_sha256=TAPE_PIN, start=_utc(0), end_open=_utc(END),
                bars=len(bars), missing=0, initial_cash_micro=starting, initial_lamports=NATIVE,
                terminal_open=_fmt(bars[END][0], 8), hold_usd=_fmt(starting * MICRO + NATIVE * bars[END][0]),
                cash_control_usd="8", calendar=[r for _, r in months], binding_passes=0,
                events=events, totals=totals, stress_pass=totals["stress"]["all_positive"])


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
