"""Chronological PIP-189 simulator. The caller supplies only a signal list and an hourly price reader."""
from collections import Counter
from math import floor, isfinite

H = 3600
START = 8_000_000
RATES = {'standard': (20, 3100), 'higher': (50, 6200)}
PAID = {'time', 'stop'}
CANCELED = {'no_entry', 'frozen_pending'}
MISSING = {'held_missing', 'exit_missing'}
FAMILIES = ((1, 5, 7, 10), (2, 8, 9), (3, 4, 6, 12))
FAMILY_NAMES = ('trend', 'pullback', 'activity')


def require(test, why='invariant'):
    if not test:
        raise ValueError(why)


def tally(names):
    count = Counter(n for n in names if n is not None)
    if not count:
        return None, 0, False
    top = max(count.values())
    tied = sorted(n for n, support in count.items() if support == top)
    return tied[0], top, len(tied) > 1


def ballot(signal, held):
    """Keep full-basket rankings. Suppress only held names. Return diagnostics and each proposal."""
    _, count, rising, _, picks = signal
    require(len(picks) == 12 and 0 <= rising <= count <= 7, 'malformed rankings')
    require(count >= 4 or not any(picks), 'too few assets for signal')
    adaptive = 0 if rising * 5 >= count * 3 else 1 if rising * 5 <= count * 2 else None
    require(adaptive is not None or picks[10] is None, 'invalid adaptive choice')
    kept = [name if name not in held else None for name in picks]
    all_name, all_n, all_tie = tally(kept)
    members = [tally(kept[k-1] for k in ids + ((11,) if adaptive == f else ()))
               for f, ids in enumerate(FAMILIES)]
    winners, ties = [v[0] for v in members], [v[2] for v in members]
    agreed, support, _ = tally(winners)
    proposals = {'family': agreed if support >= 2 else None, 'raw': all_name if all_n >= 2 else None}
    return [winners, ties, all_name, all_n, all_tie], proposals


