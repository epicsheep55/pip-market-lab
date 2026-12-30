"""Match published evidence to independently sealed PIP-172 results, after both replays."""
import csv
import json
import statistics
from collections import Counter
from datetime import UTC, datetime
from replicate import HERE, as_json, frozen, observations, panel, sha, audited_files

LEAD = HERE.parent
checks = Counter()
max_error = Counter()
errors = []
reason = {'too_few':'thin','locked':'cooldown','no_candidate':'no_pair'}
status = {'too_poor':'unaffordable','due':'timed','unresolved':'missing_exit'}


def utc(s):
    return datetime.fromtimestamp(int(s),UTC).strftime('%Y-%m-%dT%H:%MZ') if s else ''


def tested(kind, key, field, got, expected):
    checks[kind] += 1
    if isinstance(expected,float):
        difference = abs(float(got)-expected)
        max_error[field] = max(difference,max_error[field])
        if difference <= 1e-12:
            return
    if got != expected:
        errors.append(dict(kind=kind,key=key,field=field,lead=got,replica=expected))


def equal_set(kind, key, actual, expected):
    tested(kind,key,'fields',sorted(actual),sorted(expected))
    for k,v in expected.items():
        tested(kind,key,k,actual.get(k),v)


def read(place, name):
    return list(csv.DictReader((place/name).read_text(encoding='ascii').splitlines()))


