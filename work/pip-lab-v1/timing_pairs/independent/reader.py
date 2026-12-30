"""Read the original calendar only. Build and test every allowed coin reversal."""
from collections import Counter, defaultdict
from datetime import datetime, UTC
from decimal import Decimal as D, getcontext, ROUND_FLOOR, ROUND_CEILING
from itertools import accumulate, product
import csv, hashlib, json, sys
from seal import HERE, SRC, PRICE, COINS, save, frozen_files, digest

getcontext().prec = 70
H = 3600
START = 1753401600
REVIEW = 1754006400
END = 1798416000
TICKET = D('0.62')
PRICE_FACTOR = D('0.85')
BUY_FEE = D('1.001')
OUT_FEE = D('.999')
SCALE = 10 ** 12
EIGHT = 8 * SCALE
FLOOR = 620 * SCALE // 100
COSTS = (10, 40)
VACANT = '2025-10-01T13:00Z'


def ticks(a, step, up=False):
    return (a / step).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR) * step


def timestamp(t):
    return datetime.fromtimestamp(t, UTC).strftime('%Y-%m-%dT%H:%MZ')


def instant(v):
    t = int(datetime.fromisoformat(v).timestamp())
    assert timestamp(t) == v and t % H == 0
    return t


def exact(v):
    i = int(v * SCALE)
    assert D(i) / SCALE == v, v
    return i


def usd(i):
    return format(D(i) / SCALE, 'f')


def write_csv(name, rows):
    with (HERE / name).open('x', newline='', encoding='ascii') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def prices():
    manifest = json.loads((PRICE / 'Manifest.json').read_text(encoding='utf-8'))
    assert not manifest['stopped']
    book = {}
    for coin in COINS:
        path = PRICE / (coin + '.csv')
        assert digest(path) == manifest['files'][path.name]
        bars = {}
        with path.open('r', encoding='ascii', newline='') as f:
            it = csv.reader(f)
            assert next(it) == 'epoch open high low close volume turnover'.split()
            for t, row in zip(range(START, END, H), it, strict=True):
                assert int(row[0]) == t and len(row) == 7
                values = list(map(D, row[1:]))
                assert all(x.is_finite() and x > 0 for x in values)
                o, h, l, c, volume, turnover = values
                assert l <= min(o, c) <= max(o, c) <= h
                bars[t] = o, l, c
        book[coin] = bars
    return book


def read_calendar():
    with (SRC / 'Sales.csv').open(encoding='ascii', newline='') as f:
        rows = list(csv.DictReader(f))
    calendars = {bp: sorted((x for x in rows if x['case'] == f'all/{bp}/lot'),
                          key=lambda x: x['decision_utc']) for bp in COSTS}
    signatures = [[tuple(row[k] for k in ('decision_utc', 'entry_utc', 'symbol', 'exit_utc'))
                  for row in calendars[bp]] for bp in COSTS]
    assert len(signatures[0]) == 266 and signatures[0] == signatures[1]
    times, names = [], []
    last_exit = REVIEW - H
    for dec, entry, sym, sale in signatures[0]:
        d, e, x = map(instant, (dec, entry, sale))
        assert REVIEW <= d and d % (6*H) == 0 and last_exit < d
        assert sym in COINS and d + H == e <= x < END and x <= e + 24*H
        times.append(d)
        names.append(sym)
        last_exit = x
    return calendars, times, names


def buy(rule, level, bp):
    adverse = D(bp) / 10000
    purchase = ticks(level * (1 + adverse), rule['tick'], True)
    stress = ticks(purchase * PRICE_FACTOR * (1-adverse), rule['tick'])
    units = ticks(TICKET / (purchase * BUY_FEE), rule['step'])
    gross = purchase * units
    assert gross * BUY_FEE <= TICKET < purchase * (units + rule['step']) * BUY_FEE
    if gross < D('.42'):
        return 'principal'
    if not rule['minimum'] <= units <= rule['maximum']:
        return 'units'
    if not valid_quote(rule, gross):
        return 'entry_value'
    if not valid_quote(rule, stress * units):
        return 'stress_value'
    return units, purchase, stress


def valid_quote(rule, value):
    return max(rule['min_funds'], rule['quote_min']) <= value <= rule['quote_max']


def check(dec, coin, bp, book, rules):
    bars = book[coin]
    close = buy(rules[coin], bars[dec-H][2], bp)
    opening = buy(rules[coin], bars[dec+H][0], bp)
    return close, opening


