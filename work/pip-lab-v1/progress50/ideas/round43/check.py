"""PIP-377. Read-only verification of sealed inputs, decisions, settlements and comparisons."""
from collections import Counter
from decimal import Decimal as D
from io import StringIO
from pathlib import Path
from datetime import timedelta
import csv
import re
import runpy
import sys

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
        and sys.flags.isolated and sys.flags.no_site):
    raise SystemExit('Use Python 3.12 -B -I -S')
HERE=Path(__file__).resolve().parent
check=runpy.run_path(str(HERE/'reconcile.py'))
read,sha,key,pack,grouped,SOURCE,CASES,stamp=[check[x] for x in ('read','sha','key','pack','grouped','SOURCE','CASES','stamp')]
SEAL='8d0ad37336e3dad80ca6a93e9b0de677ae20a9bc36eb1a67e2474c7fb27e0027'
OWNERS=['ideas','steady','dip','breadth','downside','recovery','retest','critic','expansion','residual']
PINS={
    'expansion/Turnover.csv':'850c554a5764490dff8694f3271164ba22512771c285e2f890770c7de32c92f9',
    'expansion/Extensions.csv':'bb6f1d5c87dbd72ef6ac4d2677d204b5bae0a2cfcd795b506156804a7dfcc076',
    'residual/Attribution.csv':'c3d43b51b4fd811a099b3f8ca17f127d9897d7557b3d60457895e29d9eec6d79',
    'residual/Groups.csv':'31db53465d84cd350708bbed49bda6e733ef8f5ba948fbeac700df826eed77e6',
    'residual/Checks.csv':'d77860f0793c2de24cf9db521cee6d28524d266ec5328cfd5eed67609b87081e',
}
H=timedelta(hours=1)


def tables(name,extra=None):
    records=read(HERE/name)
    index={(key(x),x[extra]) if extra else key(x):x for x in records}
    assert len(index)==len(records)
    return index


