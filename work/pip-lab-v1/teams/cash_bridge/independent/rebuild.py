"""Seal, then independently reproduce the frozen alternatives. Python 3.12 -B."""
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
import csv
import json
import sys
from arithmetic import (BILL, CALENDAR, METHODS, NAMES, POLICIES, SHOCKS, TARGETS,
                        replay, summarize, trade, windows)
from basket import (BRIDGE, D, HOME, LAB, PINNED, PRIOR, RATES, Z, digest, equal, table)

SEAL = HOME / 'Seal.json'
PRIOR_CHECKS = {
    'Months.csv': '8a861522f455fca40a9963bc19a9b88fb1c915347270c8b423c6e6f811343f6c',
    'Accounts.csv': 'c0b2755ae0426b03b4dddb73382b9d86aff01cfe410ed7e7d19dd1093624d268',
}


def save(name, obj):
    (HOME/name).write_text(json.dumps(obj, indent=2, default=str) + '\n', encoding='utf-8')


def seal(create=False):
    assert sys.version_info[:2] == (3,12) and __debug__
    files = [HOME/n for n in ('Method.md','Additional.md','basket.py','arithmetic.py','rebuild.py')]
    files += [BRIDGE/n for n in ('Plan.md','timing/Plan.md','partial/Plan.md')]
    files += [LAB/'multi_asset/Portfolio.md', LAB/'adaptive_panel/Plan.md', PRIOR/'Plan.md', PRIOR/'Seal.json']
    files += [LAB/n for n in PINNED] + [PRIOR/n for n in PRIOR_CHECKS]
    observed = {f.relative_to(LAB).as_posix():digest(f) for f in files}
    assert all(digest(PRIOR/n)==val for n,val in PRIOR_CHECKS.items())
    assert all(observed[n]==val for n,val in PINNED.items())
    assert digest(BRIDGE/'Plan.md')=='4b458585e58d50ec55a586dc47e32f3672514d5ddd9ccd7dcabd3e362d9e3fe1'
    if create:
        assert not SEAL.exists()
        save(SEAL.name, {'utc':datetime.now(timezone.utc).isoformat(), 'inputs':observed})
    else:
        assert json.loads(SEAL.read_text())['inputs']==observed


def rendered(v):
    return format(v,'.13f').rstrip('0').rstrip('.') if isinstance(v,D) else v


def write(name, rows):
    with (HOME/name).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(rows[0])
        for r in rows:
            assert tuple(r)==tuple(rows[0])
            writer.writerow([rendered(v) for v in r.values()])


def scenarios():
    for strategy in METHODS:
        for year in range(2017,2022):
            start = f'{year}-01'
            shocks = SHOCKS if year in (2017,2021) else SHOCKS[:1]
            incomes = (1000,2000,0) if year==2017 else (1000,2000)
            for pay in incomes:
                blocks = {}
                for cost, shock, policy in product(RATES, shocks if pay else shocks[:1], POLICIES):
                    key = (start,strategy,cost,pay,policy,shock,'none')
                    rows = replay(key)
                    if year==2017 and pay and (cost,shock,policy)==('standard','steady','original'):
                        blocks = windows(rows)
                    yield key, (), rows
                for omit, (dates,_) in blocks.items():
                    for cost,policy in product(RATES, ('original','bridge')):
                        key = (start,strategy,cost,pay,policy,'steady',omit)
                        yield key, dates, replay(key,dates)


def timing_scenarios():
    for strategy,year,cost in product(METHODS,(2017,2021),RATES):
        start = f'{year}-01'
        bills = 54 if year==2017 else 6
        for pay in ((1000,2000,0) if year==2017 else (1000,2000)):
            for early,refill in product([False,True],(4000,8000)):
                for length in ([0,1,2] if pay else [0]):
                    for m in (range(bills-length+1) if length else [0]):
                        key = (start,strategy,cost,pay,'bridge','steady','none')
                        skip = tuple(range(61+m,61+m+length))
                        rows = replay(key, missed=skip, early=early, target=D(refill))
                        case = (start,strategy,cost,pay,'opening' if early else 'month-end',refill,
                                length, m+1 if length else 0)
                        yield case, rows