def trade(dec, coin, bp, book, rules, tests):
    gate, opened = tests
    assert isinstance(gate, tuple) and isinstance(opened, tuple)
    bars, r = book[coin], rules[coin]
    e = dec + H
    units, bought, stress = opened
    ref = bought * PRICE_FACTOR
    sale_at = next((t for t in range(e, e+24*H, H) if bars[t][1] <= ref), e+24*H)
    reason = 'time' if sale_at == e+24*H else 'stop'
    quote = bars[sale_at][0]
    if reason == 'stop':
        quote = min(quote, ref)
    sold = ticks(quote * (1-D(bp)/10000), r['tick'])
    assert units % r['step'] == 0 and r['minimum'] <= units <= r['maximum']
    assert valid_quote(r, sold * units)
    principal = units * bought
    debit = principal * BUY_FEE
    credit = units * sold * OUT_FEE
    gross = (quote - bars[e][0]) * units
    fees = (bought + sold) * units * D('.001')
    adjustment = gross - (sold - bought) * units
    assert adjustment >= 0 and credit - debit == gross - adjustment - fees
    return dict(decision_utc=timestamp(dec), symbol=coin, entry_utc=timestamp(e),
                exit_utc=timestamp(sale_at), reason=reason, units=units, buy=bought, sale=sold,
                debit=debit, credit=credit, net=credit-debit, raw_open=bars[e][0],
                raw_exit=quote, cap=TICKET, principal=principal, unused_cap=TICKET-debit,
                fees=fees, adverse_and_ticks=adjustment, gross=gross, stress_sale_price=stress)


def reproduce(calendars, times, names, book, rules):
    originals = {}
    for bp, ledger in calendars.items():
        cash = D(8)
        originals[bp] = []
        for idx, row in enumerate(ledger):
            d, coin = times[idx], names[idx]
            assert D('0.1') * cash >= TICKET
            result = trade(d, coin, bp, book, rules, check(d, coin, bp, book, rules))
            cash += result['net']
            full = dict(result, settled=cash, case=f'all/{bp}/lot')
            assert full.keys() == row.keys()
            for field, expected in full.items():
                actual = row[field] if isinstance(expected, str) else D(row[field])
                assert actual == expected, (bp, idx+1, field, actual, expected)
            originals[bp].append(result)
    return originals


def paired(months, times, names, originals, book, rules):
    flipped = {bp: rows.copy() for bp, rows in originals.items()}
    audit, statuses, movable = [], {}, Counter()
    for month, indices in months.items():
        for start in range(0, len(indices), 2):
            group = indices[start:start+2]
            probes, failures = {}, []
            other = dict(zip(group, reversed(group)))
            def conflict(i):
                return i+1 < len(times) and times[i] + 25*H >= times[i+1]
            if len(group) == 1:
                decision = 'odd'
            elif names[group[0]] == names[group[1]]:
                decision = 'identical'
            elif any(conflict(i) for i in group):
                decision = 'next_decision'
            elif any(times[i]+25*H >= END for i in group):
                decision = 'window'
            else:
                for bp, i in product(COSTS, group):
                    probes[bp, i] = check(times[i], names[other[i]], bp, book, rules)
                for stage, label in enumerate(('close', 'open')):
                    for key, tests in probes.items():
                        bp, i = key
                        if isinstance(tests[stage], str):
                            failures.append(f'{label}/{bp}/{i+1}/{tests[stage]}')
                if failures:
                    decision = failures[0].split('/')[0]
                else:
                    decision = 'reversible'
                    movable[month] += 1
                    for bp, i in product(COSTS, group):
                        flipped[bp][i] = trade(times[i], names[other[i]], bp, book, rules,
                                               probes[bp, i])
            for i in group:
                statuses[i] = decision
            left, right = group[0], group[-1]
            audit.append(dict(month=month, first=left+1, second=right+1 if right!=left else '',
                              first_entry=timestamp(times[left]+H), first_coin=names[left],
                              second_entry=timestamp(times[right]+H) if right!=left else '',
                              second_coin=names[right] if right!=left else '', result=decision,
                              failed_checks='|'.join(failures)))
        for bp in COSTS:
            assert Counter(flipped[bp][i]['symbol'] for i in indices) == Counter(names[i] for i in indices)
    for bp in COSTS:
        for i, row in enumerate(flipped[bp]):
            assert i+1 == len(times) or instant(row['exit_utc']) < times[i+1]
            assert (row['symbol'] != names[i]) == (statuses[i] == 'reversible')
    return flipped, audit, statuses, movable


