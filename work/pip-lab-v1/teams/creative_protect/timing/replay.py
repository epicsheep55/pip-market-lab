"""PIP-168 independent timing challenge, offline on locked BTCUSDT prices."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
FREEZE = LEAD / "Freeze.json"
OLD = LEAD / "../replication20/common_clock"
SAMPLE = LEAD / "../vibe_cross/Prices.csv"
START, TICKET, ARM = 8_000_000, 620_000, 62_000
FEES = {"standard": (20, 3100), "stress": (50, 6200)}
RATIOS = {"half": F(1, 2), "three_quarters": F(3, 4)}


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def as_json(data):
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()


def as_csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_frozen():
    locked = json.loads(FREEZE.read_bytes())["sha256"]
    for name, expected in locked.items():
        if digest((LEAD / name).read_bytes()) != expected:
            raise ValueError(f"Changed evidence {name}. No new scoring.")
    return locked


@dataclass(frozen=True)
class Bar:
    day: date
    o: F
    h: F
    l: F
    c: F


def parse(rows):
    first = date(2023, 11, 1)
    bars = []
    for i, row in enumerate(rows):
        day = date.fromisoformat(row["date"])
        if day != first + timedelta(days=i):
            raise ValueError(f"Missing or disordered date, need {first + timedelta(days=i)}")
        op, hi, lo, cl = (F(row[k]) for k in ("open", "high", "low", "close"))
        if not (0 < lo <= min(op, cl) <= max(op, cl) <= hi):
            raise ValueError(f"Bad OHLC for {day}")
        bars.append(Bar(day, op, hi, lo, cl))
    if len(bars) != 1126 or bars[-1].day != date(2026, 11, 30):
        raise ValueError("Incomplete coverage. No price substitution.")
    return bars


def signals(bars):
    """The first open uses closes through 31 Dec. No same-day prices enter the sign."""
    closes = [b.c for b in bars]
    prefix = [0]
    for value in closes:
        prefix.append(prefix[-1] + value)

    def sign(i):
        score = 5 * (prefix[i] - prefix[i - 20]) - 2 * (prefix[i] - prefix[i - 50])
        return (score > 0) - (score < 0)

    out = []
    for i in range(61, len(bars)):
        prev, now = sign(i - 1), sign(i)
        out.append(1 if prev <= 0 < now else -1 if prev >= 0 > now else 0)
    return out


def quote(purchase, sale, case):
    bp, fixed = FEES[case]
    gross = F(TICKET) * sale / purchase
    converted = gross * F(10_000 - bp, 10_000) ** 2
    net = converted // 1 - TICKET - 2 * fixed
    return net, gross // 1 - TICKET - net


def trigger(rule, best, mark):
    return best >= ARM and mark <= RATIOS[rule] * best


def price(value):
    return format(Decimal(value.numerator) / Decimal(value.denominator), ".10f")


def simulate(bars, moves, case, rule, delay, initial=START):
    assert len(bars) == len(moves)
    assert delay in (1, 2) and rule in ("sma", "hold", *RATIOS)
    held = None
    request = None
    high = None
    booked = initial
    reserve = TICKET + 2 * FEES[case][1]
    ledger, daily = [], []
    for i, (bar, move) in enumerate(zip(bars, moves)):
        passive = rule == "hold"
        entry = denied = blocked = recovered = 0
        if held is None and (i == 0 if passive else move == 1):
            if reserve <= min(820_000, booked // 10):
                held, entry, high, request = i, 1, None, None
            else:
                denied = 1
        elif held is not None and not passive and move == 1:
            blocked = 1
        exposed = int(held is not None)
        reason, mark = "", 0
        if exposed:
            basis = bars[held].o
            stop = basis * F(85, 100)
            if not passive and held < i and bar.o <= stop:
                reason, execution = "gap", bar.o
            elif not passive and held < i and move == -1:
                reason, execution = "cross", bar.o
            elif request is not None and i == request["index"] + delay:
                reason, execution = "profit", bar.o
            elif not passive and bar.l <= stop:
                reason, execution = "stop", stop
            elif i == len(bars) - 1:
                reason, execution = "end", bar.c
            if reason:
                net, cost = quote(basis, execution, case)
                booked += net
                ledger.append(dict(
                    case=case, rule=rule, delay=delay, entry_date=bars[held].day.isoformat(),
                    exit_date=bar.day.isoformat(), reason=reason, entry_price=price(basis),
                    exit_price=price(execution), net=net, cost=cost, exposed_days=i - held + 1,
                    trigger_date="" if request is None else bars[request["index"]].day.isoformat(),
                    trigger_best="" if request is None else request["best"],
                    trigger_gain="" if request is None else request["mark"],
                    rebound_close="" if request is None else request["rebound"],
                    canceled=int(request is not None and reason != "profit"),
                    settled=booked, below_min_buy=int(TICKET < 5_000_000),
                    below_min_sale=int(TICKET * execution / basis < 5_000_000)))
                held, high, request = None, None, None
            else:
                mark, _ = quote(basis, bar.c, case)
                high = max(high, mark) if high is not None else mark
                if rule in RATIOS:
                    if request is None and trigger(rule, high, mark):
                        request = dict(index=i, best=high, mark=mark, rebound=0)
                    elif request is not None:
                        # A recovery through the original trigger level cannot cancel the sale.
                        recovered = int(mark > request["best"] * RATIOS[rule])
                        request["rebound"] += recovered
        daily.append(dict(case=case, rule=rule, delay=delay, date=bar.day.isoformat(),
                          entry=entry, exit=reason, settled=booked, equity=booked + mark,
                          free_cash=booked - reserve * (held is not None), exposed=exposed,
                          held_at_close=int(held is not None), denied=denied, blocked=blocked,
                          pending=int(request is not None), rebound=recovered))
    assert held is None and request is None
    assert sum(d["entry"] for d in daily) == len(ledger)
    assert sum(t["net"] for t in ledger) == booked - initial
    assert sum(t["exposed_days"] for t in ledger) == sum(d["exposed"] for d in daily)
    return ledger, daily


def metrics(ledger, daily):
    rolling_peak, drawdown = START, F(0)
    for d in daily:
        rolling_peak = max(rolling_peak, d["equity"])
        drawdown = min(drawdown, F(d["equity"], rolling_peak) - 1)
    net = sum(t["net"] for t in ledger)
    best = max([0] + [t["net"] for t in ledger])
    periods = {}
    settled = equity = START
    for year in ("2024", "2025", "2026"):
        last = [d for d in daily if d["date"].startswith(year)][-1]
        periods[year] = dict(settled=last["settled"] - settled, value=last["equity"] - equity,
                             sales=sum(t["exit_date"].startswith(year) for t in ledger))
        settled, equity = last["settled"], last["equity"]
    assert sum(p["value"] for p in periods.values()) == net
    assert sum(p["settled"] for p in periods.values()) == net
    return dict(ending=START + net, net=net, cost=sum(t["cost"] for t in ledger),
                sales=len(ledger), positive_sales=sum(t["net"] > 0 for t in ledger),
                best=best, without_best=net - best, exposed_days=sum(d["exposed"] for d in daily),
                max_drawdown_pct=round(float(drawdown * 100), 6), periods=periods,
                denied=sum(d["denied"] for d in daily), blocked=sum(d["blocked"] for d in daily),
                requests=sum(bool(t["trigger_date"]) for t in ledger),
                profit_exits=sum(t["reason"] == "profit" for t in ledger),
                rebounds=sum(d["rebound"] for d in daily), canceled=sum(t["canceled"] for t in ledger),
                gap_stops=sum(t["reason"] == "gap" for t in ledger),
                stops=sum(t["reason"] == "stop" for t in ledger),
                below_min_buys=sum(t["below_min_buy"] for t in ledger),
                below_min_sales=sum(t["below_min_sale"] for t in ledger),
                missing_exits=sum(d["entry"] for d in daily) - len(ledger), unpriced_entries=0)


def adverse_checks(raw):
    checks = []

    def check(label, success):
        if not success:
            raise AssertionError(label)
        checks.append(label)

    check("arm at equality", trigger("half", 62_000, 31_000))
    check("one microdollar short of arm", not trigger("half", 61_999, -4))
    check("odd best above one half", not trigger("half", 62_001, 31_001))
    check("three-quarter equality", trigger("three_quarters", 62_000, 46_500))
    check("odd best above three quarters", not trigger("three_quarters", 62_001, 46_501))
    check("standard expense at flat price", quote(F(1), F(1), "standard") == (-8678, 8678))
    check("stress expense at flat price", quote(F(1), F(1), "stress") == (-18585, 18585))
    for name, bad in [
        ("missing middle bar", raw[:600] + raw[601:]), ("missing last exit", raw[:-1]),
        ("duplicate day", raw[:90] + raw[89:]), ("invalid low", [{**raw[0], "low": "0"}] + raw[1:]),
        ("corrupt high", [{**raw[0], "high": "1"}] + raw[1:])]:
        try:
            parse(bad)
        except ValueError:
            checks.append(name)
        else:
            raise AssertionError(name)

    def toy(bars, moves, delay=2, initial=START):
        values = [Bar(date(2024, 1, 1) + timedelta(days=j), F(op), F(max(op, cl)),
                      F(lo), F(cl)) for j, (op, cl, lo) in enumerate(bars)]
        return simulate(values, moves, "standard", "half", delay, initial)

    p = [(100, 120, 99), (120, 105, 100)]
    recovery = p + [(105, 122, 100), (121, 100, 80)]
    t1 = toy(recovery, [1, 0, 0, 0], 1)[0][0]
    t2 = toy(recovery, [1, 0, 0, 0], 2)[0][0]
    check("timing changes only scheduled open", t1["exit_price"].startswith("105.") and
          t2["exit_price"].startswith("121.") and t1["trigger_date"] == t2["trigger_date"])
    check("recovery cannot cancel", t2["rebound_close"] == 1 and t2["reason"] == "profit")
    check("opening profit before lower intraday stop", t2["net"] > 0)
    check("gap before cross and due profit", toy(p + [(82, 90, 80)], [1, 0, -1], 1)[0][0]["reason"] == "gap")
    check("cross before due profit", toy(p + [(105, 90, 80)], [1, 0, -1], 1)[0][0]["reason"] == "cross")
    check("intraday stop cancels delayed profit", toy(p + [(103, 108, 80)], [1, 0, 0])[0][0]["reason"] == "stop")
    check("stop applies on entry", toy([(100, 122, 85)], [1])[0][0]["net"] == -101_306)
    check("end cancels pending exit", toy(p + [(103, 108, 99)], [1, 0, 0])[0][0]["canceled"] == 1)
    check("final close does not start request", toy(p, [1, 0])[0][0]["trigger_date"] == "")
    check("budget short by one", toy([(100, 122, 99)], [1], initial=6_261_999)[1][0]["denied"] == 1)
    check("budget exact", toy([(100, 122, 99)], [1], initial=6_262_000)[1][0]["denied"] == 0)
    check("no same-day repurchase", len(toy(p + [(80, 100, 75)], [1, 0, 1])[0]) == 1)
    closes = [Bar(date(2024, 1, 1), F(100), F(100), F(100), F(100)) for _ in range(64)]
    closes[61] = Bar(date(2024, 1, 1), F(100), F(110), F(100), F(110))
    check("only completed closes inform crossing", signals(closes)[:2] == [0, 1])
    return checks


def reconcile(rebuilt, original, columns):
    assert len(rebuilt) == len(original)
    for a, b in zip(rebuilt, original):
        for k in columns:
            assert str(a[k]) == b[k], (k, a, b)
    return len(original)


def execute():
    source = read_frozen()
    raw = records(SAMPLE)
    bars = parse(raw)
    moves = signals(bars)
    checks = adverse_checks(raw)
    orig_days = records(OLD / "Daily.csv")
    orig_sales = records(OLD / "Trades.csv")
    daily_fields = ["case", "rule", "date", "settled", "equity", "free_cash",
                    "held_at_close", "exposed", "denied", "blocked", "entry"]
    sale_fields = ["case", "rule", "entry_date", "exit_date", "reason", "entry_price",
                   "exit_price", "net", "cost", "exposed_days", "below_min_buy", "below_min_sale"]
    matches = dict(daily_rows=0, sale_rows=0, daily_fields=daily_fields, sale_fields=sale_fields)
    summary, all_sales, all_days, pairs = {}, [], [], []
    for case in FEES:
        results = {}
        summary[case] = results
        controls = {}
        for key in ("sma", "hold"):
            sales, days = simulate(bars[61:], moves, case, key, 1)
            controls[key] = {t["entry_date"]: t for t in sales}
            results[key] = metrics(sales, days)
            matches["daily_rows"] += reconcile(
                days, [r for r in orig_days if r["case"] == case and r["rule"] == key], daily_fields)
            matches["sale_rows"] += reconcile(
                sales, [r for r in orig_sales if r["case"] == case and r["rule"] == key], sale_fields)
        for rule in RATIOS:
            by_delay = {}
            for delay in (1, 2):
                sales, days = simulate(bars[61:], moves, case, rule, delay)
                all_sales.extend(sales)
                all_days.extend(days)
                by_delay[delay] = {t["entry_date"]: t for t in sales}
                res = metrics(sales, days)
                results[f"{rule}_{delay}"] = res
                res["vs_sma"] = res["net"] - results["sma"]["net"]
                res["vs_hold"] = res["net"] - results["hold"]["net"]
                for year, period in res["periods"].items():
                    for ctrl in ("sma", "hold"):
                        period[f"vs_{ctrl}"] = period["value"] - results[ctrl]["periods"][year]["value"]
                base = controls["sma"]
                res["unmatched_entries"] = sorted(set(by_delay[delay]) ^ set(base))
                assert not res["unmatched_entries"], res["unmatched_entries"]
                differences = [t["net"] - base[t["entry_date"]]["net"] for t in sales]
                assert sum(differences) == res["vs_sma"]
                res["vs_sma_without_best_improvement"] = res["vs_sma"] - max(0, *differences)
            for entry, short in by_delay[1].items():
                long = by_delay[2][entry]
                assert long["trigger_date"] == short["trigger_date"]
                if not short["trigger_date"]:
                    assert short["exit_date"] == long["exit_date"] and short["net"] == long["net"]
                    continue
                base = controls["sma"][entry]
                pairs.append(dict(case=case, rule=rule, entry_date=entry,
                                  trigger_date=short["trigger_date"], peak=short["trigger_best"],
                                  trigger_gain=short["trigger_gain"], rebound=long["rebound_close"],
                                  base_exit=base["exit_date"], base_net=base["net"],
                                  next_open=short["exit_date"], next_net=short["net"],
                                  delayed_exit=long["exit_date"], delayed_net=long["net"],
                                  delay_effect=long["net"] - short["net"],
                                  delayed_vs_base=long["net"] - base["net"],
                                  canceled=long["canceled"]))
            impact = [p["delay_effect"] for p in pairs if p["case"] == case and p["rule"] == rule]
            next_total = results[f"{rule}_1"]["net"]
            delayed_total = results[f"{rule}_2"]["net"]
            assert delayed_total - next_total == sum(impact)
            results[f"{rule}_delay_effect"] = dict(net=sum(impact), helped=sum(x > 0 for x in impact),
                                                  hurt=sum(x < 0 for x in impact), unchanged=sum(x == 0 for x in impact))
    artifacts = {"Daily.csv": as_csv(all_days), "Trades.csv": as_csv(all_sales),
                 "Requests.csv": as_csv(pairs), "Summary.json": as_json(summary),
                 "Tests.json": as_json(dict(checks=checks, control_reproduction=matches))}
    receipt = dict(task="PIP-168", author="timing", python=sys.version,
                   frozen_inputs=source, source_bars=len(bars), warmup_days=61, scored_days=len(moves),
                   checks=len(checks), daily_control_rows=matches["daily_rows"], sale_control_rows=matches["sale_rows"],
                   variant_daily_rows=len(all_days), variant_sale_rows=len(all_sales), request_pairs=len(pairs),
                   sha256={key: digest(blob) for key, blob in artifacts.items()},
                   source_sha256=digest(Path(__file__).read_bytes()), plan_lock_sha256=digest(FREEZE.read_bytes()))
    return artifacts, receipt


def main():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise RuntimeError("Use Python 3.12 with assertions enabled.")
    if len(sys.argv) != 2 or sys.argv[1] not in ("check", "save"):
        raise SystemExit("Choose check or save.")
    lock = json.loads((HERE / "Method.json").read_bytes())
    assert lock["source_sha256"] == digest(Path(__file__).read_bytes())
    assert lock["plan_lock_sha256"] == digest(FREEZE.read_bytes())
    assert datetime.fromisoformat(lock["utc"]) >= datetime.fromisoformat(json.loads(FREEZE.read_bytes())["utc"])
    artifacts, receipt = execute()
    receipt["method_sha256"] = digest((HERE / "Method.json").read_bytes())
    path = HERE / "Receipt.json"
    if sys.argv[1] == "save":
        assert not path.exists() and all(not (HERE / name).exists() for name in artifacts)
        for name, blob in artifacts.items():
            (HERE / name).write_bytes(blob)
        receipt["utc"] = datetime.now(UTC).isoformat()
        path.write_bytes(as_json(receipt))
    else:
        saved = json.loads(path.read_bytes())
        assert datetime.fromisoformat(saved.pop("utc")) >= datetime.fromisoformat(lock["utc"])
        assert saved == receipt
        for name, blob in artifacts.items():
            assert (HERE / name).read_bytes() == blob, name
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
