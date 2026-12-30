"""PIP-45. Single-process replay of existing local hourly archives only."""
from collections import Counter
from contextlib import ExitStack
import csv
from datetime import UTC, datetime
import hashlib
import json
from math import floor
import mmap
from struct import Struct
import sys
from freeze import HERE, LAB, digest, require, sealed, stamp, verify

START, LIMIT = 8_000_000, 620_000
PERIODS = {'majors': ('2024-08', '2025-08', '2026-02', '2026-08'),
           'solana': ('2025-01', '2025-12', '2026-06', '2026-12')}
COSTS = {'standard': (20, 3100, 1.), 'stress': (50, 6200, 1.),
         'lower': (10, 310, 1.), 'sale15': (20, 3100, .9985)}
KEY = ('group', 'window', 'rule', 'scenario', 'omitted')
PRICE = Struct('<d')
ADJACENT = ('explore', 'validation', 'later')


def epoch(month):
    return int(datetime.fromisoformat(month + '-01').replace(tzinfo=UTC).timestamp())


def windows(group):
    ends = PERIODS[group]
    return {'full': (ends[0], ends[-1]), 'matched': ('2025-02', '2026-08'),
            **dict(zip(ADJACENT, zip(ends, ends[1:])))}


class History:
    def __init__(self, group):
        stem = LAB/'inputs'/group
        info = json.loads(stem.with_suffix('.json').read_bytes())
        self.group = group
        self.symbols, self.start, self.n = info['symbols'], info['start'], info['hours']
        require(self.symbols == sorted(self.symbols) and len(self.symbols) == 7, 'membership')
        with stem.with_suffix('.bin').open('rb') as f:
            self.buf = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        require(len(self.buf) == self.n*7*56, 'tape shape')
        self.reviews = {}
        with stem.with_suffix('.jsonl').open('rb') as f:
            for z, line in enumerate(f):
                i, _, features = json.loads(line)
                require(i == 168+6*z and i < self.n and len(features) == 7, 'feature chronology')
                observed = set()
                fixed = []
                for j, v in enumerate(features):
                    if v is None:
                        continue
                    observed.add(j)
                    d, w = v[3:5]
                    if w > 0 and d > 0:
                        fixed.append((-(w+.5*d), j))
                self.reviews[i] = (observed, tuple(j for _, j in sorted(fixed)))
        require(len(self.reviews) == len(range(168, self.n, 6)), 'review coverage')

    def price(self, j, i, field=0):
        return PRICE.unpack_from(self.buf, (j*self.n+i)*56+8*field)[0]

    def mark(self, hour):
        return self.start+hour*3600

    def index(self, month):
        return (epoch(month)-self.start)//3600


