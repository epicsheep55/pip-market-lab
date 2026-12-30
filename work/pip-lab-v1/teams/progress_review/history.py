"""PIP-204 independent reference. Only previously published aggregate records are read."""
import csv, hashlib, io, json, sys
from datetime import datetime,timezone
from decimal import Decimal as D
from pathlib import Path
assert sys.version_info[:2]==(3,12) and __debug__
HERE=Path(__file__).resolve().parent
TEAMS=HERE.parent
SOURCES={}
START=8_000_000
TIMES={'majors':('2025-08-01','2026-02-01','2026-08-01'),'solana':('2025-12-01','2026-06-01','2026-12-01')}
def read(item):
    f=TEAMS/item
    assert f.resolve().is_relative_to(TEAMS)
    data=f.read_bytes()
    SOURCES[item]=hashlib.sha256(data).hexdigest()
    if f.suffix=='.csv':
        return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'))))
    if f.suffix=='.json':
        return json.loads(data)
    return data.decode('utf8')
def date(ts):
    return datetime.fromtimestamp(ts,timezone.utc).date().isoformat()
def timestamp(ymd):
    return int(datetime.fromisoformat(ymd).replace(tzinfo=timezone.utc).timestamp())
def derive(evt,sol,start,until):
    assert all(start<=v[0]<until for v in evt) and all(a[0]<b[0] for a,b in zip(evt,evt[1:]))
    prices=[(start,START)]
    missed=0
    unknown=None
    for t,kind,net in evt:
        if kind=='canceled':
            assert net is None
            missed+=1
        elif kind=='unresolved':
            assert net is None and t==evt[-1][0]
            unknown=t
        else:
            assert kind in ('time','stop')
            prices.append((t,prices[-1][1]+net))
    when,peak=max(prices,key=lambda v:v[1])
    doubled=next((t for t,value in prices if value>=2*START),None)
    hi,hi_time=START,start
    prev,prev_time,lowest,low_time=START,start,START,start
    worst=0
    for t,value in prices:
        if value>hi:
            hi,hi_time=value,t
        if hi-value>worst:
            worst=hi-value
            prev,prev_time,lowest,low_time=hi,hi_time,value,t
    recovery=next((t for t,value in prices if t>low_time and value>=prev),None) if worst else None
    return dict(n=len(prices)-1,canceled=missed,unknown=unknown,first=prices[1][0],last=prices[-1][0],
                prefix=prices[-1][1],end=prices[-1][1] if unknown is None else None,hold_sol=sol,doubled=doubled,
                peak=peak,peak_time=when,draw=worst,high_before_draw=prev,high_time=prev_time,low=lowest,low_time=low_time,
                recovered=recovery)

def build():
    q=read('skip_ceiling/Bounds.json')
    ref=read('week_reference/Tracks.csv')
    pos=read('growing_book/Positions.csv')
    check=read('double_check/Results.json')
    receipt=read('double_check/Agreement.json')
    assert receipt['discrepancies']==0 and receipt['common_result_sha256']==SOURCES['double_check/Results.json']
    names={'growth':'Monthly selection'}
    stats={}
    totals={'fixed':0,'growth':0}
    def add(k,evt,sol):
        group,code,window=k.split('|')
        dates=TIMES[group]
        begin,end=dates[:2] if window=='validation' else dates[1:]
        assert k not in stats
        a=derive(evt,sol,timestamp(begin),timestamp(end))
        assert a==check[k],(k,[x for x in a if a[x]!=check[k].get(x)])
        stats[k]=dict(label=names[code],begin=begin,until_exclusive=end,peak_date=date(a['peak_time']),data=a)
        totals['growth' if code=='growth' else 'fixed']+=a['n']
        return a
    for r in ref:
        key='|'.join([r['group'],r['id'],r['period']])
        assert names.setdefault(r['id'],r['rule'])==r['rule']
        hold=D(r['sol_net_usd'])*1_000_000
        assert hold==int(hold)
        events=[(row[4],row[3],row[5]) for row in q[key]['rows']]
        z=add(key,events,START+int(hold))
        assert z['n']==int(r['original_sales']) and z['canceled']==int(r['original_canceled'])
        if z['end'] is not None:
            assert z['end']==START+D(r['original_net_usd'])*1_000_000
    for group in ('majors','solana'):
        for window in ('validation','later'):
            chosen=[v for v in pos if (v['group'],v['phase'],v['policy'],v['sizing'],v['cost'])==
                    (group,window,'Monthly','Growth','standard')]
            ledger=[]
            cash=START
            for event in chosen:
                assert int(event['settled_before'])==cash
                net=int(event['receipt'])-int(event['debit'])
                assert net==int(event['net'])==int(event['gross'])-int(event['fees'])
                cash+=net
                assert cash==int(event['settled_after'])
                ledger.append((int(event['observed']),event['kind'],net))
            peers={stats[f'{group}|{i}|{window}']['data']['hold_sol'] for i in range(1,13)}
            assert len(peers)==1
            add(f'{group}|growth|{window}',ledger,peers.pop())
    assert len(names)==13 and len(stats)==len(check)==52
    assert sum(v['end'] is None for v in check.values())==5 and sum(v['canceled'] for v in check.values())==2
    assert all(v['doubled'] is None and v['peak']<2*START for v in check.values())
    maximum=max(stats,key=lambda k:stats[k]['data']['peak'])
    short=read('early_pressure/Summary.json')['by_cost']['75']['coverage']
    counts=short['eligible']
    assert counts['n']==660 and counts['double']['witnessed']==4 and counts['double']['unknown']==186
    assert short['pressure']['double']['witnessed']==short['activity']['double']['witnessed']==0
    assert 'both immediate 95% resale estimates' in read('early_pressure/appendix/README.md')
    story=read('viral_claim/README.md')
    assert all(str(val) in story for val in ['40,937','105','72','$10'])
    later=[v for v in read('later_growth/Accounts.json') if (v['sizing'],v['policy'],v['cost'])==('Growth','Monthly','standard')]
    assert len(later)==1 and later[0]['final']==8012698 and later[0]['sales']==21
    return dict(checker=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),sources=SOURCES,
        derived_from='Original schedule sales and published monthly positions, closing in observation order. Dollar amounts are microdollars.',
        histories=stats,method_names=names,highest=maximum,original_sales=totals['fixed'],growth_sales=totals['growth'],
        cases=len(stats),unpriced=5,canceled=2,at_start=sum(v['peak']==START for v in check.values()))
if __name__=='__main__':
    out=build()
    f=HERE/'History.json'
    b=(json.dumps(out,indent=2,sort_keys=True)+'\n').encode()
    if f.exists():
        assert f.read_bytes()==b
    else:
        f.write_bytes(b)
    print(hashlib.sha256(b).hexdigest(),out['original_sales'],out['growth_sales'],out['highest'],out['at_start'])