def prior_rows():
    out = {}
    for r in table(PRIOR/'Months.csv'):
        if (r['mode']=='hybrid' and r['start'] in ('2017-01','2021-01') and r['strategy'] in METHODS
            and r['contribution'] in (('0','1000','2000') if r['start']=='2017-01' else ('1000','2000'))):
            key = r['start'],r['strategy'],r['cost'],int(r['contribution']),r['month']
            assert key not in out
            out[key] = r
    assert len(out)==4740
    return out


def check_prior(old, key, rows, err):
    direct = ('opening','closing','supplied','gain','earned','deposit','allocated','released','fees',
              'turnover','buys','sales','full_sales','drawdown','peak_principal_gap','n','release_day')
    fields = {k:k for k in direct} | {'income':'external_spent','gap':'gap_available'}
    for r in rows:
        prev = old.pop(key[:4] + (r['month'],))
        for ours,theirs in fields.items():
            if ours=='release_day' or ours in ('n','buys','sales','full_sales'):
                diff = int(str(r[ours]) != prev[theirs])
            else:
                diff = abs(r[ours]-D(prev[theirs]))
            if ours not in err or diff > err[ours]['max']:
                err[ours] = {'max':diff,'key':key[:4]+(r['month'],), 'ours':r[ours], 'theirs':prev[theirs]}


def main():
    accounts, trace, controls, err = [], [], prior_rows(), {}
    sample = set()
    month_count = before = orig_count = 0
    for key, dates, rows in scenarios():
        assert key not in sample
        sample.add(key)
        start,strategy,cost,pay,policy,shock,omit = key
        base = dict(zip(NAMES,key))
        summary = summarize(rows)
        accounts.append(base | dict(omit_start=dates[0] if dates else '',omit_end=dates[-1] if dates else '') | summary)
        month_count += len(rows)
        if omit=='none':
            if policy=='original':
                original = rows
            else:
                assert original[:58]==rows[:58]
                before += 58
            if (policy=='original' and strategy!='blend_no_spy' and start in ('2017-01','2021-01')
                and shock=='steady'):
                orig_count += 1
                check_prior(controls,key,rows,err)
            if start=='2017-01' and shock=='steady' and cost=='standard' and policy in ('bridge','original'):
                trace.extend(base | r for r in rows if r['n'] in (58,59,60,61,62,63,113,114))
    assert (len(accounts),month_count,len(controls),orig_count)==(1248,116928,0,50)
    audit = dict(accounts=len(accounts), months=month_count, prior_accounts=orig_count, prior_rows=4740,
                 prior_fields=4740*len(err), prior_errors=err, before_intervention=before,
                 unique_sessions=sum(len(d) for d in CALENDAR.values()), missing_prices=0,
                 direct_QQQ_months={s:sum('QQQ' in TARGETS[s,ym] for ym in CALENDAR) for s in METHODS},
                 blend_SPY_months=sum('SPY' in TARGETS['blend',ym] for ym in CALENDAR),
                 simulated_buys=sum(a['buys'] for a in accounts), simulated_sales=sum(a['sales'] for a in accounts),
                 simulated_closures=sum(a['full_sales'] for a in accounts), confirmed_orders=0)
    write('Rebuilt.csv', accounts)
    write('Switch.csv', trace)
    save('Rebuilt.json', audit)
    print('main',len(accounts),month_count,'prior',orig_count,4740,'check',trade.cache_info(),flush=True)
    assert all(d['max']<=D('.00001') for d in err.values()), err


if __name__=='__main__':
    if sys.argv[1:]==['seal']:
        seal(True)
    elif not sys.argv[1:]:
        seal()
        main()
    else:
        raise SystemExit('Use seal once before scores, then no argument.')