def add_details(record, tape):
    data = observations(tape,int(record['decision'])//3600)
    factors = {s:series[0]/series[1] for s,series in data.items()}
    n = 0
    for s,v in data.items():
        if v[0]<=v[7] or v[0]>=v[1]:
            continue
        correlations = []
        for peer,w in data.items():
            if peer==s:
                continue
            try:
                corr = statistics.correlation([v[j]/v[j+1]-1 for j in range(1,29)],
                                              [w[j]/w[j+1]-1 for j in range(1,29)])
            except statistics.StatisticsError:
                continue
            if corr>0:
                correlations.append((-corr, peer))
        if correlations and int(620_000*(factors[min(correlations)[1]]/factors[s])*0.995**2) > 632_400:
            n += 1
    return dict(candidates=str(n),laggard_daily=factors[record['laggard']],peer_daily=factors[record['peer']])


def day(record, tape):
    output = dict(group=record['group'],window=record['period'],review=utc(record['decision']),
                  eligible=record['eligible'],weekly_up=record['weekly'],state=reason.get(record['reason'],record['reason']),
                  laggard=record['laggard'], peer=record['peer'],worst=record['worst'],
                  correlation='',catchup='',laggard_daily='',peer_daily='',alternative='',candidates='')
    if record['reason']=='signal':
        output.update(correlation=float(record['corr']),catchup=float(record['catchup']),
                      alternative=str(record['worst']!=record['laggard']),**add_details(record,tape))
    return output


def sell_fields(r):
    t = int(r['exit'])//3600
    return dict(recovered=int(r['credited']),gross=int(r['gross']),net=int(r['net']),friction=int(r['friction']),
                sold=utc(r['exit']),sale=r['sell_price'],hours=t-int(r['entry'])//3600,sale_hour=t)


def order(r):
    output = dict(group=r['group'],window=r['period'],cost=r['cost'],arm=r['side'],review=utc(r['decision']),
                  symbol=r['symbol'],entry=utc(r['entry']),buy=r['buy_price'],paid=r['paid'],due=utc(r['due']),
                  status=status.get(r['status'],r['status']),cash_left=r['cash_after'])
    if r['exit']:
        output.update({k:str(v) for k,v in sell_fields(r).items()})
    else:
        output.update(dict(recovered='',gross='',net='',friction='',sold='',sale='',hours='',sale_hour=''))
    return output


def passive(r):
    left = 8_000_000 - int(r['paid']) + int(r['credited'] or 0)
    obj = dict(symbol=r['symbol'],entry=utc(r['entry']),due=utc(r['due']),buy=r['buy_price'],
               paid=int(r['paid']),status=status.get(r['status'],r['status']),cash_left=left,final=left if r['exit'] else None)
    if r['exit']:
        obj.update(sell_fields(r))
    else:
        obj.update(missing=utc(r['missing']),gap_on_sale=r['missing']==r['due'])
    return obj


def aggregate(tab, overall):
    high = max([0,*tab.values()])
    return dict(key=next((k for k,v in tab.items() if v==high),None) if high else None,
                value=high, remaining=overall-high)


def active(summary, events):
    states = Counter(status.get(r['status'],r['status']) for r in events)
    asset, per_month, individual, count = Counter(), Counter(), {}, Counter()
    for r in events:
        if not r['exit']:
            continue
        asset[r['symbol']] += int(r['net'])
        count[r['symbol']] += 1
        per_month[utc(r['exit'])[:7]] += int(r['net'])
        individual[utc(r['entry'])] = int(r['net'])
    agg = int(summary['net'])
    return dict(best_asset=aggregate(asset,agg),best_month=aggregate(per_month,agg),best_trade=aggregate(individual,agg),
                by_asset=dict(asset),count_by_asset=dict(count),cash_left=int(summary['cash']),costs=int(summary['friction']),
                disjoint=int(summary['disjoint']),drawdown=int(summary['drawdown']),entries=len(individual),
                final=int(summary['terminal']),gross=int(summary['gross']),net_closed=agg,paid=int(summary['paid']),
                recovered=int(summary['credited']),sale100=None,sales=int(summary['closed']),signals=int(summary['signals']),
                states=dict(states),stops=int(summary['stops']),unique_symbols=int(summary['unique_assets']),wins=int(summary['winners']))


def scenario(m, days, events, cases, paired, holds):
    key = m['group'],m['window'],m['cost']
    def belongs(r):
        return (r['group'],r['period'],r.get('cost',m['cost']))==key
    calendar = list(filter(belongs,days))
    entries = list(filter(belongs,events))
    counters = {r['side']:r for r in cases if belongs(r)}
    [pairs] = [r for r in paired if belongs(r)]
    holds = {r['benchmark'].lower():passive(r) for r in holds if belongs(r)}
    for kind in holds:
        equal_set('passive',key+(kind,),m[kind],holds[kind])
    chosen = [r for r in calendar if r['reason']=='signal']
    timeline = dict(days=len(calendar),different_from_worst=int(pairs['different_from_worst']),
                    incomplete_histories=sum(7-int(r['eligible']) for r in calendar if r['eligible']),
                    states=dict(Counter(reason.get(r['reason'],r['reason']) for r in calendar)),
                    unique_pairs=len({(r['laggard'],r['peer']) for r in chosen}))
    equal_set('calendar',key,m['calendar'],timeline)
    sales, summaries = {}, {}
    for side in ['laggard','peer']:
        rows = [r for r in entries if r['side']==side]
        summaries[side] = active(counters[side],rows)
        equal_set('account',key+(side,),m[side],summaries[side])
        sales[side] = {r['decision']:r for r in rows if r['exit']}
    matched = [(r,sales['peer'][k]) for k,r in sales['laggard'].items() if k in sales['peer']]
    gains = [int(x['net'])-int(y['net']) for x,y in matched]
    ahead = sum(v>0 for v in gains)
    comparisons = dict(ahead_but_lost=sum(int(y['net'])<int(x['net'])<0 for x,y in matched),
                       diff_exit=sum(x['exit']!=y['exit'] for x,y in matched),gap=int(pairs['paired_delta']),
                       laggard_ahead=ahead,largest_improvement=max([0,*gains]),matched=len(matched),
                       not_both_priced=len(chosen)-len(matched),without_best=int(pairs['without_best_pair']))
    equal_set('paired',key,m['paired'],comparisons)
    x = summaries['laggard']
    tests = dict(complete=all(r['final'] is not None for r in [*holds.values(),*summaries.values()]),
                 matched=len(matched)==len(chosen),sales100=x['sales']>=100,cash=x['net_closed']>0,
                 paired_robust=comparisons['without_best']>0, peer=x['final']>summaries['peer']['final'],
                 without_asset=x['best_asset']['remaining']>0,without_month=x['best_month']['remaining']>0,
                 without_trade=x['best_trade']['remaining']>0)
    for k,v in holds.items():
        tests[k] = v['final'] is not None and x['final']>v['final']
    tested('decision',key,'failed',sorted(m['failed']),sorted(k for k,v in tests.items() if not v))


def compare():
    proof = json.loads((LEAD/'Receipt.json').read_bytes())
    source = (LEAD/'Seal.json').read_bytes()
    assert sha(source)==proof['seal']
    files = json.loads(source)
    for name,checksum in {**proof['output'],**files['files']}.items():
        assert sha((LEAD/name).read_bytes())==checksum
    fingerprints = audited_files()
    for filename,digest in files['sources'].items():
        assert digest==fingerprints[filename.split('/')[-1]]
    after = json.loads((HERE/'After.json').read_bytes())
    assert sha((HERE/'Before.json').read_bytes())==after['before']
    assert fingerprints==json.loads((HERE/'Before.json').read_bytes())['fingerprint']
    for file,record in after['files'].items():
        assert sha((HERE/file).read_bytes())==record['sha']
    days,events,cases,paired,holds = [read(HERE,f+'.csv') for f in ['midnights','events','accounts','paired','passive']]
    snapshots = json.loads((LEAD/'Results.json').read_bytes())
    assert len({(m['group'],m['window'],m['cost']) for m in snapshots})==len(snapshots)==len(paired)==16
    for m in snapshots:
        scenario(m,days,events,cases,paired,holds)
    prices = {s:panel(s)[0] for s in ['majors','solana']}
    for name,src,idx,build in [
            ('Orders.csv',events,('group','window','arm','cost','review'),order),
            ('Reviews.csv',days,('group','window','review'),lambda r:day(r,prices[r['group']]))]:
        def makekey(x):
            return tuple(x[k] for k in idx)
        truth = read(LEAD,name)
        source_index = {makekey(r):r for r in truth}
        expected = [build(r) for r in src]
        assert len(source_index)==len(truth)==len(src)==len({makekey(x) for x in expected})
        assert set(source_index)==set(map(makekey,expected))
        for reference in expected:
            equal_set(name,makekey(reference),source_index[makekey(reference)],reference)
    receipt = dict(checks=checks,errors=errors,worst_float_difference=max_error,float_tolerance=1e-12,
                   lead_receipt=sha((LEAD/'Receipt.json').read_bytes()),replica=sha((HERE/'After.json').read_bytes()),
                   comparator=sha((HERE/'compare.py').read_bytes()),n_days=len(days),n_events=len(events),
                   n_cases=len(cases),n_holds=len(holds),n_paired=len(paired))
    if errors:
        print(len(errors),json.dumps(errors[:10]))
        raise SystemExit(1)
    print(frozen('Comparison.json',as_json(receipt)))


if __name__ == '__main__':
    compare()
