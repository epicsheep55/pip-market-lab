"""PIP-210 | single candidate and fixed comparisons, no connection to a venue."""
from collections import Counter
from dataclasses import dataclass
from math import floor, isfinite
from archive import H, NAMES, month, require, timestamp

COST = {'lower': (10, 310), 'standard': (20, 3100), 'higher': (50, 6200)}
START, TICKET, CEILING = 8_000_000, 620_000, 820_000
ACTIVE = {'recovery': 3, 'adaptive': 1}
POLICIES = (*ACTIVE, 'first', 'three', 'sol', 'cash')


def credit(ratio, bp):
    require(isfinite(ratio) and ratio > 0, 'invalid price ratio')
    return floor(TICKET*((10000-bp)/10000)**2*ratio)


def pnl(ratio, cost):
    bp, fee = COST[cost]
    return credit(ratio, bp)-TICKET-2*fee


def permitted(settled, available, debit):
    return debit <= min(CEILING, settled//10, available)


def observation(history):
    """-27 is a close. The 24-hour block starts one row later. Both windows end before D."""
    if len(history) != 168 or not all(history):
        return None
    before, bottom, latest = (history[i][3] for i in (-27, -3, -1))
    sell, recent = history[-26:-2], history[-2:]
    q1, q2 = sum(r[4] for r in sell), sum(r[4] for r in recent)
    if min(q1, q2) <= 0:
        return None
    first, second = sum(r[6] for r in sell)/q1, sum(r[6] for r in recent)/q2
    return dict(before=before, after24=bottom, last=latest, fall=bottom < before,
                old_dollars=q1, new_dollars=q2, old_share=first, new_share=second,
                increase=second-first, relative=latest/before,
                eligible=bottom < before and first < .5 and pnl(before/latest, 'higher') > 0)


def review(bars, d, rules):
    histories = {s: [bars[s].get(t) for t in range(d-168*H, d, H)] for s in NAMES}
    state = {s: observation(histories[s]) for s in NAMES}
    falling = sum(row['fall'] for row in state.values() if row)
    complete = all(state.values())
    broad = complete and falling >= 5
    depressed = [s for s in NAMES if broad and state[s]['eligible']]
    chosen = sorted((s for s in depressed if state[s]['new_share'] > .5),
                    key=lambda s: (-state[s]['increase'], s))
    peers = [s for s in depressed if state[s]['new_share'] <= .5]
    reference = {}
    for s in chosen:
        if peers:
            reference[s] = min(peers, key=lambda z: (abs(state[s]['relative']-state[z]['relative']), z))
    old = [rules.row(histories[s]) if all(histories[s]) else None for s in NAMES]
    winner = rules.pick(11, old, NAMES, None)
    return dict(recovery=chosen, adaptive=[] if winner is None else [NAMES[winner]],
                state=state, peer=reference, broad=broad, falling=falling, complete=complete,
                before_flip=len(depressed), non_reversing=len(peers))


@dataclass(frozen=True)
class Position:
    decision: int
    symbol: str
    price: float

    @property
    def entry(self):
        return self.decision + H


@dataclass(frozen=True)
class Sale:
    lot: Position
    t: int
    reason: str
    phase: str
    ratio: float
    net: int
    gross: int

    def row(self):
        return [self.lot.decision, self.lot.symbol, self.lot.entry, self.t, self.reason, self.net]


class Fall:
    def __init__(self, t):
        self.peak = START
        self.peak_time = t
        self.maximum = 0
        self.interval = None
        self.relative = 0.0

    def add(self, t, cash):
        if cash > self.peak:
            self.peak, self.peak_time = cash, t
        drop = self.peak-cash
        if drop > self.maximum:
            self.maximum = drop
            self.interval = [timestamp(self.peak_time), timestamp(t), self.peak, cash]
        self.relative = max(self.relative, drop/self.peak)

    def details(self):
        return dict(maximum=self.maximum, interval=self.interval, fractional_maximum=self.relative)


def exit_rule(lot, h, bar, end, active):
    """Decide an exit and its intrabar ordering. The expiry open precedes the expiry low."""
    op, _, low = bar[:3]
    if not active:
        return ('hold', 'open', op/lot.price) if h == end-H else None
    if h == lot.entry + 24*H:
        return 'time', 'open', op/lot.price
    require(lot.entry <= h < lot.entry+24*H, 'clock')
    if low <= .85*lot.price:
        return 'stop', 'open' if op <= .85*lot.price else 'low', min(.85, op/lot.price)
    return None


def peer_result(series, d, name, end, cost):
    """Separate price comparison. No effect on orders or on the cash account."""
    bar = series.get(d+H)
    if bar is None:
        return None
    position = Position(d, name, bar[0])
    for h in range(d+H, d+26*H, H):
        bar = series.get(h)
        if bar is None:
            return None
        result = exit_rule(position, h, bar, end, True)
        if result:
            why, _, r = result
            return h, why, pnl(r, cost)
    raise ValueError('missing peer exit')


def passive_schedule(rule, start, purchases):
    if rule == 'three':
        return {start: list(NAMES[:3])}
    if rule == 'sol':
        return {start: ['SOLUSDT']}
    fixed = {}
    if rule == 'first':
        seen = set()
        for lot in purchases:
            if lot.symbol not in seen:
                fixed.setdefault(lot.decision, []).append(lot.symbol)
                seen.add(lot.symbol)
            if len(seen) == 3:
                break
    return fixed


def recheck_kept(sales, debit, deleting):
    """With a fixed schedule, reserve the debit at D. No capital from sales in D can fund it."""
    balance = free = START
    events = []
    for k, sale in enumerate(sales):
        if k not in deleting:
            events.append((sale.lot.decision, 0, k))
            events.append((sale.t, 1, k))
    for t, is_sale, k in sorted(events):
        if is_sale:
            free += debit+sales[k].net
            balance += sales[k].net
        else:
            if not permitted(balance, free, debit):
                return {'funded': False, 'end': None, 'first_refusal': t}
            free -= debit
    require(balance == free, 'reserved cash remained on fixed schedule')
    return {'funded': True, 'end': balance, 'first_refusal': None}


def concentration(sales, debit, selector):
    totals = Counter()
    for i, s in enumerate(sales):
        totals[selector(i, s)] += s.net
    positives = [key for key in totals if totals[key] > 0]
    winner = min(positives, key=lambda key: (-totals[key], key), default=None)
    excluded = {i for i, s in enumerate(sales) if selector(i, s) == winner}
    amount = totals[winner] if winner is not None else 0
    result = recheck_kept(sales, debit, excluded)
    remaining = sum(s.net for s in sales)-amount
    require(not result['funded'] or result['end'] == START+remaining, 'omission funding')
    return dict(positive_contributor=winner, contribution=amount, omitted=len(excluded),
                remaining_sales=len(sales)-len(excluded), remaining_net=remaining, **result)


def full_months(a, b):
    return list(dict.fromkeys(month(t) for t in range(a, b, 24*H)))


def new_month(start_cash, start_settled):
    return dict(opening_free=start_cash, opening_settled=start_settled,
                entries=0, debits=0, credits=0, sales=0, net=0)


def replay(bars, reviews, begin, end, rule, cost, original=()):
    """An hour-by-hour ledger. Signal rows are computed from past prices only."""
    active = rule in ACTIVE
    cap = ACTIVE.get(rule, 3)
    bp, fee = COST[cost]
    debit = TICKET + 2*fee
    schedule = passive_schedule(rule, begin, original)
    settled = free = START
    settled_fall, marked_fall = Fall(begin), Fall(begin)
    counts = Counter()
    exposure = Counter()
    calendar, history, purchases, trades, peers, ledger = {}, [], [], [], [], []
    active_lots, pending = {}, []
    unresolved = None
    decision_details = {}
    peak_lots = 0
    min_free = START

    def settle(t, s, res):
        nonlocal free, settled
        why, phase, ratio = res
        p = active_lots.pop(s)
        payment = credit(ratio, bp)
        net = payment - debit
        trades.append(Sale(p, t, why, phase, ratio, net, credit(ratio, 0)-TICKET))
        free += payment
        settled += net
        statement['sales'] += 1
        statement['net'] += net
        statement['credits'] += payment
        settled_fall.add(t, settled)
        require(free + debit*len(active_lots) == settled, 'settlement arithmetic')

    for h in range(begin, end, H):
        ym = month(h)
        if ym not in calendar:
            calendar[ym] = new_month(free, settled)
        statement = calendar[ym]
        if (h-begin) % (6*H) == 0:
            require(not pending, 'old reservation')
            nominations = reviews[h][rule] if active else schedule.get(h, [])
            decisions = []
            for name in nominations:
                if rule == 'recovery' and name in active_lots:
                    code = 'held'
                elif len(active_lots) + len(pending) >= cap:
                    code = 'full'
                elif active and h+25*H >= end:
                    code = 'late'
                elif not permitted(settled, free-len(pending)*debit, debit):
                    code = 'budget'
                else:
                    code = 'order'
                    pending.append((h, name))
                    decision_details[h, name] = (len(active_lots)+len(pending), settled,
                                                  free - len(pending)*debit)
                counts[code] += 1
                decisions.append(code)
            if active:
                history.append([h, nominations, decisions])
        # A decision has just run before this hour's open. Existing positions still occupy slots.
        exits = {}
        for name, lot in active_lots.items():
            bar = bars[name].get(h)
            if bar is None:
                required_exit = h == (lot.entry+24*H if active else end-H)
                unresolved = {'name': name, 'utc': timestamp(h),
                              'reason': 'missing_exit' if required_exit else 'missing_held'}
                counts[unresolved['reason']] += 1
                break
            res = exit_rule(lot, h, bar, end, active)
            if res:
                exits[name] = res
        if unresolved:
            break
        for name in sorted(exits):
            if exits[name][1] == 'open':
                settle(h, name, exits[name])
        if pending and h == pending[0][0]+H:
            for d, name in pending:
                bar = bars[name].get(h)
                if bar is None:
                    counts['missing_entry'] += 1
                    if not active:
                        unresolved = dict(name=name, utc=timestamp(h), reason='missing_passive_entry')
                        break
                    continue
                require(name not in active_lots and len(active_lots) < cap and free >= debit,
                        'reservation exceeded')
                free -= debit
                min_free = min(min_free, free)
                pos = Position(d, name, bar[0])
                active_lots[name] = pos
                purchases.append(pos)
                statement['entries'] += 1
                statement['debits'] += debit
                res = exit_rule(pos, h, bar, end, active)
                if res:
                    require(res[1] == 'low', 'sale before purchase')
                    exits[name] = res
            pending = []
        if unresolved:
            break
        occupancy = len(active_lots)
        peak_lots = max(peak_lots, occupancy)
        exposure[occupancy] += 1
        for name in sorted(exits):
            if exits[name][1] == 'low':
                settle(h, name, exits[name])
        require(free + len(active_lots)*debit == settled and active_lots.keys() <= NAMES_SET,
                'capital conservation')
        mark = free + sum(credit(bars[name][h][3]/lot.price, bp) for name, lot in active_lots.items())
        marked_fall.add(h, mark)
        if month(h+H) != ym or h == end-H:
            statement.update(closing_free=free, closing_settled=settled, open_lots=len(active_lots),
                             open_cost=settled-free, marked_end=mark)
            require(statement['opening_free']+statement['credits']-statement['debits'] == free
                    and statement['opening_settled']+statement['net'] == settled, 'month cash')
    if not unresolved:
        require(not active_lots and not pending and free == settled == START+sum(s.net for s in trades),
                'unresolved balance')
        require(len(trades) == len(purchases) == counts['order']-counts['missing_entry'], 'fill count')
        require(list(calendar) == full_months(begin, end), 'months')
        require(recheck_kept(trades, debit, set())['end'] == settled, 'funded replay')
    omitted = {'sale': concentration(trades, debit, lambda i, s: i),
               'asset': concentration(trades, debit, lambda i, s: s.lot.symbol),
               'month': concentration(trades, debit, lambda i, s: month(s.t))}
    grouped = {s: {'n': 0, 'net': 0} for s in NAMES}
    peer_gains, corresponding_gains = [], []
    review_dates = set()
    missed_peer = peer_missing_price = delay_fail = 0
    for index, sale in enumerate(trades):
        p = sale.lot
        d, s = p.decision, p.symbol
        grouped[s]['n'] += 1
        grouped[s]['net'] += sale.net
        slots, at_decision, room = decision_details[d, s]
        entry_row = dict(sale_index=index, decision=timestamp(d), symbol=s, entry=timestamp(p.entry),
                         sale=timestamp(sale.t), reason=sale.reason, phase=sale.phase,
                         reserved_slots=slots, settled_at_decision=at_decision, free_after_reserving=room,
                         entry_price=p.price, ratio=sale.ratio, gross=sale.gross, debit=debit,
                         credit=sale.net+debit, fixed=2*fee, proportional=sale.gross-sale.net-2*fee,
                         net=sale.net, before=None, old_share=None, recent_share=None, delayed_room=None,
                         peer=None, peer_exit=None, peer_net=None)
        if rule == 'recovery':
            f = reviews[d]['state'][s]
            room = pnl(f['before']/p.price, 'higher')
            delay_fail += room <= 0
            entry_row.update(before=f['before'], old_share=f['old_share'], recent_share=f['new_share'],
                             delayed_room=room)
            other = reviews[d]['peer'].get(s)
            if other is None:
                missed_peer += 1
            else:
                entry_row['peer'] = other
                result = peer_result(bars[other], d, other, end, cost)
                if result is None:
                    peer_missing_price += 1
                else:
                    h, reason, earning = result
                    entry_row.update(peer_exit=timestamp(h), peer_net=earning)
                    peers.append([d, s, other, h, reason, earning])
                    peer_gains.append(earning)
                    corresponding_gains.append(sale.net)
                    review_dates.add(d)
        ledger.append(entry_row)
    gross = sum(t.gross for t in trades)
    net = settled-START
    fixed = 2*fee*len(trades)
    by_month = [[m, q['sales'], q['net']] for m, q in calendar.items()]
    pair_delta = [a-b for a, b in zip(corresponding_gains, peer_gains, strict=True)]
    paired = dict(n=len(peers), distinct_decisions=len(review_dates), no_peer=missed_peer,
                  peer_unpriced=peer_missing_price, recovery=sum(corresponding_gains), peer=sum(peer_gains),
                  net_gap=sum(pair_delta), wins=sum(x > 0 for x in pair_delta),
                  ties=sum(x == 0 for x in pair_delta), no_top_gap=sum(pair_delta)-max([0, *pair_delta]),
                  distinct_peer_trades=len({(p[0], p[2]) for p in peers}))
    if rule == 'recovery':
        require(len(trades) == paired['n']+missed_peer+peer_missing_price, 'missing match count')
    monthly = [dict(month=m, **q) for m, q in calendar.items()]
    core = dict(sales=[sale.row() for sale in trades], net=None if unresolved else net,
                draw=settled_fall.maximum, gross=gross, without_best=omitted['sale']['remaining_net'],
                months=by_month, decisions=history, peers=peers)
    changes = [q[2] for q in by_month]
    diagnostics = dict(
        end=None if unresolved else settled, unresolved=unresolved, closed_net=net, gross=gross,
        fixed=fixed, proportional=gross-fixed-net, principal=TICKET*len(trades),
        debits=debit*len(purchases), credits=sum(t.net+debit for t in trades), free=free,
        sales=len(trades), entries=len(purchases), wins=sum(t.net>0 for t in trades),
        losses=sum(t.net<0 for t in trades), flat=sum(t.net==0 for t in trades),
        positive_before_cost_only=sum(t.gross > 0 and t.net <= 0 for t in trades),
        stops=sum(t.reason == 'stop' for t in trades),
        opening_gaps=sum(t.reason == 'stop' and t.ratio < .85 for t in trades),
        reviews=len(history), qualifying_reviews=sum(bool(q[1]) for q in history), counts=dict(counts),
        distinct_entry_hours=len({p.entry for p in purchases}),
        distinct_entry_days=len({p.entry//(24*H) for p in purchases}),
        occupancy_hours={str(i): exposure[i] for i in range(4)}, peak_open=peak_lots,
        position_hours=sum(k*v for k, v in exposure.items()), min_free=min_free,
        positive_months=sum(x > 0 for x in changes), negative_months=sum(x < 0 for x in changes),
        flat_months=sum(x == 0 for x in changes),
        adjacent_gains=sum(x > 0 and y > 0 for x, y in zip(changes, changes[1:])),
        adjacent_reversals=sum(x*y < 0 for x, y in zip(changes, changes[1:])),
        settled_fall=settled_fall.details(), marked_fall=marked_fall.details(), omissions=omitted,
        by_name=grouped, paired=paired, delayed_hurdle_failed=delay_fail)
    return core, diagnostics, ledger, monthly, purchases


NAMES_SET = set(NAMES)
