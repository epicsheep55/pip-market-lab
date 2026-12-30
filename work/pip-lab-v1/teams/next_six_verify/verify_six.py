"""PIP-179. Independent offline replay, with all times indexed from 20:00 UTC."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction as Ratio
from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "next_six"
PLAN = "b96eabcebe7578039985eb5a074ce703435d3a493b8e665143d30194379aae5e"
NAMES = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
TIMES = (20, 40, 60, 80, 100, 120)
ZERO = datetime(2026, 12, 28, 20, tzinfo=timezone.utc)
FIRST_MS = int(ZERO.timestamp()) * 1000
UNSEAL = ZERO + timedelta(minutes=146)
COLUMNS = "open_ms open high low close volume close_ms trades".split()
SEED = 8_000_000
STAKE = 620_000
PROFIT = 6_200
ACTIVE = ("Separate", "Joint", "Fixed")


def time_of(i):
    return (ZERO + timedelta(minutes=i)).strftime("%H:%M") if i is not None else None


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def decimal_string(price):
    with localcontext() as ctx:
        ctx.prec = 80
        return format(Decimal(price.numerator) / Decimal(price.denominator), "f")


@dataclass(frozen=True, slots=True)
class Candle:
    o: Ratio
    h: Ratio
    l: Ratio
    c: Ratio


def parse_series(data):
    records = list(csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True))
    if len(records) != 142 or records[0] != COLUMNS:
        raise ValueError(f"expected 141 rows and matching headings, received {len(records) - 1} rows")
    series = []
    for index, values in enumerate(records[1:]):
        if len(values) != 8:
            raise ValueError(f"{index} wrong column count")
        open_ms, o, h, l, c, volume, close_ms, trades = values
        expected = FIRST_MS + index * 60_000
        if open_ms != str(expected) or close_ms != str(expected + 59_999):
            raise ValueError(f"{index} missing, repeated, out of order or mistimed minute")
        if not (trades.isascii() and trades.isdecimal() and int(trades) > 0):
            raise ValueError(f"{index} missing positive trade count")
        if any(not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", x)
               for x in (o, h, l, c, volume)):
            raise ValueError(f"{index} invalid decimal string")
        numbers = [Decimal(x) for x in (o, h, l, c, volume)]
        if any(not x.is_finite() or x <= 0 for x in numbers):
            raise ValueError(f"{index} nonpositive or invalid price or volume")
        bar = Candle(*map(Ratio, numbers[:4]))
        if not (bar.l <= bar.o <= bar.h and bar.l <= bar.c <= bar.h):
            raise ValueError(f"{index} inconsistent candle")
        series.append(bar)
    return series


def collect():
    series, sources, errors = {}, {}, {}
    for symbol in (*NAMES, "SOL"):
        file = SOURCE / "prices" / (symbol + ".csv")
        try:
            payload = file.read_bytes()
            sources[symbol] = {"sha256": checksum(payload),
                               "file_modified_utc": datetime.fromtimestamp(file.stat().st_mtime, timezone.utc).isoformat()}
            series[symbol] = parse_series(payload)
            sources[symbol]["validated_bars"] = len(series[symbol])
        except (OSError, ValueError, InvalidOperation, csv.Error) as err:
            errors[symbol] = type(err).__name__ if isinstance(err, OSError) else str(err)
    return series, sources, errors


@dataclass(frozen=True)
class Cost:
    per_side: int
    factor: Ratio

    @property
    def debit(self):
        return STAKE + self.per_side * 2

    def credit(self, multiple):
        return int(STAKE * multiple * self.factor**2)

    def gain(self, multiple):
        return self.credit(multiple) - self.debit


COSTS = {"standard": Cost(3100, Ratio(998, 1000)),
         "stress": Cost(6200, Ratio(995, 1000)),
         "low": Cost(310, Ratio(999, 1000))}


def decision(panel, t):
    momentum = {s: panel[s][t-1].c / panel[s][t-20].o for s in NAMES}
    rank = sorted(NAMES, key=lambda s: (-momentum[s], s))
    rising = sum(return_ratio > 1 for return_ratio in momentum.values())
    return {"t": t, "utc": time_of(t), "rising": rising, "ranking": rank,
            "selected": rank[:3] if rising >= 6 else [],
            "ratios": {s: str(momentum[s]) for s in rank}}


def best_case(bars, t):
    # Work backwards so a high cannot precede the proposed buy except inside a single candle.
    high, sale = bars[t+20].o, t + 20
    best = None
    for buy in range(t+19, t, -1):
        if bars[buy].h >= high:
            high, sale = bars[buy].h, buy
        ratio = high / bars[buy].l
        if best is None or ratio >= best[0]:
            best = ratio, buy, sale, bars[buy].l, high
    return best


def ceilings(panel):
    bounds = []
    for t in TIMES:
        for name in NAMES:
            ratio, buy, sell, low, high = best_case(panel[name], t)
            estimates = {label: cost.gain(ratio) for label, cost in COSTS.items()}
            bounds.append({"t": t, "name": name, "entry": buy, "exit": sell,
                           "entry_price": decimal_string(low), "exit_price": decimal_string(high),
                           "same_minute": buy == sell, "end_open": sell == t+20,
                           "gross": int(STAKE * ratio), **estimates})
    return bounds


def affordable(free, realized, debit):
    if debit > free:
        return "free_cash"
    if debit > 820000:
        return "ticket_cap"
    if debit > (SEED + realized) // 10:
        return "ten_percent"
    return None


@dataclass
class Lot:
    name: str
    entry: int
    buy: Ratio
    signal: int | None = None
    signal_net: int | None = None
    signal_combined: int | None = None

    def stop(self):
        return self.buy * Ratio(85, 100)


class Account:
    def __init__(self, cost, rule):
        self.cost, self.rule = cost, rule
        self.cash = SEED
        self.settled = 0
        self.lots = {}
        self.sales, self.denied, self.windows = [], [], []

    def purchase(self, s, t, price):
        assert len(self.lots) < 3 and s not in self.lots
        refusal = affordable(self.cash, self.settled, self.cost.debit)
        if refusal:
            self.denied.append({"t": t, "name": s, "reason": refusal, "cash": self.cash,
                                "settled": SEED + self.settled, "debit": self.cost.debit})
            return
        self.cash -= self.cost.debit
        self.lots[s] = Lot(s, t+1, price)

    def sell(self, name, i, price, cause):
        lot = self.lots.pop(name)
        multiple = price / lot.buy
        gross = int(STAKE * multiple)
        paid = self.cost.credit(multiple)
        net = paid - self.cost.debit
        fixed = self.cost.debit - STAKE
        self.cash += paid
        self.settled += net
        self.sales.append({
            "t": lot.entry - 1, "name": name, "entry": lot.entry, "exit": i, "reason": cause,
            "entry_price": decimal_string(lot.buy), "exit_price": decimal_string(price),
            "signal": lot.signal, "signal_net": lot.signal_net, "signal_combined": lot.signal_combined,
            "debit": self.cost.debit, "gross": gross, "credit": paid, "fixed": fixed,
            "variable": gross - paid, "costs": fixed + gross - paid, "net": net,
        })

    def trigger(self, panel, i, beginning, count):
        if self.rule == "Fixed" or not self.lots:
            return
        amounts = {s: self.cost.gain(panel[s][i].c / lot.buy) for s, lot in self.lots.items()}
        combined = self.settled - beginning + sum(amounts.values())
        for s, lot in self.lots.items():
            hit = amounts[s] >= PROFIT if self.rule == "Separate" else combined >= count * PROFIT
            if hit and lot.signal is None:
                lot.signal, lot.signal_net, lot.signal_combined = i, amounts[s], combined

    def window(self, panel, t, selected):
        assert not self.lots and self.cash == SEED + self.settled
        starting, skipped = self.settled, len(self.denied)
        for name in selected:
            self.purchase(name, t, panel[name][t+1].o)
        count = len(self.lots)
        for i in range(t+1, t+21):
            if not self.lots:
                break
            for name in sorted(self.lots):
                price = panel[name][i].o
                if price <= self.lots[name].stop():
                    self.sell(name, i, price, "opening_stop")
            for name in sorted(self.lots):
                expiry = i == t+20
                due = self.lots[name].signal == i-2
                if expiry or due:
                    self.sell(name, i, panel[name][i].o, "profit" if due else "time")
            for name in sorted(self.lots):
                threshold = self.lots[name].stop()
                if panel[name][i].l <= threshold:
                    self.sell(name, i, threshold, "low_stop")
            if i <= t+17:
                self.trigger(panel, i, starting, count)
            assert self.cash == SEED + self.settled - len(self.lots) * self.cost.debit
        assert not self.lots and self.cash == SEED + self.settled
        self.windows.append({"t": t, "utc": time_of(t), "bought": count, "net": self.settled - starting,
                             "rejected": len(self.denied) - skipped, "cash": self.cash})

    def passive(self, panel, names):
        for name in names:
            self.purchase(name, 20, panel[name][21].o)
        for name in sorted(self.lots):
            self.sell(name, 140, panel[name][140].o, "hold")

    def result(self):
        assert not self.lots and self.cash == SEED + self.settled
        best = max(self.sales, key=lambda x: x["net"], default=None)
        total = lambda k: sum(s[k] for s in self.sales)
        assert self.settled == total("net") == total("gross") - len(self.sales) * STAKE - total("costs")
        return {"status": "priced", "ending_cash": self.cash, "net": self.settled,
                "gross_change": total("gross") - STAKE * len(self.sales), "costs": total("costs"),
                "debits": total("debit"), "credits": total("credit"),
                "fixed": total("fixed"), "variable": total("variable"),
                "sales": len(self.sales), "rejected": len(self.denied), "unknown_exits": 0,
                "wins": sum(s["net"] > 0 for s in self.sales), "losses": sum(s["net"] < 0 for s in self.sales),
                "flats": sum(s["net"] == 0 for s in self.sales),
                "exit_types": Counter(s["reason"] for s in self.sales),
                "triggered_lots": sum(s["signal"] is not None for s in self.sales),
                "best_sale": best, "net_without_best_sale": self.settled - best["net"] if best else None,
                "net_without_best_win": self.settled - max(0, best["net"] if best else 0),
                "by_clock": self.windows, "denials": self.denied}


def evaluate(panel):
    unavailable = [name for name in NAMES if name not in panel]
    choices = [decision(panel, t) for t in TIMES] if not unavailable else []
    bounds = ceilings(panel) if not unavailable else []
    reports, comparisons, sales = {}, {}, []
    for tier, cost in COSTS.items():
        results, paths = {}, {}
        for rule in (*ACTIVE, "Hold", "SOL", "Cash"):
            if rule == "Cash":
                missing = []
            elif rule == "SOL":
                missing = [] if "SOL" in panel else ["SOL"]
            else:
                missing = unavailable
            if missing:
                results[rule] = {"status": "unknown", "missing": missing,
                                 "ending_cash": None, "sales": None, "net": None, "unknown_exits": None}
                continue
            book = Account(cost, rule)
            if rule in ACTIVE:
                for d in choices:
                    book.window(panel, d["t"], d["selected"])
            if rule == "Hold":
                book.passive(panel, ("BTC", "ETH", "BNB"))
            if rule == "SOL":
                book.passive(panel, ("SOL",))
            results[rule] = book.result()
            paths[rule] = sorted((s["t"], s["name"], s["entry"], s["exit"], s["net"]) for s in book.sales)
            sales.extend({"cost": tier, "rule": rule, **trade} for trade in book.sales)
        reports[tier] = results
        if unavailable:
            comparisons[tier] = {"status": "unknown", "positive_bounds": None,
                                  "positive_windows": None, "separate_beats_active_and_cash": None}
        else:
            positives = [b for b in bounds if b[tier] > 0]
            best = max(bounds, key=lambda b: b[tier])
            comparisons[tier] = {
                "status": "priced", "positive_bounds": len(positives),
                "positive_windows": len({b["t"] for b in positives}),
                "positive_by_window": {t: sum(b["t"] == t for b in positives) for t in TIMES},
                "largest_bound": best, "optimistic_upper_count": len(bounds),
                "identical_active_trades": paths["Separate"] == paths["Joint"] == paths["Fixed"],
                "separate_beats_active_and_cash": all(results["Separate"]["net"] > results[k]["net"]
                                                       for k in ("Joint", "Fixed", "Cash"))}
    report = {
        "time_origin_utc": ZERO.isoformat(), "unit": "microdollars, except decimal USD quotes and minute indices",
        "missing_primary": unavailable, "missing_SOL": "SOL" not in panel, "decisions": choices,
        "known_decision_count": len(choices), "unknown_decision_count": 6-len(choices),
        "unknown_upper_bounds": 72-len(bounds),
        "days_observed": 1 if choices else None,
        "eligible_windows": sum(bool(d["selected"]) for d in choices) if choices else None,
        "skipped_breadth_windows": sum(not d["selected"] for d in choices) if choices else None,
        "reports": reports, "comparisons": comparisons,
        "passes_two_cost_comparison": None if unavailable else all(
            comparisons[c]["separate_beats_active_and_cash"] for c in ("standard", "stress"))}
    return report, sales, bounds


def write_csv(file, rows, fields):
    with (HERE / file).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields.split())
        writer.writeheader()
        writer.writerows(rows)


def write_json(file, data):
    (HERE / file).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main():
    now = datetime.now(timezone.utc)
    if now < UNSEAL:
        raise SystemExit("Wait until the frozen observation and collection window has opened.")
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 without optimized mode.")
    original = json.loads((SOURCE / "Freeze.json").read_text(encoding="utf-8-sig"))
    frozen = json.loads((HERE / "Freeze.json").read_text(encoding="utf-8-sig"))
    if checksum((SOURCE / "Plan.md").read_bytes()) != PLAN or original["plan"] != PLAN or frozen["plan"] != PLAN:
        raise ValueError("Plan hash does not match")
    for name, digest in frozen["implementation"].items():
        if checksum((HERE / name).read_bytes()) != digest:
            raise ValueError("Independent implementation changed after freeze")
    series, sources, errors = collect()
    report, sales, bounds = evaluate(series)
    report["validation_failures"] = errors
    write_json("Summary.json", report)
    write_csv("Sales.csv", sales, "cost rule t name entry exit reason entry_price exit_price signal "
              "signal_net signal_combined debit gross credit fixed variable costs net")
    write_csv("Bounds.csv", bounds, "t name entry exit entry_price exit_price same_minute end_open gross standard stress low")
    write_json("Receipt.json", {
        "offline_read_utc": now.isoformat(), "observation_utc": [ZERO.isoformat(), "2026-12-28T22:20:59.999+00:00"],
        "python": sys.version.split()[0], "prices": sources, "validation_failures": errors,
        "source_clock_limit": "File metadata alone cannot establish archive time, request time, or first trade time.",
        "file_clock_flags": [name for name, info in sources.items()
                             if not UNSEAL <= datetime.fromisoformat(info["file_modified_utc"]) <= now],
        "sha256": {file: checksum((HERE / file).read_bytes()) for file in
                   ("Freeze.json", "Summary.json", "Sales.csv", "Bounds.csv")}})
    print(json.dumps(report["comparisons"], indent=2))
    for tier, paths in report["reports"].items():
        print(tier, {name: (r["sales"], r["net"]) for name, r in paths.items()})


if __name__ == "__main__":
    main()
