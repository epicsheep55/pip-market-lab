"""Independent PIP-210 replay. Decision admissions and accounting use separate passes."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import floor
from functools import lru_cache

from adaptive import nominate
from source import NAMES, SCALE, hour, label, need

WINDOWS = {
    "full": ("2024-08", "2026-12"),
    "explore": ("2024-08", "2025-08"),
    "validation": ("2025-08", "2026-02"),
    "later": ("2026-02", "2026-08"),
    "extension": ("2026-08", "2026-12"),
}
START = 8_000_000
TICKET = 620_000
FEES = {"lower": (10, 310), "standard": (20, 3100), "higher": (50, 6200)}


@lru_cache(maxsize=None)
def month(h):
    return label(h, "%Y-%m")


def ratio(numerator, denominator):
    return (numerator / SCALE) / (denominator / SCALE)


def result(multiplier, cost):
    b, f = FEES[cost]
    return floor(TICKET * ((10000 - b) / 10000) ** 2 * multiplier) - TICKET - 2 * f


def required(cost):
    return TICKET + 2 * FEES[cost][1]


def affordable(settled, occupied, debit):
    return debit <= 820_000 and settled >= max((occupied + 1) * debit, 10 * debit)


def empty():
    return {"sales": [], "decisions": [], "draw": 0, "gross": 0, "months": [],
            "without_best": 0, "net": 0, "peers": []}


def signal(series, d, exact=False):
    """Do not access the opening of d or later. Require every closed warmup observation."""
    if any(h not in series[name] for name in NAMES for h in range(d - 168, d)):
        return []
    weak = [sym for sym in NAMES if series[sym][d - 3].cl < series[sym][d - 27].cl]
    if len(weak) < 5:
        return []
    def share(tape, left, right):
        if exact:
            return Fraction(sum(tape[h].buyer for h in range(left, right)),
                            sum(tape[h].quote for h in range(left, right)))
        return (sum(tape[h].buyer / SCALE for h in range(left, right)) /
                sum(tape[h].quote / SCALE for h in range(left, right)))
    ranks, others, relative = [], [], {}
    for sym in weak:
        prices = series[sym]
        start, latest = prices[d - 27].cl, prices[d - 1].cl
        if exact:
            credit = (TICKET * (10000 - 50) ** 2 * start) // (10000 ** 2 * latest)
            eligible = credit > TICKET + 12400
        else:
            eligible = result(ratio(start, latest), "higher") > 0
        if not eligible:
            continue
        earlier = share(prices, d - 26, d - 2)
        if earlier >= 0.5:
            continue
        latter = share(prices, d - 2, d)
        relative[sym] = Fraction(latest, start) if exact else ratio(latest, start)
        if latter > 0.5:
            ranks.append((earlier - latter, sym))
        else:
            others.append(sym)
    return [(s, min(others, key=lambda z: (abs(relative[s] - relative[z]), z), default=None))
            for _, s in sorted(ranks)]


def make_calendar(data):
    calendar = {"recovery": {}, "adaptive": {}}
    differences = []
    for d in range(hour("2024-08"), hour("2026-12"), 6):
        projected, integer = signal(data, d), signal(data, d, True)
        if projected != integer:
            differences.append([d * 3600, "recovery", projected, integer])
        calendar["recovery"][d] = projected
        standard, exact = nominate(data, d, binary=True), nominate(data, d)
        if standard != exact:
            differences.append([d * 3600, "adaptive", standard, exact])
        calendar["adaptive"][d] = [(standard, None)] if standard else []
    return calendar, differences


class Missing(ValueError):
    def __init__(self, h, symbol):
        self.hour, self.name = h, symbol
        super().__init__(f"unpriced {symbol} at {h}")


@dataclass(frozen=True)
class Sale:
    d: int
    name: str
    k: int
    why: str
    multiple: float
    intrabar: bool
    num: int
    den: int

    @property
    def key(self):
        return self.k, self.intrabar, self.name

    @property
    def gross(self):
        return floor(TICKET * self.multiple) - TICKET

    @property
    def exposure(self):
        return self.k + int(self.intrabar) - self.d - 1

    def pnl(self, cost):
        return result(self.multiple, cost)

    def exact(self, cost):
        bp, _ = FEES[cost]
        return (TICKET * (10000 - bp) ** 2 * self.num) // (10000 ** 2 * self.den) - required(cost)

    def row(self, cost):
        return [3600 * self.d, self.name + "USDT", 3600 * (self.d + 1), 3600 * self.k,
                self.why, self.pnl(cost)]


def observe(data, d, ticker, final=None):
    """Price one accepted lot. Return None for absent entry, never for a missing sale."""
    tape = data[ticker]
    if d + 1 not in tape:
        return None
    buy = tape[d + 1].op
    expiry = d + 25 if final is None else final
    trigger = 0.85 * (buy / SCALE)
    for h in range(d + 1, expiry + 1):
        if h not in tape:
            raise Missing(h, ticker)
        candle = tape[h]
        if h == expiry:
            return Sale(d, ticker, h, "time" if final is None else "hold",
                        ratio(candle.op, buy), False, candle.op, buy)
        if final is None and candle.lo / SCALE <= trigger:
            gap = candle.op / SCALE <= trigger
            r = min(0.85, ratio(candle.op, buy))
            return Sale(d, ticker, h, "stop", r, not gap,
                        candle.op if 100 * candle.op < 85 * buy else 85,
                        buy if 100 * candle.op < 85 * buy else 100)
    raise ValueError("invalid end of observation")


def active(data, calendar, cost, a, b, strategy):
    """Reserve at review before pricing. Release only completed sales strictly before this review."""
    cap = 3 if strategy == "recovery" else 1
    total = START
    outstanding, sales, decisions, substitutions, unfills = {}, [], [], {}, []
    debit = required(cost)
    for d in range(a, b, 6):
        for ticker, old in list(outstanding.items()):
            if old.k < d:
                total += old.pnl(cost)
                del outstanding[ticker]
        pending = {}
        picks = calendar[d]
        statuses = []
        decisions.append([d * 3600, [s + "USDT" for s, _ in picks], statuses])
        for symbol, peer in picks:
            taken = len(outstanding) + len(pending)
            if strategy == "recovery" and symbol in outstanding:
                statuses.append("held")
            elif taken == cap:
                statuses.append("full")
            elif d + 25 >= b:
                statuses.append("late")
            elif not affordable(total, taken, debit):
                statuses.append("budget")
            else:
                statuses.append("order")
                pending[symbol] = peer
        for name, peer in pending.items():
            sale = observe(data, d, name)
            if sale is None:
                unfills.append([d, name])
                continue
            need(name not in outstanding and len(outstanding) < cap, "duplicate or excessive exposure")
            outstanding[name] = sale
            sales.append(sale)
            if peer is not None:
                substitute = observe(data, d, peer)
                need(substitute is not None, "peer missing entry")
                substitutions[sale] = substitute
    return sales, decisions, substitutions, unfills


def passive(data, recovery, a, b, mode):
    if mode == "first":
        selected = {}
        for lot in recovery:
            selected.setdefault(lot.name, lot.d)
            if len(selected) == 3:
                break
    else:
        selected = {s: a for s in {"three": ["BNB", "BTC", "ETH"], "sol": ["SOL"], "cash": []}[mode]}
    purchases = [observe(data, d, name, b - 1) for name, d in selected.items()]
    need(all(x is not None for x in purchases), "missing passive opening")
    return purchases, [], {}, []


def funding(sales, cost, cap):
    """Second accounting pass. Decision reservation precedes any same-hour release."""
    debit = required(cost)
    cash = equity = START
    names = set()
    schedule = []
    for i, sale in enumerate(sales):
        schedule += [(sale.d, 0, i), (sale.k, 1 + int(sale.intrabar), i)]
    for h, phase, j in sorted(schedule):
        lot = sales[j]
        if not phase:
            if cash < debit or equity // 10 < debit or debit > 820000:
                return False
            need(lot.name not in names and len(names) < cap, "admission violates occupancy")
            names.add(lot.name)
            cash -= debit
        else:
            names.remove(lot.name)
            cash += debit + lot.pnl(cost)
            equity += lot.pnl(cost)
            need(cash == equity - len(names) * debit, "funding mismatch")
    need(cash == equity and not names, "nonempty final account")
    return True


def drawdown(changes):
    current = peak = START
    draw = 0
    for change in changes:
        current += change
        peak = max(peak, current)
        draw = max(draw, peak - current)
    return draw


def hourly_marks(data, sales, a, b, cost):
    """Hourly liquidation values, preserving the stipulated ordering of settled cash events."""
    debit = required(cost)
    movements = Counter()
    occupied = Counter()
    marked = Counter()
    final = Counter()
    opened = Counter()
    for lot in sales:
        tape = data[lot.name]
        price = tape[lot.d + 1].op
        movements[lot.k] += lot.pnl(cost)
        final[month(lot.k)] += debit + lot.pnl(cost)
        opened[month(lot.d + 1)] += debit
        for h in range(lot.d + 1, lot.k):
            marked[h] += result(ratio(tape[h].cl, price), cost)
            occupied[h] += 1
    realized = high = START
    largest = 0
    monthly = {}
    for h in range(a, b):
        realized += movements[h]
        high = max(high, realized + marked[h])
        largest = max(largest, high - realized - marked[h])
        if h == b - 1 or month(h) != month(h + 1):
            m = month(h)
            monthly[m] = {"net_balance": realized, "free": realized - debit * occupied[h],
                          "carry": debit * occupied[h], "open_count": occupied[h],
                          "debits": opened[m], "credits": final[m], "mark": realized + marked[h]}
    free = START
    for m, summary in monthly.items():
        free += summary["credits"] - summary["debits"]
        need(free == summary["free"], "monthly balance identity")
    return largest, monthly


def summarize(data, a, b, cost, strategy, account):
    purchased, decisions, matches, missing = account
    cap = 1 if strategy in ("adaptive", "sol") else 3
    need(funding(purchased, cost, cap), "unfunded accepted history")
    core = empty()
    sales = sorted(purchased, key=lambda tr: tr.key)
    core["decisions"] = decisions
    gain = [s.pnl(cost) for s in sales]
    core["net"] = sum(gain)
    core["draw"] = drawdown(gain)
    core["gross"] = sum(s.gross for s in sales)
    core["without_best"] = sum(gain) - max([0] + gain)
    core["sales"] = [s.row(cost) for s in sales]
    core["peers"] = [[sale.d * 3600, sale.name + "USDT", matches[sale].name + "USDT",
                      matches[sale].k * 3600, matches[sale].why, matches[sale].pnl(cost)]
                     for sale in sales if sale in matches]
    months = sorted({month(h) for h in range(a, b, 24)})
    contributions = {m: [tr for tr in sales if month(tr.k) == m] for m in months}
    core["months"] = [[m, len(lots), sum(t.pnl(cost) for t in lots)] for m, lots in contributions.items()]
    by_month = {m: z for m, n, z in core["months"]}
    by_name = {name: sum(t.pnl(cost) for t in sales if t.name == name) for name in NAMES}
    omit = {}
    winner = max(sales, key=lambda v: v.pnl(cost), default=None)
    excluded = {"sale": [winner] if winner is not None and winner.pnl(cost) > 0 else []}
    for desc, totals in (("month", by_month), ("asset", by_name)):
        best = min(totals, key=lambda k: (-totals[k], k))
        excluded[desc] = [x for x in sales if (month(x.k) if desc == "month" else x.name) == best
                          and totals[best] > 0]
    for desc, removed in excluded.items():
        omitted = set(removed)
        retained = [s for s in purchased if s not in omitted]
        omit[desc] = dict(funded=funding(retained, cost, cap), sales=len(retained),
                          net=sum(x.pnl(cost) for x in retained))
    need(omit["sale"]["net"] == core["without_best"], "best sale omission")
    hurdle_misses = []
    if strategy == "recovery":
        for lot in sales:
            tape = data[lot.name]
            before = tape[lot.d - 27].cl
            need(result(ratio(before, tape[lot.d - 1].cl), "higher") > 0, "signal hurdle")
            if result(ratio(before, tape[lot.d + 1].op), "higher") <= 0:
                hurdle_misses.append([lot.d * 3600, lot.name + "USDT"])
    draw, ledger = hourly_marks(data, sales, a, b, cost)
    distinct = Counter(s.d for s in sales)
    held_hours = Counter(h for s in sales for h in range(s.d + 1, s.d + 1 + s.exposure))
    need(max(held_hours.values(), default=0) <= cap, "holding ceiling")
    paired_by_start = Counter()
    spans, post_entry = [], []
    for lot, alternative in matches.items():
        paired_by_start[lot.d] += lot.pnl(cost) - alternative.pnl(cost)
        spans.append((max(lot.k, alternative.k), lot.d - 168))
        post_entry.append((max(lot.k, alternative.k), lot.d + 1))
    def independent_intervals(intervals):
        previous = -1
        count = 0
        for right, left in sorted(intervals):
            if left > previous:
                previous = right
                count += 1
        return count
    missed = {tuple(row) for row in hurdle_misses}
    diagnostics = {
        "fees_fixed": len(sales) * (required(cost) - TICKET),
        "fees_proportional": core["gross"] - core["net"] - len(sales) * (required(cost) - TICKET),
        "debits": len(sales) * required(cost), "credits": len(sales) * required(cost) + core["net"],
        "wins": sum(x > 0 for x in gain), "stops": sum(x.why == "stop" for x in sales),
        "opening_stops": sum(x.why == "stop" and not x.intrabar for x in sales),
        "monthly": ledger, "marked_draw": draw, "without": omit, "by_name": by_name,
        "active_hours": len(held_hours), "asset_hours": sum(held_hours.values()),
        "simultaneous": max(held_hours.values(), default=0), "distinct_starts": len(distinct),
        "same_hour_groups": sum(n > 1 for n in distinct.values()), "missing_entry": missing,
        "delayed_hurdle_failures": hurdle_misses, "matched": len(matches),
        "unique_peers": len({(t.d, t.name) for t in matches.values()}),
        "matched_starts": len({t.d for t in matches}),
        "matched_difference": sum(x.pnl(cost) - y.pnl(cost) for x, y in matches.items()),
        "paired_positive_starts": sum(v > 0 for v in paired_by_start.values()),
        "paired_negative_starts": sum(v < 0 for v in paired_by_start.values()),
        "paired_excluding_largest_positive_start": (sum(paired_by_start.values()) -
                                                    max([0, *paired_by_start.values()])),
        "disjoint_pairs_from_entry": independent_intervals(post_entry),
        "disjoint_pairs_from_history": independent_intervals(spans),
        "delayed_hurdle_failures_net": sum(x.pnl(cost) for x in sales
                                             if (x.d * 3600, x.name + "USDT") in missed),
        "binary64_difference": [[x.d * 3600, x.name, x.pnl(cost) - x.exact(cost)]
                                for x in sales if x.pnl(cost) != x.exact(cost)],
    }
    return core, diagnostics


def replay(data):
    calendar, differences = make_calendar(data)
    core, audit = {}, {}
    for period, (first, last) in WINDOWS.items():
        a, b = hour(first), hour(last)
        for cost in FEES:
            books = {strategy: active(data, reviews, cost, a, b, strategy) for strategy, reviews in calendar.items()}
            for mode in ("first", "three", "sol", "cash"):
                books[mode] = passive(data, books["recovery"][0], a, b, mode)
            for strategy, account in books.items():
                key = "|".join([period, cost, strategy])
                core[key], audit[key] = summarize(data, a, b, cost, strategy, account)
    need(len(core) == 90, "case count")
    return core, audit, differences
