"""PIP-171. Independently check released source ledgers and an omitted-basket control."""
import csv
import hashlib
import json
import math
import struct
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
BTC = LAB / 'teams/replication20'
H = LAB / 'teams/hold_extension'
V = LAB / 'teams/vibe_cross'
CASES = {'standard': (20, 3100), 'stress': (50, 6200)}
START, SIZE, REF = 8_000_000, 620_000, 5_000_000
PINS = {
    BTC / 'Release.json': '311745d34cf7976235686340e68df8e0b58fee66c6e6ad1ecf66f5dc3851725d',
    H / 'handoff.json': 'a1864085123ee0b6e42ef241075d459a905a664fda1b07599ea2a36827aba81a'
}


def check(ok, reason):
    if not ok:
        raise ValueError(str(reason))


def verify(row, **values):
    for key, value in values.items():
        check(row[key] == str(value), (key, row[key], value, row))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def lines(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def seals():
    seen = set()
    def confirm(path, expected):
        check(digest(path) == expected, f'changed source {path.name}')
        seen.add(path)
    for path, seal in PINS.items():
        confirm(path, seal)
        for name, want in load(path)['files'].items():
            confirm(path.parent / name, want)
    b = load(BTC / 'common_clock/Receipt.json')
    for group, folder in [('files', BTC / 'common_clock'), ('source', V)]:
        for name, want in b[group].items():
            confirm(folder / name, want)
    check(b['source'] == load(BTC / 'Freeze.json')['PIP-153'], 'BTC inputs')
    ext = load(H / 'receipt.json')['sealed']
    confirm(H / 'code.json', ext['source_seal'])
    confirm(H / 'plan.json', load(H / 'code.json')['sealed']['plan'])
    for name, want in load(H / 'plan.json')['sealed']['inputs_relative_to_lab'].items():
        if name.startswith('inputs/'):
            confirm(LAB / name, want)
    rows = {}
    for name, item in ext['files'].items():
        confirm(H / name, item['sha256'])
        rows[name] = sum(1 for _ in lines(H / name))
        check(rows[name] == item['rows'], name)
    for name, field in [('Trades.csv', 'continuous_trade_rows'), ('Daily.csv', 'continuous_daily')]:
        rows[name] = sum(1 for _ in lines(BTC / 'common_clock' / name))
        check(rows[name] == b[field], field)
    return dict(files=len(seen), manifests={str(k.relative_to(LAB).as_posix()): v for k,v in PINS.items()},
                released_rows=rows)


def bitcoin(case, rule):
    """Derive each trade from exact rational OHLC and preceding completed closes."""
    bp, fee = CASES[case]
    path = BTC / 'common_clock'
    active = rule == 'sma'
    def select(name):
        return [r for r in lines(path / name) if (r['case'],r['rule']) == (case,rule)]
    days, trades = select('Daily.csv'), select('Trades.csv')
    check(len(days) == 1065, 'daily series')
    prices = list(lines(V / 'Prices.csv'))
    check(len(prices) == 1126, 'daily input')
    running = [0]
    basis = None
    cash, n, small, total_paid, recovered = START, 0, 0, 0, 0
    def cross(j):
        return 5*(running[j]-running[j-20]) - 2*(running[j]-running[j-50])
    def after(p, q):
        return int(SIZE * q / p * Fraction(10000-bp, 10000)**2)
    for i, bar in enumerate(prices):
        day = date(2023,11,1) + timedelta(days=i)
        verify(bar, date=day)
        o, high, low, close = (Fraction(bar[k]) for k in ['open','high','low','close'])
        check(0 < low <= min(o,close) <= max(o,close) <= high, day)
        if i >= 61:
            before, now = (cross(i-1),cross(i)) if active else (0,0)
            signal = 'up' if before <= 0 < now else 'down' if before >= 0 > now else 'flat'
            carried = basis is not None
            buy = not carried and (signal == 'up' if active else i == 61)
            if buy:
                check(SIZE+2*fee <= min(cash//10,820000), 'BTC unfunded')
                basis, opened = o, day
            reason, phase = 'none', 'none'
            if basis is not None:
                limit = basis * Fraction(85,100)
                if active and carried and o <= limit:
                    reason, phase, q = 'gap' if o < limit else 'stop', 'open', o
                elif active and carried and signal == 'down':
                    reason, phase, q = 'cross', 'open', o
                elif active and low <= limit:
                    reason, phase, q = 'stop', 'day', limit
                elif i == len(prices)-1:
                    reason, phase, q = 'end', 'close', close
            if reason != 'none':
                t = trades[n]
                check(Fraction(t['entry_price']) == basis and Fraction(t['exit_price']) == q, day)
                gross, net_rate = int(SIZE*q/basis), after(basis,q)
                net = net_rate-SIZE-2*fee
                verify(t, entry_date=opened, exit_date=day, reason=reason, exit_phase=phase,
                       balance_before=cash, balance_after=cash+net, gross_sale=gross, net=net,
                       fixed_both=2*fee, after_rate=net_rate, reserved=SIZE+2*fee,
                       permitted=min(cash//10,820000), below_min_buy=1, below_min_sale=int(gross<REF))
                n += 1
                small += gross < REF
                total_paid += SIZE+fee
                recovered += net_rate-fee
                cash += net
                basis = None
            held = basis is not None
            equity = cash + (after(basis,close)-SIZE-2*fee if held else 0)
            verify(days[i-61], date=day, signal=signal, entry=int(buy), exit=reason, exit_phase=phase,
                   equity=equity, settled=cash, held_at_close=int(held), denied=0,
                   free_cash=cash-(SIZE+2*fee)*held)
        running.append(running[-1]+close)
    check(n == len(trades) and basis is None and cash-START == recovered-total_paid, 'BTC end')
    summary, = [r for r in load(path / 'Summary.json')['windows'] if (r['case'],r['rule']) == (case,rule)]
    check((summary['closed'],summary['ending'],summary['missing_exits']) == (n,cash,0), 'BTC summary')
    return dict(days=len(days), sales=n, paid=total_paid, received=recovered, final=cash,
                missing_exits=0, below_5_buy=n, below_5_gross_sale=small)


def ticket(cash, fee):
    ceiling = min(cash//10,820000) - 2*fee
    return next((s for s in range(SIZE,419999,-10000) if s <= ceiling),0)


def price(stake, ratio, case):
    bp, fee = CASES[case]
    received = math.floor(stake*((10000-bp)/10000)**2*ratio) - fee
    return received, received-stake-fee


def market(group, omit):
    meta = load(LAB / f'inputs/{group}.json')
    n = meta['hours']
    data = (LAB / f'inputs/{group}.bin').read_bytes()
    check(len(data) == len(meta['symbols'])*n*56, 'packed bar count')
    tape = {s: list(struct.iter_unpack('<7d',data[j*n*56:(j+1)*n*56]))
            for j,s in enumerate(meta['symbols']) if s != omit}
    first = datetime(2024,8,1,tzinfo=UTC) if group == 'majors' else datetime(2025,1,1,tzinfo=UTC)
    start = (int(first.timestamp())-meta['start'])//3600
    def utc(i):
        return meta['start']+i*3600
    leaders = {}
    for i in range(start,n,6):
        scores, covered = [], 0
        for s, rows in tape.items():
            if any(q[3]<=0 for q in rows[i-168:i]) or any(
                sum(q[4] for q in block)<=0 for block in (rows[i-6:i],rows[i-30:i-6])):
                continue
            covered += 1
            end = rows[i-1][3]
            week, recent = end/rows[i-168][3]-1, end/rows[i-73][3]-1
            if min(week,recent)>0:
                scores.append((-(week+recent/2),s))
        leaders[i] = (min(scores)[1] if scores and covered >= 4 else '',covered)
    return start, n, utc, tape, leaders


def holding(tape, sym, entry, n, utc, stake, case, prior):
    opens = [r[0] for r in tape[sym][entry:]]
    missing = [utc(i) for i,o in enumerate(opens,entry) if o<=0]
    check(min(opens[0],opens[-1])>0, 'passive endpoints')
    _, endpoint = price(stake,opens[-1]/opens[0],case)
    net = None if missing else endpoint
    if prior is not None:
        verify(prior, symbol=sym, entry=utc(entry), exit=utc(n-1), stake=stake,
               missing_hours=len(missing), first_gap=missing[0] if missing else '',
               net='' if missing else net, endpoint_net=endpoint)
    return dict(source='released' if prior else 'derived from hourly opens', symbol=sym,
                entry=utc(entry), exit=utc(n-1), stake=stake, hours=len(opens),
                entry_open=opens[0], exit_open=opens[-1], missing_hours=len(missing),
                first_gap=missing[0] if missing else None, net=net, final=None if missing else START+net,
                below_5_buy=stake<REF, below_5_gross_sale=None if missing else stake*opens[-1]/opens[0]<REF)


def basket(group, omit, case, source):
    start, n, utc, tape, leaders = source
    def chosen(name):
        return [r for r in lines(H/name) if (r['window'],r['group'],r['scenario'],r.get('rule','renew'),
                r.get('omitted','')) == ('full',group,case,'renew',omit)]
    trades, votes = chosen('trades.csv'), chosen('renewals.csv')
    summary, = chosen('cases.csv')
    fee = CASES[case][1]
    cash, last, peak = START, -1, START
    count = Counter()
    sizes = Counter()
    for i,(sym,covered) in leaders.items():
        if not sym or i<=last or i+97>=n:
            continue
        e = i+1
        p = tape[sym][e][0]
        stake = ticket(cash,fee)
        check(stake>0 and p>0 and stake+2*fee <= min(cash//10,820000), 'unavailable entry')
        t = trades[count['sales']]
        verify(t, decision=utc(i), entry=utc(e), symbol=sym, stake=stake, paid=stake+fee)
        if not count['sales']:
            first = sym,e,stake
        sizes[stake] += 1
        end = e+96
        k, renew = e, 0
        while True:
            row = tape[sym][k]
            check(row[0]>0 and row[2]>0, ('missing holding price',sym,utc(k)))
            if k == end-1:
                leader, obs = leaders[k]
                approve = leader == sym and end+96<n
                vote = votes[count['votes']]
                verify(vote, entry=utc(e), symbol=sym, stake=stake, decision=utc(k), latest_bar=utc(k-1),
                       due=utc(end), leader=leader, observed=obs, approved=int(approve), cash=cash-stake-fee)
                count['votes'] += 1
            if k == end:
                verify(vote, effective=int(approve))
                if not approve:
                    reason, ratio = 'time', row[0]/p
                    break
                end += 96
                renew += 1
            if row[2] <= p*.85:
                if k == end-1:
                    verify(vote,effective=0)
                reason, ratio = 'stop', min(.85,row[0]/p)
                break
            k += 1
        received, net = price(stake,ratio,case)
        raw = math.floor(stake*ratio)-stake
        cash += net
        peak = max(peak,cash)
        verify(t, exit=utc(k), reason=reason, extensions=renew, duration=k-e,
               received=received, net=net, raw=raw, friction=raw-net, cash=cash)
        check(round(ratio,12) == float(t['ratio']), 'ratio display')
        count.update(sales=1, paid=stake+fee, received=received, extensions=renew,
                     below_5_buy=int(stake<REF), below_5_gross_sale=int(stake*ratio<REF),
                     rounded_ratio_net_differences=int(net != price(stake,float(t['ratio']),case)[1]),
                     stops=int(reason=='stop'))
        count['draw'] = max(count['draw'],peak-cash)
        last = k
    check(count['sales']==len(trades) and count['votes']==len(votes), 'missing rows')
    check(cash-START == count['received']-count['paid'], 'settlement')
    verify(summary, cash=cash, net=cash-START, unpriced_at='', open_entry='', reviews=len(leaders),
           sales=len(trades), renewal_reviews=len(votes), missing_histories=sum(len(tape)-v[1] for v in leaders.values()),
           extensions=count['extensions'], stops=count['stops'], paid=count['paid'], received=count['received'],
           draw=count['draw'], missed_entry=0, too_small=0)
    prior = {r['reference']:r for r in chosen('passive.csv')}
    check(len(prior)==(0 if omit else 2), 'passive count')
    sym,e,stake = first
    controls = {'first':holding(tape,sym,e,n,utc,stake,case,prior.get('first'))}
    if not omit:
        sol = 'SOLUSDT' if group=='majors' else 'SOLUSDC'
        controls['sol'] = holding(tape,sol,start+1,n,utc,SIZE,case,prior['sol'])
    return dict(**count, final=cash, ticket_counts=dict(sizes), missing_exits=0,
                reviews=len(leaders), missing_histories=int(summary['missing_histories']), passive=controls)


def main():
    check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'Python 3.12 -B')
    receipt = dict(study='PIP-171 source records only', day_utc='2026-12-28',
                   units='microdollars and UTC epoch seconds', python=sys.version.split()[0],
                   scope=digest(HERE/'Scope.md'), checker=digest(Path(__file__)), sources=seals())
    for bp,fee in CASES.values():
        for stake in (420000,620000):
            boundary = (stake+2*fee)*10
            check(ticket(boundary,fee)==stake and ticket(boundary-1,fee)<stake, 'boundary')
    receipt['BTC'] = {case:{rule:bitcoin(case,rule) for rule in ('sma','hold')} for case in CASES}
    for group,omit in [('majors',''),('majors','ZECUSDT'),('solana','')]:
        source = market(group,omit)
        receipt[group+('_no_ZEC' if omit else '')] = {case:basket(group,omit,case,source) for case in CASES}
    blob = (json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode()
    dest = HERE/'Receipt.json'
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(blob)
    check(dest.read_bytes()==blob, 'saved audit differs')
    print('Verified',digest(dest))


if __name__ == '__main__':
    main()
