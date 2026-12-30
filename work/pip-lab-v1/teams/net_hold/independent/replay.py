"""Independent, hourly event replay. Inputs arrive as immutable precomputed reviews and raw bars."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, UTC
from math import fsum, sqrt, floor, isfinite
from typing import NamedTuple
from sources import SYMBOLS, START, hour, require

INITIAL = 8_000_000
WINDOWS = {
    'explore': ('2024-08', '2025-08'),
    'validation': ('2025-08', '2026-02'),
    'later': ('2026-02', '2026-08'),
    'extension': ('2026-08', '2026-12'),
    'continuous': ('2025-08', '2026-12'),
}


class Charges(NamedTuple):
    bp: int
    fee: int

    def size(self, equity):
        # Enumerating valid whole cents is independent of the original cent-floor formula.
        for amount in range(620_000, 410_000, -10_000):
            need = amount + 2 * self.fee
            if need <= 820_000 and 10 * need <= equity:
                return amount
        return 0

    def debit(self, size):
        return size + self.fee

    def credit(self, size, ratio):
        require(isfinite(ratio) and ratio > 0, 'nonpositive price ratio')
        return floor(size * ((10_000 - self.bp) / 10_000) ** 2 * ratio) - self.fee

    def result(self, size, ratio):
        return self.credit(size, ratio) - self.debit(size)


PRICES = {'standard': Charges(20, 3100), 'stress': Charges(50, 6200), 'lower': Charges(10, 310)}


class Review(NamedTuple):
    branch: int
    symbol: str | None
    n: int = 7
    up: int = 0


def metrics(history):
    require(len(history) == 168, 'lookback length')
    if any(b is None or b.close <= 0 for b in history):
        return None
    if not any(b.quote > 0 for b in history[-6:]) or not any(b.quote > 0 for b in history[-30:-6]):
        return None
    end = history[-1].close
    day = [b.close for b in history[-24:]]
    mean = fsum(day) / len(day)
    sd = sqrt(fsum((v - mean) ** 2 for v in day) / len(day))
    distance = (end - mean) / sd if sd else 0.0
    moves = [b - a for a, b in zip(day[-15:-1], day[-14:])]
    total = fsum(abs(x) for x in moves)
    rsi = fsum(x for x in moves if x > 0) / total if total else 0.5
    return end / history[-25].close - 1, end / history[-7].close - 1, distance, rsi


def choose(candidates):
    count = len(candidates)
    up = sum(day > 0 for day, *_ in candidates.values())
    branch, scores = 0, {}
    if count >= 4 and 5 * up >= 3 * count:
        branch = 1
        scores = {s: -day for s, (day, six, _, _) in candidates.items() if min(day, six) > 0}
    elif count >= 4 and 5 * up <= 2 * count:
        branch = -1
        scores = {s: z for s, (_, _, z, rsi) in candidates.items() if z < -1.75 and rsi < 0.4}
    winner = min(scores, key=lambda s: (scores[s], s), default=None)
    return Review(branch, winner, count, up)


def rank(tape, t):
    # This slice ends strictly before t. No part of the decision hour is supplied to metrics.
    idx = t - START
    candidates = {}
    for symbol, series in tape.items():
        values = metrics(series[idx - 168:idx])
        if values is not None:
            candidates[symbol] = values
    return choose(candidates)


def ranks(tape, left, right):
    return {t: rank(tape, t) for t in range(left, right, 6)}


@dataclass
class Position:
    t: int                  # entry hour
    initial: Review
    principal: int
    price: float
    due: int
    label: str
    extensions: int = 0

    @property
    def symbol(self):
        return self.initial.symbol

    def review(self, t, old, now, right):
        require(t == self.due - 1 and t % 6 == 0, 'scheduled review')
        original = self.initial.branch
        matches = any((r.branch, r.symbol) == (original, self.symbol) for r in (old, now))
        if self.due - self.t == 72:
            return 'limit'
        if now.branch == -original or not matches:
            return 'change'
        if self.due + 6 >= right:
            return 'boundary'
        return 'extend'


def omit(rows, rate, skip):
    equity = INITIAL
    skipped = blocked = resized = closed = 0
    for row in rows:
        if skip(row):
            skipped += 1
            continue
        adopted = rate.size(equity)
        if adopted == 0:
            blocked += 1
            continue
        resized += adopted != row[5]
        equity += rate.result(adopted, row[6])
        closed += 1
    return dict(net=equity - INITIAL, deleted=skipped, too_small=blocked, resized=resized, n=closed)


def omissions(rows, rate):
    assets = Counter()
    largest = 0
    decision = None
    for t, name, _, _, _, _, _, change, _ in rows:
        assets[name] += change
        if change > largest:
            largest, decision = change, t
    top = min((s for s in assets if assets[s] > 0), key=lambda s: (-assets[s], s), default=None)
    sale = omit(rows, rate, lambda q: q[0] == decision)
    symbol = omit(rows, rate, lambda q: q[1] == top)
    return dict(best_asset=top, best_id=decision, without_best=sale['net'], without_asset=symbol['net'],
                omission_sale=sale, omission_asset=symbol, asset_net=dict(assets))


def passive(tape, left, right, rate):
    bars = tape['SOLUSDT'][left - START + 1:right - START]
    if len(bars) != right - left - 1 or any(b is None or b.open <= 0 for b in bars):
        return None
    return rate.result(620_000, bars[-1].open / bars[0].open)


@dataclass
class Down:
    high: int = INITIAL
    worst: int = 0

    def update(self, amount):
        self.high = max(self.high, amount)
        self.worst = max(self.worst, self.high - amount)


def monthly(rows, left, right, rate):
    # Cash receipts and debits are booked independently of settlement dates.
    def month(epoch):
        return datetime.fromtimestamp(epoch, UTC).strftime('%Y-%m')
    debits, credits, realized, counts, outstanding = (Counter() for _ in range(5))
    for _, _, enter, sale, _, size, ratio, change, _ in rows:
        a, b = month(enter), month(sale)
        debits[a] += rate.debit(size)
        credits[b] += rate.credit(size, ratio)
        realized[b] += change
        counts[b] += 1
        if a != b:
            outstanding[a] += rate.debit(size)
    first = free = INITIAL
    periods = {}
    for m in sorted({month(t * 3600) for t in range(left, right, 24)}):
        free += credits[m] - debits[m]
        periods[m] = dict(opening=first, n=counts[m], net=realized[m], end=first + realized[m],
                          debits=debits[m], credits=credits[m], cash_end=free, open_cost=outstanding[m])
        first += realized[m]
        require(first == free + outstanding[m], 'monthly debit accounting')
    require(free == first, 'sale still outstanding')
    return periods


def play(tape, signals, left, right, rule, rate, trace=False):
    """Calendar advances by one hour. New decisions never use any current-bar price."""
    require(left % 6 == 0 and rule in ('baseline', 'persist'), 'calendar')
    held = pending = None
    booked = free = INITIAL
    completed, marked = Down(), Down()
    count, rows, actions, extension_count = Counter(), [], [], []
    gross = exposure = 0
    for t in range(left, right):
        selected = None
        if t % 6 == 0:
            verdict = signals[t]
            count['reviews'] += 1
            count['signals'] += verdict.symbol is not None
            if verdict.symbol is None:
                disposition = 'quiet'
            elif held is not None:
                disposition = 'busy'
                count['overlap'] += 1
            elif t + 25 >= right:
                disposition = 'late'
                count['late'] += 1
            elif not (amount := rate.size(booked)):
                disposition = 'too_small'
                count['too_small'] += 1
            else:
                require(pending is None and free == booked, 'overlap')
                pending = (t+1, verdict, amount)
                disposition = 'ordered'
            if trace:
                actions.append([t*3600, verdict.n, verdict.up, verdict.symbol, disposition])
            if rule == 'persist' and held is not None and held.due == t + 1:
                selected = held.review(t, signals[t-6], verdict, right)

        if pending is not None and t == pending[0]:
            _, nomination, principal = pending
            pending = None
            b = tape[nomination.symbol][t-START]
            if b is None or b.open <= 0:
                count['missing_entry'] += 1
                continue
            held = Position(t, nomination, principal, b.open, t+24, 'time' if rule == 'baseline' else 'pending')
            free -= rate.debit(principal)
            require(10 * (principal + 2 * rate.fee) <= booked, 'admission')
        if held is None:
            continue
        b = tape[held.symbol][t-START]
        if b is None or b.open <= 0 or (t < held.due and b.low <= 0):
            return dict(trades=rows, net=None, closed_net=booked - INITIAL, free=free, missing=t*3600,
                        outstanding=rate.debit(held.principal), **count)
        if t == held.due:
            why, ratio = held.label, b.open / held.price
            require(why in ('time', 'limit', 'change', 'boundary'), 'unresolved promise')
        else:
            exposure += held.principal
            if b.low <= 0.85 * held.price:
                why, ratio = 'stop', min(0.85, b.open / held.price)
            else:
                # A review-hour stop preempts any tentative update.
                if selected == 'extend':
                    held.extensions += 1
                    held.due += 6
                    require(held.extensions <= 8 and held.due < right, 'extension')
                elif selected:
                    held.label = selected
                marked.update(free + rate.credit(held.principal, b.close / held.price))
                continue
        free += rate.credit(held.principal, ratio)
        pnl = free - booked
        require(pnl == rate.result(held.principal, ratio), 'cash reconciliation')
        booked = free
        completed.update(free)
        marked.update(free)
        gross += floor(held.principal * ratio) - held.principal
        rows.append([(held.t-1)*3600, held.symbol, held.t*3600, t*3600, why, held.principal, ratio, pnl, free])
        extension_count.append(held.extensions)
        held = None
    require(held is None and pending is None and free == booked and booked == INITIAL + sum(r[7] for r in rows),
            'final money')
    require(count['signals'] == sum(count[k] for k in ('late','overlap','too_small','missing_entry')) + len(rows),
            'all nominations')
    require(exposure == sum(q[5] * ((q[3] - q[2])//3600 + (q[4] == 'stop')) for q in rows), 'principal hours')
    result = {k: count[k] for k in ('reviews','signals','too_small','overlap','late','missing_entry')}
    result.update(trades=rows, draw=completed.worst, marked_draw=marked.worst, principal_hours=exposure,
                  sol=passive(tape, left, right, rate), net=free - INITIAL, gross=gross, n=len(rows),
                  extensions=extension_count, reasons=dict(Counter(row[4] for row in rows)),
                  stops=sum(row[4] == 'stop' for row in rows), worst_loss=max([0]+[-row[7] for row in rows]),
                  debits=sum(rate.debit(row[5]) for row in rows), credits=sum(rate.credit(row[5],row[6]) for row in rows),
                  monthly=monthly(rows,left,right,rate), **omissions(rows,rate))
    if trace:
        result['actions'] = actions
    return result
