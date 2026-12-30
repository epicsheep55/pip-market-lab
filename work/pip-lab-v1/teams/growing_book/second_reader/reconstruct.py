"""Independent fixed-calendar rotation, one account and one position at a time."""
from collections import Counter
from pathlib import Path
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source import (HERE, PROTOCOL, LEDGERS, HOUR, CASH, ROLES, PERIODS, GROUPS, runtime,
                    check, digest, pinned, recover, seal, start, ym)

FROZEN = 'e8548e1e84a382c024571dd185978025eec28f07e956b308b1f4bde34ef526c0'
COVERAGE = 'd5158b30f1cdb761d2b6777c26f77239483fb3690de8cbc686e5ee57c15b93fa'
METHODS = ('Monthly', 'Role11', 'Matched11')
STAKES = ('Growth', 'Flat')


def calendar_months(left, right):
    labels = sorted(set(ym(t) for t in range(left, right, HOUR*24)))
    check(len(labels)==6 and start(labels[0]) == left)
    return labels


def select(records, group, phase, months):
    result = {}
    for j, month in enumerate(months):
        epoch = start(month)
        prior = ym(epoch-1)
        source = phase if j else PERIODS[PERIODS.index(phase)-1]
        scores = {}
        candidates = []
        for role in ROLES:
            history = records[group, source, role]
            closed, cancelled, unknown, pending, late_hour = [], [], [], [], []
            for event in history.values():
                if event['decision'] >= epoch:
                    continue
                stamp = event['final']
                if stamp + HOUR >= epoch:
                    pending.append(event['decision'])
                    if stamp + HOUR == epoch:
                        late_hour.append(event['decision'])
                    continue
                if event['event'] == 'unpriced':
                    unknown.append(stamp)
                elif ym(stamp) == prior:
                    if event['event'] == 'no_entry':
                        cancelled.append(stamp)
                    else:
                        closed.append(event)
            net = sum(x['original_net'] for x in closed)
            count = len(closed)
            check(len(unknown) <= 1)
            scores[role] = dict(count=count, net=net, excluded=bool(unknown), gaps=unknown,
                                latest=max((x['final'] for x in closed), default=None),
                                first=min((x['final'] for x in closed), default=None),
                                from_earlier=sum(ym(x['decision']) != prior for x in closed),
                                pending=pending, boundary=late_hour, canceled=cancelled,
                                settlements=[x['decision'] for x in closed])
            if not unknown and net > 0:
                candidates.append((net, -role))
        chosen = -max(candidates)[1] if candidates else None
        result[month] = dict(prior=prior, source=source, monthly=chosen, scores=scores)
    return result


def roles_for(scores, method):
    if method == 'Role11':
        return {m: 11 for m in scores}
    if method == 'Monthly':
        return {m: r['monthly'] for m, r in scores.items()}
    return {m: 11 if r['monthly'] else None for m, r in scores.items()}


def turnover(active):
    path = list(active.values())
    different = [(l, r) for l,r in zip(path,path[1:]) if l != r]
    return dict(changes=len(different), active=sum(bool(l and r) for l,r in different),
                off=sum(r is None for l, r in different), on=sum(l is None for l, r in different))


def cashflow(amount, rate, ratio, fee):
    # Same binary64 operation order as the archived accounting.
    value = math.floor(amount*((10000-rate)/10000)**2 * ratio)
    gross = math.floor(amount*ratio) - amount
    booked = value-amount-2*fee
    return dict(credit=value, gross=gross, net=booked, fees=gross-booked)