def verify_path(old,new,renewal,ext,cost,attrib,detail):
    common=set(old)&set(new)
    removed=old.keys()-new.keys()
    added=new.keys()-old.keys()
    delayed={d for d,v in renewal.items() if v['status']=='extended'}
    assert delayed==ext.keys() and len(delayed)==detail['delayed']==int(cost['new_deferred'])
    assert all(D(old[d]['debit'])==D(new[d]['debit']) and
               D(old[d]['units'])==D(new[d]['units']) for d in common)
    changed={d for d in common if new[d]['exit']!=old[d]['exit']}
    assert changed==common&delayed and all(D(new[d]['net'])==D(old[d]['net']) for d in common-changed)
    effects={'changed_delta':sum((D(new[d]['net'])-D(old[d]['net']) for d in changed),D(0)),
             'removed_delta':-sum((D(old[d]['net']) for d in removed),D(0)),
             'added_delta':sum((D(new[d]['net']) for d in added),D(0))}
    for k,n in effects.items():
        assert n==D(attrib[k])
    for k,rows in {'common':common,'changed':changed,'removed':removed,'added':added}.items():
        assert len(rows)==int(attrib[k])
    assert sum(effects.values())==D(attrib['total_delta'])==D(detail['delta'])==D(cost['net_change'])
    assert D(cost['gross_change'])+D(cost['cost_saving'])==D(detail['delta'])
    assert D(cost['cost_saving'])==D(detail['saved'])
    assert D(cost['debit_reduction'])==D(detail['daily_debit'])-D(detail['debit'])
    direct=0
    for d in removed:
        held,=[p for p in new if p<d<=new[p]['exit']]
        direct+=int(held in changed)
    assert direct==int(attrib['directly_displaced'])
    assert len(removed)-direct==int(attrib['indirectly_displaced'])
    for d in added:
        held,=[p for p in old if p<d<=old[p]['exit']]
        assert held in removed
    for source,prefix in ((old,'old_'),(new,'new_')):
        records=sorted(source)
        hours=sum((stamp(r['exit'])-stamp(r['entry']))//H for r in source.values())
        stops=sum(r['reason']=='stop' for r in source.values())
        assert hours==int(cost[prefix+'hours_low']) and hours+stops==int(cost[prefix+'hours_high'])
        first=sum(stamp(source[b]['entry'])==stamp(source[a]['exit'])+6*H and
                  source[a]['symbol']==source[b]['symbol'] and source[a]['reason']=='time'
                  for a,b in zip(records,records[1:]))
        stopped_first=sum(0<(stamp(b)-stamp(source[a]['exit']))//H<=6 and
                          source[a]['symbol']==source[b]['symbol'] and source[a]['reason']=='stop'
                          for a,b in zip(records,records[1:]))
        assert first+stopped_first==int(cost[prefix+'same_first'])
        assert sum(D(x['debit']) for x in source.values())==D(cost[prefix+'debit'])
    baseline=sorted(old)
    count=0
    for d in delayed:
        row=ext[d]
        assert row['symbol']==new[d]['symbol'] and row['extended_exit']==new[d]['exit']
        assert int(row['original_match'])==int(d in common)
        if d in common:
            i=baseline.index(d)
            next_time=baseline[i+1] if i+1<len(baseline) else ''
            assert next_time==row['next_original_decision']
            same=bool(next_time and old[next_time]['symbol']==new[d]['symbol']
                      and stamp(old[next_time]['entry'])==stamp(d)+31*H)
            assert int(row['same_first'])==int(same)
            count+=same
    assert count==int(cost['extended_same_first'])
    oldbest=max(old,key=lambda t:D(old[t]['net']))
    if detail['days']==487:
        assert oldbest=='2025-09-30T18:00Z' and oldbest in removed and old[oldbest]['symbol']=='ZEC'
        blocker='2025-09-29T06:00Z'
        assert blocker in changed and new[blocker]['exit']=='2025-10-01T07:00Z'
    else:
        assert {d:old[d]['symbol'] for d in removed}=={'2026-08-05T12:00Z':'ZEC','2026-08-13T06:00Z':'SOL'}
        assert not added and all(D(old[d]['net'])<0 for d in removed)
    return oldbest


def summary():
    for name,pin in PINS.items():
        assert sha(HERE/name)==pin,name
    assert sha(HERE/'Agreement.json')==SEAL
    agreement=check['reconcile'](False)
    old=grouped(SOURCE,'Sales')
    new=grouped(HERE,'Sales')
    accounts=grouped(HERE,'Accounts')
    renewals=grouped(HERE,'Renewals')
    ext=grouped(HERE/'expansion','Extensions')
    effects=tables('residual/Attribution.csv')
    groups=tables('residual/Groups.csv','assets')
    winners=tables('residual/Checks.csv','strategy')
    costs=tables('expansion/Turnover.csv')
    assert len(effects)==len(costs)==8 and len(groups)==len(winners)==16
    results=[]
    for k in CASES:
        a=accounts[k]['']
        detail=agreement['comparisons']['|'.join(k)]
        c,e=costs[k],effects[k]
        best=verify_path(old[k],new[k],renewals[k],ext[k],c,e,detail)
        for label,book in [('daily',old[k]),('revised',new[k])]:
            w=winners[k,label]
            net=Counter()
            for r in book.values():
                net[r['symbol']]+=D(r['net'])
            cash=8+sum(net.values())
            assert D(w['cash'])==cash
            assert D(w['no_best'])==cash-max([D(0),*(D(r['net']) for r in book.values())])
            assert D(w['no_asset'])==cash-max([D(0),*net.values()])
            assert D(w['no_zec'])==cash-net['ZEC']
            field='old_net' if label=='daily' else 'new_net'
            assert D(groups[k,'ZEC'][field])==net['ZEC']
            assert D(groups[k,'other'][field])==cash-8-net['ZEC']
        for name in ('ZEC','other'):
            g=groups[k,name]
            assert D(g['new_net'])-D(g['old_net'])==D(e[name.lower()+'_delta'])==D(g['total_delta'])
        failed=[n for n,t in detail['tests'].items() if not t]
        assert set(failed)==({'daily_pass','asset_pass'} if k[0]=='full' else {'cash_pass','passive_pass'})
        row=dict(window=k[0],feed=k[1],micro=k[2],days=detail['days'],reviews=detail['hours']//6,
                 named=detail['original'],daily_cash=a['control'],cash=a['cash'],passive=a['passive'],
                 delta=detail['delta'],daily_sales=c['old_sales'],sales=a['sales'],extended=detail['delayed'],
                 matched_extensions=e['changed'],same_coin_first=c['extended_same_first'],
                 daily_best_decision=best,daily_best_net=old[k][best]['net'],daily_best_retained=int(best in new[k]))
        row.update({f:c[f] for f in ('old_debit','new_debit','old_gross','new_gross','gross_change','old_costs',
                    'new_costs','cost_saving','old_hours_low','old_hours_high','new_hours_low','new_hours_high')})
        row.update({f:e[f] for f in ('changed_delta','removed','removed_delta','added','added_delta','zec_delta','other_delta')})
        row.update({f:a[f] for f in ('top','no_best','no_asset','no_zec','stops','missing','unresolved','outstanding_debit')})
        results.append(dict(row,failed='|'.join(failed)))
    stream=StringIO(newline='')
    out=csv.DictWriter(stream,fieldnames=list(results[0]),lineterminator='\n')
    out.writeheader()
    out.writerows(results)
    return stream.getvalue().encode('ascii')


def receipt():
    owners=(HERE/'Owners.md').read_text('utf-8')
    assert set(re.findall(r'^\| (\w+) \| ',owners,re.M))==set(OWNERS)|{'Owner'}
    files={}
    for file in sorted(HERE.rglob('*')):
        if not file.is_file() or file==HERE/'Release.json':
            continue
        assert file.resolve()==file
        if file.suffix=='.md':
            for href in re.findall(r'\]\(([^)]+)\)',file.read_text('utf-8')):
                p=(file.parent/href.split('#')[0]).resolve()
                assert p.is_relative_to(HERE.parents[2]) and p.is_file(),(file.name,href)
        files[file.relative_to(HERE).as_posix()]=sha(file)
    assert len(read(HERE/'Summary.csv'))==8
    return pack(dict(task='PIP-377',owners=OWNERS,agreement=SEAL,files=files,
                     cases=8,qualifying=0,new_market_observations=0,ready_for_live=False))


if __name__=='__main__':
    assert len(sys.argv)==1
    assert (HERE/'Summary.csv').read_bytes()==summary()
    assert (HERE/'Release.json').read_bytes()==receipt()
    print('PIP-377 rejected, 8 comparisons verified, 10 named contributors, zero new market observations')
    print('Release.json',sha(HERE/'Release.json'))