def ticket(cash, fee):
    stake = min(LIMIT, (min(820_000, cash//10)-2*fee)//10000*10000)
    return stake if stake >= 420_000 else 0


def proceeds(stake, ratio, case):
    bp, fee, haircut = case
    paid = stake + fee
    received = floor(stake*((10000-bp)/10000)**2*ratio*haircut)-fee
    raw = floor(stake*ratio)-stake
    return dict(paid=paid, received=received, raw=raw, net=received-paid,
                friction=raw-(received-paid))


def concentration(net, contributions, prefix):
    # Largest positive contribution only. If none, removal leaves complete net unchanged.
    amount, name = max([(v, k) for k, v in contributions.items() if v > 0],
                       default=(0, ''))
    pool = sum(max(0, v) for v in contributions.values())
    return {prefix+'_name': name, prefix+'_amount': amount, prefix+'_positive': pool,
            prefix+'_share_positive': round(amount/pool, 9) if pool else None,
            prefix+'_share_net': round(amount/net, 9) if net and net > 0 else None,
            'without_'+prefix: net-amount if net is not None else None}


def compare_archive(original, result, ledger):
    keys = ('decision','symbol','entry','exit','reason','stake','ratio','net','cash')
    require([[r[k] for k in keys] for r in ledger] == original['trades'], 'control trades')
    for a, b in [('sales','n'), ('net','net'), ('closed_net','closed_net'), ('draw','draw')]:
        require(result[a] == original[b], 'control '+a)
    if original['unresolved']:
        missing = original['unresolved']
        require((result['open_symbol'],result['open_entry'],result['unpriced_at'],result['open_stake'])
                == (missing['asset'],missing['entry'],missing['unknown'],missing['size']), 'control gap')
    else:
        require(result['unpriced_at'] is None, 'unexpected gap')


def above(value, other=0):
    return None if value is None or other is None else value > other


class Table:
    """Write new evidence once. A rerun hashes the regenerated stream in memory."""
    def __init__(self, name, stack):
        self.path = HERE/name
        self.output = None if self.path.exists() else stack.enter_context(self.path.open('xb'))
        self.hash = hashlib.sha256()
        self.writer = None
        self.rows = 0

    def write(self, line):
        blob = line.encode('ascii')
        self.hash.update(blob)
        if self.output:
            self.output.write(blob)
        return len(line)

    def add(self, row):
        if self.writer is None:
            self.writer = csv.DictWriter(self, fieldnames=tuple(row), lineterminator='\n')
            self.writer.writeheader()
        require(tuple(row) == self.writer.fieldnames, 'table layout')
        self.writer.writerow(row)
        self.rows += 1

    def receipt(self):
        value = self.hash.hexdigest()
        require(digest(self.path) == value, 'difference: '+self.path.name)
        return dict(rows=self.rows, sha256=value)


def replay(x, a, b, rule, case, omit=None):
    """Review first, then consume one hour. Prior positions have priority over new signals."""
    require(168 <= a < b <= x.n and a % 6 == b % 6 == 0, 'window bounds')
    require(rule in ('renew','fixed'), 'mode')
    cash = peak = START
    draw = 0
    pending = held = first = vote = None
    fee = case[1]
    ledger, reviews = [], []
    c = Counter()
    gap = dict(unpriced_at=None, open_entry=None, open_symbol='', open_stake=None, open_extensions=None)
    for i in range(a,b):
        if i % 6 == 0:
            c['reviews'] += 1
            observed, ranks = x.reviews[i]
            active = len(observed)-int(omit in observed)
            c['missing_histories'] += len(x.symbols)-int(omit is not None)-active
            leader = next((j for j in ranks if j != omit), None) if active >= 4 else None
            if held and rule == 'renew' and i+1 == due:
                start,j,size,p = held
                reason = ('quorum' if active < 4 else 'none' if leader is None
                          else 'changed' if leader != j else 'boundary' if due+96 >= b
                          else 'same')
                vote = dict(entry=x.mark(start),symbol=x.symbols[j],stake=size,
                            decision=x.mark(i),latest_bar=x.mark(i-1),due=x.mark(due),
                            leader=x.symbols[leader] if leader is not None else '',
                            observed=active,reason=reason,approved=int(reason == 'same'),
                            effective=0,disposition='pending',cash=cash)
                reviews.append(vote)
            if active < 4:
                c['no_quorum'] += 1
            elif leader is None:
                c['no_pick'] += 1
            elif held:
                c['busy'] += 1
            elif i+97 >= b:
                c['too_late'] += 1
            elif (size := ticket(cash,fee)) == 0:
                c['too_small'] += 1
            else:
                pending = (i+1,leader,size)
        if pending and i == pending[0]:
            start,j,size = pending
            pending = None
            p = x.price(j,i)
            if p <= 0:
                c['missed_entry'] += 1
            else:
                require(held is None and size+2*fee <= min(cash//10,820_000),'funding')
                cash -= size+fee
                held = (i,j,size,p)
                if first is None:
                    first = held
                due = i+96
                extensions = 0
                original_net = None
        if held is None:
            continue
        start,j,size,p = held
        q = x.price(j,i)
        if q <= 0:
            if vote:
                vote['disposition'] = 'missing_review_hour' if i < due else 'missing_due'
            gap = dict(unpriced_at=x.mark(i),open_entry=x.mark(start),open_symbol=x.symbols[j],
                       open_stake=size,open_extensions=extensions)
            break
        carried_now = False
        if i == due and rule == 'renew':
            require(vote and vote['due'] == x.mark(i) and vote['cash'] == cash, 'scheduled vote')
            if vote['approved']:
                vote['effective'] = 1
                vote['disposition'] = 'continued'
                carried_now = True
                if not extensions:
                    original_net = proceeds(size,q/p,case)['net']
                extensions += 1
                due += 96
            else:
                vote['disposition'] = 'sold'
            vote = None
        if i == due:
            ratio,reason = q/p,'time'
        elif x.price(j,i,2) <= .85*p:
            ratio,reason = min(.85,q/p),'stop'
            c['stops'] += 1
            c['worse_gaps'] += int(q < .85*p)
            if vote:
                vote['disposition'] = 'stop_before_due'
                vote = None
            if carried_now:
                reviews[-1]['disposition'] = 'stop_at_due'
        else:
            continue
        sale = proceeds(size,ratio,case)
        cash += sale['received']
        peak = max(cash,peak)
        draw = max(draw,peak-cash)
        ledger.append(dict(decision=x.mark(start-1),symbol=x.symbols[j],entry=x.mark(start),
                           exit=x.mark(i),reason=reason,stake=size,ratio=round(ratio,12),
                           **sale,cash=cash,duration=i-start,extensions=extensions,
                           original_net=original_net,
                           extension_delta=sale['net']-original_net if extensions else None))
        held = None
    require(not pending and bool(held) == (gap['unpriced_at'] is not None), 'terminal exposure')
    require(all(v['disposition'] != 'pending' for v in reviews), 'vote status')
    require(c['reviews'] == sum(c[k] for k in ('busy','no_quorum','no_pick','too_small','too_late',
        'missed_entry'))+len(ledger)+int(bool(held)), 'review accounting')
    closed = sum(t['net'] for t in ledger)
    net = None if held else closed
    require(cash == START+closed-(held[2]+fee if held else 0), 'cash')
    asset,month,event = Counter(),Counter(),{}
    disjoint,last = 0,-1
    for t in ledger:
        asset[t['symbol']] += t['net']
        month[datetime.fromtimestamp(t['exit'],UTC).strftime('%Y-%m')] += t['net']
        event[str(t['exit'])] = t['net']
        if t['decision']-168*3600 > last:
            disjoint += 1
            last = t['exit']
    extended = [t for t in ledger if t['extensions']]
    actual = sum(v['effective'] for v in reviews)
    require(actual == sum(t['extensions'] for t in extended)+(gap['open_extensions'] or 0),
            'extension count')
    stats = ('reviews','missing_histories','no_quorum','no_pick','busy','too_late','too_small',
             'missed_entry','stops','worse_gaps')
    result = dict(sales=len(ledger),wins=sum(t['net'] > 0 for t in ledger),symbols=len(asset),
                  disjoint=disjoint,net=net,closed_net=closed,cash=cash,draw=draw,**gap,
                  **{k:c[k] for k in stats},
                  **{k:sum(t[k] for t in ledger) for k in ('paid','received','raw','friction')},
                  renewal_reviews=len(reviews),approvals=sum(v['approved'] for v in reviews),
                  extensions=actual,extended_sales=len(extended),
                  extended_wins=sum(t['net'] > 0 for t in extended),
                  extended_better=sum(t['extension_delta'] > 0 for t in extended),
                  extension_delta=sum(t['extension_delta'] for t in extended) if not held else None,
                  max_extensions=max((t['extensions'] for t in ledger),default=0),
                  closed_hours=sum(t['duration'] for t in ledger),
                  max_hours=max((t['duration'] for t in ledger),default=0),
                  close_100=ledger[99]['exit'] if len(ledger)>=100 else None,
                  renewals_to_100=sum(t['extensions'] for t in ledger[:100]) if len(ledger)>=100 else None,
                  **concentration(net,event,'sale'),**concentration(net,asset,'asset'),
                  **concentration(net,month,'month'))
    require(result['raw']-result['friction'] == closed, 'price and fees')
    return result,ledger,reviews,first


def passive(x, start, end, j, size, case):
    p,q = x.price(j,start),x.price(j,end)
    missing = [i for i in range(start,end+1) if x.price(j,i) <= 0]
    baseline = proceeds(size,q/p,case)['net'] if min(p,q) > 0 else None
    return dict(symbol=x.symbols[j],entry=x.mark(start),exit=x.mark(end),stake=size,
                missing_hours=len(missing),first_gap=x.mark(missing[0]) if missing else None,
                net=baseline if not missing else None,endpoint_net=baseline)


def evaluate(group,window,paths,holds):
    fixed,cand = (paths[rule,'standard',''] for rule in ('fixed','renew'))
    f,n = fixed['net'],cand['net']
    complete = None not in (f,n)
    exclusions = [path['net'] for (rule,cost,omit),path in paths.items()
                  if rule=='renew' and cost=='standard' and omit]
    require(len(exclusions) == 7,'omissions')
    sol,first = (holds[k]['net'] for k in ('sol','first'))
    stress,haircut = (paths['renew',k,'']['net'] for k in ('stress','sale15'))
    worst = min(exclusions) if None not in exclusions else None
    checks = dict(any_extension=above(cand['extensions']),at_least_100=cand['sales']>=100,
                  fewer_sales=above(fixed['sales'],cand['sales']) if complete else None,
                  lower_friction=above(fixed['friction'],cand['friction']) if complete else None,
                  beat_cash=above(n),beat_fixed=above(n,f),beat_sol=above(n,sol),beat_first=above(n,first),
                  stress_positive=above(stress),sale15_positive=above(haircut),
                  drop_best_sale=above(cand['without_sale']),drop_best_month=above(cand['without_month']),
                  drop_best_asset=above(cand['without_asset']),exclusions_positive=above(worst))
    original = ('at_least_100','beat_cash','beat_sol','stress_positive','drop_best_sale')
    return dict(group=group,window=window,net=n,sales=cand['sales'],extensions=cand['extensions'],
                extended_sales=cand['extended_sales'],fixed_net=f,fixed_sales=fixed['sales'],
                hold_sol=sol,first_hold=first,stress_net=stress,sale15_net=haircut,
                net_difference=n-f if complete else None,
                gross_change=cand['raw']-fixed['raw'] if complete else None,
                friction_saved=fixed['friction']-cand['friction'] if complete else None,
                extension_delta=cand['extension_delta'],
                remainder=n-f-cand['extension_delta'] if complete else None,
                worst_exclusion=worst,positive_exclusions=sum(above(v) is True for v in exclusions),
                unpriced_exclusions=exclusions.count(None),**checks,
                failures='|'.join(k for k,v in checks.items() if v is False),
                undefined='|'.join(k for k,v in checks.items() if v is None),
                passes=all(checks.values()),
                original_gate=all(checks[k] for k in original) if window in ('validation','later') else None)


def fixed_rows(fp):
    return (r for r in csv.DictReader(fp) if r['rule'] == 'fixed' and not r['omitted'])


def match(prior,current,keys):
    require(prior is not None, 'control missing')
    for k in keys:
        value = '' if current[k] is None else str(current[k])
        require(prior[k] == value, 'PIP-41 fixed control '+k)


def main():
    require(sys.version_info[:2] == (3,12), 'Python 3.12')
    seal = sealed()
    began = stamp()
    books = json.loads((LAB/'run01/arm-10.json').read_bytes())['books']
    controls = {(group,r['phase'],r['scenario']):r for group,d in books.items() for r in d['outcomes']}
    counts = Counter()
    with ExitStack() as stack:
        prior = LAB/'teams/low_turnover'
        old_cases,old_trades = (fixed_rows(stack.enter_context((prior/name).open(newline='',encoding='ascii')))
                                 for name in ('cases.csv','trades.csv'))
        out = {name:Table(name+'.csv',stack) for name in ('cases','trades','renewals','passive','comparisons')}
        for group in PERIODS:
            x = History(group)
            try:
                for window,(start,end) in windows(group).items():
                    a,b = x.index(start),x.index(end)
                    paths,holds = {},{}
                    for scenario,case in COSTS.items():
                        for rule,omit in [('fixed',None),('renew',None)]+[('renew',j) for j in range(7)]:
                            omitted = '' if omit is None else x.symbols[omit]
                            key = dict(zip(KEY,(group,window,rule,scenario,omitted)))
                            result,ledger,votes,first = replay(x,a,b,rule,case,omit)
                            paths[rule,scenario,omitted] = result
                            row = dict(**key,start=start,end=end,**result)
                            if rule == 'fixed':
                                old = next(old_cases,None)
                                match(old,row,old.keys() & row.keys())
                                counts['fixed_paths'] += 1
                                if window in ADJACENT and scenario != 'sale15':
                                    compare_archive(controls[group,window,scenario],result,ledger)
                                    counts['round1_paths'] += 1
                                    counts['round1_rows'] += len(ledger)
                            if rule == 'renew' and omit is None:
                                sol = next(j for j,s in enumerate(x.symbols) if s.startswith('SOLUS'))
                                base = passive(x,a+1,b-1,sol,LIMIT,case)
                                ref = passive(x,first[0],b-1,first[1],first[2],case) if first else dict.fromkeys(base)
                                for label,record in (('sol',base),('first',ref)):
                                    out['passive'].add(dict(group=group,window=window,scenario=scenario,
                                                            reference=label,**record))
                                    if scenario == 'standard':
                                        holds[label] = record
                            out['cases'].add(row)
                            for sold in ledger:
                                trade = dict(**key,**sold)
                                if rule == 'fixed':
                                    old = next(old_trades,None)
                                    match(old,trade,old.keys())
                                    counts['fixed_rows'] += 1
                                out['trades'].add(trade)
                            for v in votes:
                                out['renewals'].add(dict(**key,**v))
                    out['comparisons'].add(evaluate(group,window,paths,holds))
            finally:
                x.buf.close()
        require(next(old_cases,None) is None and next(old_trades,None) is None,'extra controls')
    require(counts['round1_paths'] == len(controls) == 18 and counts['fixed_paths'] == 40,'control count')
    require(sealed() == seal, 'inputs changed')
    proof = dict(source_seal=seal,controls=dict(counts),files={t.path.name:t.receipt() for t in out.values()})
    verify('receipt.json',proof,create=True)
    print(began,stamp(),proof)


if __name__ == '__main__':
    main()