def size(kind, settled):
    return 620000 if kind == 'Flat' else ((settled*62)//8_000_000)*10_000


def schedule(records, group, phase, active, end):
    calendar, censored = [], {}
    for month, role in active.items():
        if role is None:
            continue
        events = records[group, phase, role]
        for row in events.values():
            if ym(row['decision']) == month:
                calendar.append(row)
            if row['event'] == 'unpriced' and row['final'] < end and ym(row['final']) <= month:
                censored[month] = dict(role=role, decision=row['decision'], gap=row['final'])
    check(len(calendar) == len({row['decision'] for row in calendar}))
    return sorted(calendar, key=lambda r: r['decision']), censored


def replay(calendar, active, kind, case, last):
    name, rate, fee = case
    rows = []
    completed, open_row = [], None
    settled, peak, draw = CASH, CASH, 0
    prior = None
    for e in calendar:
        d = e['decision']
        # Advance settlements only once the previous exit hour is strictly before d.
        if prior and prior['final'] < d:
            if prior['action'] == 'gap':
                open_row = prior
            else:
                settled += prior['net']
                peak = max(peak, settled)
                draw = max(draw, peak-settled)
                check(prior['ending'] == settled)
                completed.append(prior)
            prior = None
        row = dict(e, step=len(rows)+1, equity_before=settled)
        if open_row:
            row['action'] = 'halted'
        elif prior:
            row['action'] = 'overlap'
        else:
            requested = size(kind, settled)
            row.update(requested=requested, cap=settled//10)
            if requested < 420000:
                row['action'] = 'under_minimum'
            elif requested+2*fee > min(settled//10, settled):
                row['action'] = 'unaffordable'
            elif e['event'] == 'no_entry':
                row['action'] = 'canceled'
            else:
                row.update(after_buy=settled-requested-fee, free=settled-requested-2*fee,
                           ticket=requested, hour_bins=(e['final']-e['entry'])//HOUR+1)
                if e['event'] == 'unpriced':
                    row['action'] = 'gap'
                else:
                    row.update(cashflow(requested, rate, e['ratio'], fee))
                    row.update(action='closed', ending=settled+row['net'])
                    check(row['free'] + row['credit'] == row['ending'])
                prior = row
        rows.append(row)
    if prior:
        check(prior['final'] < last)
        if prior['action'] == 'gap':
            open_row = prior
        else:
            settled += prior['net']
            peak = max(peak, settled)
            draw = max(draw, peak-settled)
            completed.append(prior)
    check(sum(r['net'] for r in completed) == settled-CASH)
    check(len(completed) == sum(r['action'] == 'closed' for r in rows))
    return rows, settled, open_row, peak, draw


def summarize(active, calendar, kind, case, last, censored):
    rows, balance, missing, peak, draw = replay(calendar, active, kind, case, last)
    bought = [r for r in rows if r['action'] in ('closed', 'gap')]
    sales = [r for r in bought if r['action']=='closed']
    # A skipped paper halt can censor a future active month, even with no held position.
    required = [t for t in range(start(min(active)),last,6*HOUR)
                if ym(t) in censored and censored[ym(t)]['gap']+HOUR < t
                and not any(r['decision'] <= t <= r['final'] for r in bought)]
    absent = min(required) if required and not missing else None
    if absent:
        check(all(r['decision'] < absent for r in rows))
    pending = ym(missing['final']) if missing else ym(absent) if absent else None
    mstats = {}
    returns, holdings = Counter(), Counter()
    for r in sales:
        returns[ym(r['final'])] += r['net']
        holdings[r['symbol']] += r['net']
    activity = Counter(r['action'] for r in rows)
    bins = Counter()
    for r in bought:
        for t in range(r['entry'], r['final']+int(r['action']=='closed')*HOUR, HOUR):
            bins[ym(t)] += 1
    for label, role in active.items():
        support = [r for r in rows if ym(r['decision']) == label]
        openings = [r for r in bought if ym(r['entry']) == label]
        liquidated = [r for r in sales if ym(r['final']) == label]
        carried = [r for r in bought if ym(r['entry']) < label <= ym(r['final'])]
        forward = [r for r in bought if ym(r['entry']) <= label < ym(r['final'])]
        mstats[label] = dict(role=role, decisions=len(support), buys=len(openings),
                             sales=len(liquidated), booked=returns[label], exposed_hours=bins[label],
                             net=None if pending and pending <= label else returns[label],
                             held_into=len(carried), held_past=len(forward),
                             interrupted=label in censored)
    known = [v['net'] for v in mstats.values() if v['net'] is not None]
    pnl = balance-CASH
    check(pnl == sum(holdings.values()) == sum(returns.values()))
    funds = missing['after_buy'] if missing else balance
    reserve = case[2] if missing else 0
    sizes = [r['ticket'] for r in bought]
    check(CASH + sum(r['credit'] for r in sales) - sum(r['ticket']+case[2] for r in bought)
          - case[2]*len(sales) == funds)
    switches = turnover(active)
    a = dict(sales=len(sales), wins=sum(r['net']>0 for r in sales), purchases=len(bought),
             final=None if pending else balance, net=None if pending else pnl,
             gross=sum(r['gross'] for r in sales), fees=sum(r['fees'] for r in sales),
             booked=pnl, closed_credits=sum(r['credit'] for r in sales),
             available=funds, reserve=reserve, free=funds-reserve,
             missing=int(bool(missing)), source_only=absent, unknown_from=pending,
             lost_source_reviews=len(required), peak=peak, draw=draw,
             without_best=None if pending else pnl-max([0]+[r['net'] for r in sales]),
             without_asset=None if pending else pnl-max([0]+list(holdings.values())),
             without_month=None if pending else pnl-max([0]+list(returns.values())),
             per_asset=holdings, per_month=dict(returns), exposure_months=mstats,
             winning_months=sum(v>0 for v in known), losing_months=sum(v<0 for v in known),
             flat_months=known.count(0), unknown_months=len(active)-len(known),
             switches=switches['changes'], direct_switches=switches['active'],
             to_cash=switches['off'], from_cash=switches['on'],
             exposed_hours=sum(bins.values()), unpriced=missing, censored=censored,
             schedule=len(rows), decisions=activity, stake_min=min(sizes,default=None),
             stake_max=max(sizes,default=None), cross_month=sum(ym(r['entry'])!=ym(r['final']) for r in bought),
             no_buys=sum(not x['buys'] for x in mstats.values()), no_sales=sum(not x['sales'] for x in mstats.values()),
             switch_attribution='scheduled' if missing or censored else 'complete',
             suppressed_grid=0 if not missing else sum(t>missing['final'] for t in range(start(min(active)),last,6*HOUR)))
    check(sum(bins.values()) == sum(r['hour_bins'] for r in bought) - int(bool(missing)))
    return dict(summary=a, opportunities=rows)


def common_size(pair):
    g, f = pair['Growth'], pair['Flat']
    if any(x['summary']['net'] is None for x in (g,f)):
        return None
    def index(data):
        result = {(r['symbol'],r['decision'],r['entry'],r['final'],r['event']): r
                  for r in data['opportunities'] if r['action']=='closed'}
        check(len(result) == data['summary']['sales'])
        return result
    large, fixed = map(index, (g,f))
    same = large.keys() & fixed.keys()
    only_g = large.keys() - fixed.keys()
    only_f = fixed.keys() - large.keys()
    common = sum(large[k]['net'] - fixed[k]['net'] for k in same)
    growth_only = sum(large[k]['net'] for k in only_g)
    fixed_only = sum(fixed[k]['net'] for k in only_f)
    delta = g['summary']['net'] - f['summary']['net']
    check(common + growth_only - fixed_only == delta)
    return dict(total=delta, shared=len(same), size_effect=common,
                moved=growth_only-fixed_only, growth_only=len(only_g), flat_only=len(only_f),
                growth_only_net=growth_only, flat_only_net=fixed_only)


def outcome(block, phase, case, sol):
    n = lambda calendar, amount: block[calendar][amount]['summary']['net']
    mg, mf, matched, base = n('Monthly','Growth'), n('Monthly','Flat'), n('Matched11','Flat'), n('Role11','Flat')
    arithmetic = None
    if None not in (mg, mf, matched, base):
        arithmetic = dict(total=mg-base, sizing=mg-mf, roles=mf-matched, timing=matched-base)
        check(arithmetic['sizing'] + arithmetic['roles'] + arithmetic['timing'] == arithmetic['total'])
    differences = {}
    checks = {'Cash': 0, 'SOL': sol, 'Flat': mf,
              'Matched11': n('Matched11','Growth'), 'Role11': n('Role11','Growth')}
    for key, value in checks.items():
        differences[key] = None if mg is None or value is None else mg-value
    s = block['Monthly']['Growth']['summary']
    fails = [key for key, diff in differences.items() if diff is not None and diff <= 0]
    unavailable = [key for key, diff in differences.items() if diff is None]
    for k in ('without_best','without_asset'):
        if s[k] is None:
            unavailable.append(k)
        elif s[k] <= 0:
            fails.append(k)
    if phase=='later' and s['sales'] < 100 and case!='lower':
        fails.append('sales')
    return dict(sizing={key: common_size(pair) for key,pair in block.items()},
                against_flat11=arithmetic, differences=differences, failed=fails, unavailable=unavailable,
                decision_case=case!='lower', passes=not (fails or unavailable))


def independent():
    runtime()
    pinned(HERE.parent/'Plan.md', FROZEN)
    pinned(HERE.parent/'Coverage.md', COVERAGE)
    rules, prices, records, count = recover()
    data = dict(plan=FROZEN, coverage=COVERAGE, sources=[PROTOCOL,LEDGERS], checked=count,
                files={p: digest((HERE/p).read_bytes()) for p in
                       ('Scope.md','source.py','reconstruct.py','before_clarification/reconstruct.txt')})
    qualified = True
    for group in GROUPS:
        data[group] = {}
        sol = next(s for s in prices[group] if s.startswith('SOLUS'))
        for i,phase in enumerate(PERIODS[1:],1):
            a,b = map(start, rules['periods'][group][i:i+2])
            months = calendar_months(a,b)
            selection = select(records,group,phase,months)
            target = dict(choices=selection, first=a, exclusive=b)
            for case in rules['scenarios']:
                name, bp, fee = case
                opened, closed = prices[group][sol][a+HOUR], prices[group][sol][b-HOUR]
                passive = cashflow(620000,bp,closed[0]/opened[0],fee) if opened and closed else None
                trial = {}
                for policy in METHODS:
                    active = roles_for(selection, policy)
                    times, truncated = schedule(records,group,phase,active,b)
                    trial[policy] = {s: summarize(active,times,s,case,b,truncated) for s in STAKES}
                verdict = outcome(trial,phase,name,passive['net'] if passive else None)
                if name != 'lower':
                    qualified &= verdict['passes']
                target[name] = dict(scenarios=trial, sol=passive, cash=CASH, attribution=verdict)
                stats = trial['Monthly']['Growth']['summary']
                print(group, phase, name, stats['sales'], stats['final'], stats['stake_min'], stats['stake_max'])
            data[group][phase] = target
    data['qualified'] = qualified
    return data


if __name__ == '__main__':
    print('Reconstruction', seal('Reconstruction.json', independent()))