def profile(slots):
    """Offsets before each funded entry. The terminal cash is never a buy gate."""
    offsets = list(accumulate((amount for index, amount in slots), initial=0))
    assert slots
    return offsets[-1], min(offsets[:-1]), [(i, offset) for (i, _), offset in zip(slots, offsets)]


def advance(states, blocks):
    extended = []
    for cash, worst, breach in states:
        for change, low, details in blocks:
            before = cash + low
            first = breach
            if not first and before < FLOOR:
                first = next(i+1 for i, offset in details if cash + offset < FLOOR)
            extended.append((cash+change, min(worst, before), first))
    return extended


def comparison(values, benchmark, unavailable):
    greater = sum(v > benchmark for v in values)
    equal = values.count(benchmark)
    lower = len(values) - greater - equal
    return {name: [n, n+unavailable] for name, n in
            [('above', greater), ('equal', equal), ('below', lower)]}


def distribution(values):
    ordered = sorted(values)
    size = len(ordered)
    return dict(minimum=usd(ordered[0]),
                median=usd(D(ordered[(size-1)//2]+ordered[size//2])/2),
                maximum=usd(ordered[-1]), mean=usd(D(sum(ordered))/size))


def scenarios(bp, omit, months, original, reverse, movable, monthly):
    episode = str(bp) + ('_omit' if omit is not None else '_all')
    states = [(EIGHT, EIGHT, 0)]
    months_beaten = months_tied = months_lost = 0
    original_end = reversed_end = EIGHT
    checks = 0
    for month, indices in months.items():
        slots = [i for i in indices if i != omit]
        pair = [profile([(i, exact(rows[i]['net'])) for i in slots])
                for rows in (original, reverse)]
        if not movable[month]:
            assert pair[0] == pair[1]
        delta = pair[0][0] - pair[1][0]
        original_end += pair[0][0]
        reversed_end += pair[1][0]
        if movable[month]:
            months_beaten += delta > 0
            months_lost += delta < 0
            months_tied += delta == 0
        starts = [s[0] for s in states]
        substates = pair if movable[month] else pair[:1]
        states = advance(states, substates)
        checks += len(states)
        monthly.append(dict(case=episode, month=month, slots=len(slots),
                 switchable_pairs=movable[month], original_net=usd(pair[0][0]),
                 reversed_net=usd(pair[1][0]), original_minus_reversed=usd(delta),
                 midpoint=usd(D(pair[0][0] + pair[1][0])/2),
                 start_prefixes=len(starts), distinct_starts=len(set(starts)),
                 lowest_start=usd(min(starts)), highest_start=usd(max(starts)),
                 lowest_original_prebuy=usd(min(starts)+pair[0][1]),
                 lowest_reversed_prebuy=usd(min(starts)+pair[1][1]),
                 prefixes_with_breach=sum(bool(x[2]) for x in states)))
    n = len(states)
    assert n == 2**len(movable)
    assert states[0][0] == original_end and states[-1][0] == reversed_end
    assert states[0][2] == 0
    assert all((low < FLOOR) == bool(breach) for _, low, breach in states)
    fixed = [s[0] for s in states]
    feasible = [end for end, low, breach in states if not breach]
    missing = n - len(feasible)
    assert all(a+b == original_end+reversed_end for a,b in zip(fixed, reversed(fixed)))
    midpoint = usd(D(original_end + reversed_end)/2)
    summary = distribution(fixed)
    assert summary['mean'] == summary['median'] == midpoint
    first_fail = Counter(b for _, _, b in states if b)
    path_hash = hashlib.sha256()
    for idx,(end, low, b) in enumerate(states):
        path_hash.update(f'{idx},{end},{low},{b}\n'.encode('ascii'))
    outcome = dict(case=episode, slots=sum(map(len, months.values())) - int(omit is not None),
                   unchanged_cash=usd(original_end), unchanged_gain=usd(original_end-EIGHT),
                   unchanged_min_prebuy=usd(states[0][1]),
                   switch_months=len(movable), won=months_beaten, tied=months_tied, lost=months_lost,
                   prefix_checks=checks, schedules=n, affordable=len(feasible), unavailable=missing,
                   fully_measurable=not missing,
                   first_unaffordable_entry={original[i-1]['entry_utc']: count
                                              for i,count in sorted(first_fail.items())},
                   minimum_prebuy_of_affordable=usd(min(low for end,low,b in states if not b)),
                   terminal_only_under_6_20=sum(end < FLOOR for end in feasible),
                   vs_unchanged_bounds=comparison(feasible, original_end, missing),
                   vs_cash_bounds=comparison(feasible, EIGHT, missing),
                   affordable_distribution=distribution(feasible),
                   hypothetical_only_if_unavailable=dict(all_switched_cash=usd(reversed_end),
                       unchanged_minus_switched=usd(original_end-reversed_end),
                       minimum_prebuy=usd(min(low for _,low,_ in states)),
                       analytic_midpoint=midpoint, distribution=summary,
                       vs_unchanged=comparison(fixed, original_end, 0),
                       vs_cash=comparison(fixed, EIGHT, 0)),
                   sequence_hash=path_hash.hexdigest())
    return outcome


def self_check():
    # A terminal shortage is allowed. The very next purchase is refused.
    allowed = advance([(FLOOR, FLOOR, 0)], [profile([(0, -1)])])
    assert allowed == [(FLOOR - 1, FLOOR, 0)]
    refused = advance(allowed, [profile([(1, 7)])])
    assert refused == [(FLOOR+6, FLOOR-1, 2)]
    assert advance([(FLOOR, FLOOR, 0)], [profile([(0,-1),(1,7)])]) == refused
    assert advance(refused, [profile([(2,-11),(3,2)])])[0][2] == 2
    assert ticks(D('1.23456'), D('0.01'), True) == D('1.24')
    assert ticks(D('1.23456'), D('0.01')) == D('1.23')
    assert comparison([2,4,4,5], 4, 2) == {'above':[1,3], 'below':[1,3], 'equal':[2,4]}
    assert distribution([1, 2])['median'] == '0.0000000000015'


def main():
    frozen = HERE / 'Freeze.json'
    assert json.loads(frozen.read_text(encoding='utf-8'))['sha256'] == frozen_files()
    self_check()
    calendars, times, names = read_calendar()
    rules = {k:{s:D(p) for s,p in v.items()}
             for k,v in json.loads((SRC/'Rules.json').read_text()).items()}
    assert sorted(rules) == COINS
    book = prices()
    originals = reproduce(calendars, times, names, book, rules)
    months = defaultdict(list)
    for i,d in enumerate(times):
        months[timestamp(d+H)[:7]].append(i)
    omitted, = [i for i,d in enumerate(times) if timestamp(d+H) == VACANT]
    assert names[omitted] == 'ZEC'
    assert originals[10][omitted]['exit_utc'] == '2025-10-02T13:00Z'
    assert originals[10][omitted]['net'] == max(x['net'] for x in originals[10])
    swapped, audit, status, movable = paired(months, times, names, originals, book, rules)
    rows = []
    for bp in COSTS:
        for i in range(len(times)):
            for label, version in [('original',originals), ('reversed',swapped)]:
                rows.append(dict(adverse_bp=bp, slot=i+1, version=label, exclusion=status[i],
                                 **version[bp][i]))
    per_month = []
    results = [scenarios(bp, drop, months, originals[bp], swapped[bp], movable, per_month)
               for bp, drop in product(COSTS, (None,omitted))]
    summary = dict(utc_archive=[timestamp(START),timestamp(END)],
                   hours_by_symbol={sym:len(bars) for sym,bars in book.items()},
                   absent=0, invalid=0, unpriced=0, original_exact_rows=2*len(times),
                   original_fields_per_row=len(calendars[10][0]),
                   original_stops={bp:sum(x['reason']=='stop' for x in originals[bp]) for bp in COSTS},
                   reversed_stops={bp:sum(x['reason']=='stop' for x in swapped[bp]) for bp in COSTS},
                   entries_by_symbol=Counter(names), entry_count=len(times),
                   entry_months=len(months), switchable_months=movable,
                   pairing_and_singletons=Counter(a['result'] for a in audit),
                   classification_by_slot=Counter(status.values()),
                   vacancy=dict(slot=omitted+1, entry=VACANT, status=status[omitted],
                                alternative=swapped[10][omitted]['symbol'],
                                net_original={bp: originals[bp][omitted]['net'] for bp in COSTS},
                                net_reversed={bp: swapped[bp][omitted]['net'] for bp in COSTS}),
                   results=results)
    assert json.loads(frozen.read_text(encoding='utf-8'))['sha256'] == frozen_files()
    write_csv('Pairing.csv', audit)
    write_csv('Rows.csv', rows)
    write_csv('Months.csv', per_month)
    save(HERE/'Results.json', summary)
    save(HERE/'Receipt.json', {'saved_utc':datetime.now(UTC).isoformat(),
            'sha256':{file:digest(HERE/file) for file in
                      ('Freeze.json','Pairing.csv','Rows.csv','Months.csv','Results.json')}})
    print('Saved independent results after checking all inputs, original sales and combinations.')


if __name__ == '__main__':
    main()