def ticket(settled, reserved, fee):
    require(0 <= reserved <= settled and fee >= 0)
    room = min(820_000, settled // 10, settled - reserved)
    principal = min(620_000, (room - 2 * fee) // 10_000 * 10_000)
    return principal if principal >= 420_000 else None


def pnl(principal, ratio, rate):
    bp, f = RATES[rate]
    require(isfinite(ratio) and ratio > 0, 'impossible price')
    return floor(principal * ((10_000 - bp) / 10_000) ** 2 * ratio) - principal - 2 * f


def passive(bar, name, a, b, rate):
    initial = bar(name, a+H)
    final = bar(name, b-H)
    missing = sum(bar(name, h) is None for h in range(a+2*H, b-H, H))
    net = pnl(620_000, final[0] / initial[0], rate) if initial and final else None
    return net, missing


def account(signals, bar, a, b, rate, policy, sol):
    """Reserve before reading the current bar. Consume one bar at a time even for simultaneous closures."""
    require(policy in ('family', 'raw') and a % (6*H) == b % (6*H) == 0 and a < b)
    require([s[0] for s in signals] == list(range(a, b, 6*H)), 'missing or extra signal')
    fee = RATES[rate][1]
    settled, reserved, min_cash, max_reserved = START, 0, START, 0
    high_water, draw = START, 0
    pending, live, frozen = None, {}, False
    reviews, positions, proceeds = [], [], {}
    processed, risk_hours = Counter(), [0]*4
    risk_principal_hours, max_slots, suppressed, observations = 0, 0, 0, 0
    tie_counts = {k: [0]*4 for k in ('reviews', 'ordered')}
    with_tie, decisive_tie, unanimous = 0, 0, 0
    for h in range(a, b, H):
        if (h-a) % (6*H) == 0:
            require(pending is None)
            signal = signals[(h-a)//(6*H)]
            held = sorted(live)
            heads, proposals = ballot(signal, held)
            candidate = proposals[policy]
            require(candidate not in live)
            suppressed += sum(n in held for n in signal[4])
            size = ticket(settled, reserved, fee)
            if frozen:
                status = 'frozen'
            elif h+25*H >= b:
                status = 'late'
            elif len(live) >= 3:
                status = 'full'
            elif not candidate:
                status = 'quiet'
            elif size is None:
                status = 'budget'
            else:
                status = 'ordered'
                pending = [h, candidate, size, None, None, None]
                require(size+2*fee <= min(820_000, settled//10, settled-reserved))
                positions.append(pending)
                reserved += size + 2*fee
                require(reserved <= settled and len(held) < 3)
            reviews.append([h, held, *heads, candidate, status, size if status == 'ordered' else None])
            processed[status] += 1
            for subset in ('reviews', 'ordered'):
                if subset == 'ordered' and status != 'ordered':
                    continue
                for i, tied in enumerate([*heads[1], heads[4]]):
                    tie_counts[subset][i] += tied
            if status == 'ordered':
                if policy == 'family':
                    support = [heads[1][j] for j, n in enumerate(heads[0]) if n == candidate]
                    require(len(support) >= 2)
                    unanimous += len(support) == 3
                    with_tie += any(support)
                    decisive_tie += support.count(False) < 2
                else:
                    with_tie += heads[4]
                    decisive_tie += heads[4]

        min_cash = min(min_cash, settled-reserved)
        max_reserved = max(max_reserved, reserved)
        current = {}
        if pending is not None and pending[0] < h:
            d, name, size = pending[:3]
            require(not frozen and d+H == h and name not in live and len(live) < 3)
            current[name] = bar(name, h)
            if current[name] is None:
                reserved -= size+2*fee
                pending[3:] = ['no_entry', h, None]
            else:
                live[name] = (pending, current[name][0])
            pending = None
        require(len(live) + int(pending is not None) <= 3)
        max_slots = max(max_slots, len(live))
        changes = []
        exposure_count = 0
        for name, (order, entry) in live.items():
            if order[3] in MISSING:
                continue
            d, _, size = order[:3]
            require(order[3] is None and d+H <= h <= d+25*H)
            if name not in current:
                current[name] = bar(name, h)
            hourly = current[name]
            observations += 1
            expires = h == d+25*H
            if hourly is None:
                order[3:] = ['exit_missing' if expires else 'held_missing', h, None]
                frozen = True
                continue
            opening, low = hourly
            require(0 < low <= opening and isfinite(opening))
            if expires:
                reason, ratio = 'time', opening / entry
            else:
                exposure_count += 1
                risk_principal_hours += size
                if low > .85*entry:
                    continue
                reason, ratio = 'stop', min(.85, opening/entry)
            net = pnl(size, ratio, rate)
            order[3:] = [reason, h, net]
            gross = floor(size * round(ratio, 12)) - size
            proceeds[d] = (gross, pnl(size, ratio, 'higher'))
            changes.append((name, size+2*fee, net))
        risk_hours[exposure_count] += 1
        if frozen and pending is not None:
            require(pending[0] == h)
            pending[3:] = ['frozen_pending', h, None]
            reserved -= pending[2]+2*fee
            pending = None
        for name, _, _ in changes:
            del live[name]
        reserved -= sum(v[1] for v in changes)
        settled += sum(v[2] for v in changes)
        high_water = max(high_water, settled)
        draw = max(draw, high_water-settled)
        booked = sum(item[0][2]+2*fee for item in live.values()) + (pending[2]+2*fee if pending else 0)
        require(0 <= booked == reserved <= settled, 'cash conservation')
        min_cash = min(min_cash, settled-reserved)
    require(pending is None and bool(live) == frozen)
    require(all(x[3] in PAID | MISSING | CANCELED for x in positions))
    filled = [p for p in positions if p[3] not in CANCELED]
    closed = [p for p in positions if p[3] in PAID]
    changes = [p[5] for p in closed]
    require(settled == START + sum(changes) and len(filled) == len(closed)+len(live))
    require(sum(risk_hours) * H == b-a and len(closed) == len(proceeds))
    result = dict(settled=settled, reserved=reserved, available=settled-reserved,
                  net=None if frozen else settled-START, unresolved=frozen,
                  bought=len(filled), sold=len(closed), wins=sum(n > 0 for n in changes),
                  stops=sum(p[3] == 'stop' for p in closed), fees=fee*(len(filled)+len(closed)),
                  best=max(changes, default=None),
                  without_best=settled-START-max(0, max(changes)) if changes and not frozen else None,
                  sol=sol, reviews=reviews, positions=positions)
    gross = sum(v[0] for v in proceeds.values())
    diagnostic = dict(gates=dict(processed), exits=dict(Counter(p[3] for p in positions)),
                      cash_floor=min_cash, peak_reserved=max_reserved, max_filled_slots=max_slots,
                      closed_gross=gross, closed_net=sum(changes), drawdown=draw,
                      closed_cost=gross-sum(changes), closed_fixed=2*fee*len(closed),
                      turnover_in=sum(p[2] for p in filled), priced_turnover_in=sum(p[2] for p in closed),
                      risk_hours=risk_hours, risk_principal_hours=risk_principal_hours,
                      observed_or_missing_held_bars=observations, suppressed=suppressed,
                      ties=tie_counts, support_has_tie=with_tie, support_needs_tie=decisive_tie,
                      unanimous=unanimous if policy == 'family' else None,
                      by_name={n: dict(bought=sum(p[1] == n for p in filled),
                                      sold=sum(p[1] == n for p in closed),
                                      closed_net=sum(p[5] for p in closed if p[1] == n))
                               for n in sorted({p[1] for p in filled})})
    return result, diagnostic, proceeds


def reprice(positions, proceeds):
    """Recheck every original desired ticket at higher fees, including the path to each decision."""
    planned, events = {}, {}
    for p in positions:
        d, name, principal, reason, h, change = p
        require(d not in planned and reason in PAID | CANCELED | MISSING and h >= d)
        planned[d] = p
        events.setdefault(h, []).append(p)
    settled, reserved, count = START, 0, 0
    extra = 2 * RATES['higher'][1]
    for h in sorted(planned.keys() | events.keys()):
        due = events.get(h, ())
        gaps = [p[0] for p in due if p[3] not in PAID]
        if gaps:
            return dict(net=None, sales=count, reason='missing', decision=min(gaps))
        if h in planned:
            debit = planned[h][2] + extra
            if debit > min(820_000, settled//10, settled-reserved):
                return dict(net=None, sales=count, reason='budget', decision=h)
            reserved += debit
        settled += sum(proceeds[p[0]][1] for p in due)
        reserved -= sum(p[2]+extra for p in due)
        count += len(due)
        require(0 <= reserved <= settled)
    require(reserved == 0 and count == len(positions))
    return dict(net=settled-START, sales=count, reason=None, decision=None)
