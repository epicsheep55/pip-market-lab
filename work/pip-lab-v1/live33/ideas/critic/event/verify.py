"""Independent PIP-464 single-event exposure check. Never prices or reschedules."""
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from pathlib import Path

HERE=Path(__file__).resolve().parent
TEAM=HERE.parents[1]
LAB=HERE.parents[3]
ORIG=LAB/'relay128/ideas'
PINS={
    'live33/ideas/event/Scope.md':'ae680c588f2c47f45cfa6b4a66458747cb9f07a4c32bf7db341af3912eabb442',
    'live33/ideas/Run.json':'a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562',
    'relay128/ideas/Result.json':'9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974',
    'live33/challenge/Agreement.json':'25e4f1f8bbd04bcdcb528f83896e6827d6711aeeff094ee59815e9cecf4b5e9f',
}
D0='2025-10-08T18:00Z'
FEEDS=('kucoin','binance')
H=timedelta(hours=1)
dt=datetime.fromisoformat


def verified(path,digest):
    data=path.read_bytes()
    assert sha256(data).hexdigest()==digest,path.name
    return data


def load():
    read={p:verified(LAB/p,h) for p,h in PINS.items()}
    cert=json.loads(read['live33/challenge/Agreement.json'])
    orig=json.loads(read['relay128/ideas/Result.json'])
    cross=json.loads(read['live33/ideas/Run.json'])
    assert cert['primary']==cross['id']=='PIP-464' and orig['id']=='PIP-440'
    assert cert['study']=='PIP-470' and cert['complete'] and cert['matched']==16
    assert cert['all_durations_matched'] and cert['all_purchase_terms_matched']
    assert all(d['missing']==d['unresolved']==0 for d in (cert,orig,cross))
    assert cert['inputs']['live33/ideas/Run.json']==PINS['live33/ideas/Run.json']
    assert cross['old']==PINS['relay128/ideas/Result.json']
    def table(base,ref,name):
        pin=ref['files'][name]
        if base==TEAM:
            assert cert['inputs']['live33/ideas/'+name]==pin
        return csv.DictReader(StringIO(verified(base/name,pin).decode('ascii')),strict=True)
    cal={}
    for r in table(ORIG,orig,'breadth/Schedule.csv'):
        tag=r['feed'],r['decision']
        assert tag not in cal
        cal[tag]=r['symbol'],r['hours']
    reviews=defaultdict(dict)
    sales=defaultdict(dict)
    for base,ref,tag in [(ORIG,orig,'original'),(TEAM,cross,'crossed')]:
        for name,book in [('Reviews.csv',reviews),('Sales.csv',sales)]:
            n=0
            for r in table(base,ref,name):
                n+=1
                if r['window']=='restart':
                    assert r['decision']>D0
                    continue
                assert r['window']=='full'
                d=r['decision']
                if d<D0:
                    continue
                signal=r.get('signal',r.get('feed'))
                execution=r.get('execution',r.get('feed'))
                assert (signal==execution)==(base==ORIG)
                key=(signal,int(r['micro']),execution)
                symbol,planned=cal[signal,d]
                assert r['symbol']==symbol and r.get('hours',planned)==planned
                assert d not in book[key]
                book[key][d]=dict(r,hours=planned)
            assert n==cert[tag][name[:-4].lower()]
    return reviews,sales


def stamp(t):
    return t.strftime('%Y-%m-%dT%H:00Z')


def elapsed(sale):
    span,remainder=divmod(dt(sale['exit'])-dt(sale['entry']),H)
    assert not remainder and 0<=span<=int(sale['hours'])
    return span


def trace(reviews,sales):
    dates=[]
    t=dt(D0)
    while t<dt('2026-12-01T00:00Z'):
        dates.append(stamp(t))
        t+=6*H
    assert sorted(reviews)==dates
    assert {d for d,r in reviews.items() if r['status']=='bought'}==sales.keys()
    event=sales[D0]
    assert (event['symbol'],event['hours'],event['entry'])==('ZEC','72','2025-10-08T19:00Z')
    # Use recorded settlements, never reconstruct returns or substitute a later lot.
    current=event
    available=[]
    occupied=set()
    for d in dates[1:]:
        r=reviews[d]
        busy=d<=current['exit']
        if busy:
            occupied.add(d)
        if not r['symbol']:
            assert r['status']=='blank'
        elif busy:
            assert r['status']=='busy'
        elif r['status']=='late':
            assert dt(d)+(1+int(r['hours']))*H>=dt('2026-12-01T00:00Z')
        else:
            assert r['status'] in ('bought','close','open')
            balance=D(current['settled'])
            available.append((balance,d))
            if d in sales:
                current=sales[d]
                assert dt(current['entry'])==dt(d)+H
                assert D(current['cap'])==min(D('.62'),balance/10)
                assert current['symbol']==r['symbol']
    return dict(exit=event['exit'],hours=elapsed(event),floor=min(available)[0],
                first_min=min(available)[1],reached=len(available)),occupied


def render():
    rev,sale=load()
    cases=[]
    assert len(rev)==len(sale)==8
    for signal in FEEDS:
        for fee in (0,200):
            keys=[(signal,fee,x) for x in FEEDS]
            (k,ko),(b,bo)=[trace(rev[i],sale[i]) for i in keys]
            assert (k['hours'],b['hours'])==(72,50)
            a,c=[rev[i] for i in keys]
            x,y=[sale[i] for i in keys]
            released=sorted(t for t in a if b['exit']<t<=k['exit'])
            skipped=[[t,a[t]['symbol'],a[t]['status'],c[t]['status']] for t in released]
            assert all(t in ko and t not in bo for t in released)
            later=sorted(t for t in a if t>k['exit'])
            assert all((a[t]['symbol'],a[t]['hours'])==(c[t]['symbol'],c[t]['hours']) for t in a)
            left={t for t in x if t>k['exit']}
            right={t for t in y if t>k['exit']}
            shared=sorted(left&right)
            changed=[t for t in later if a[t]['status']!=c[t]['status']]
            occupied=[t for t in later if (t in ko)!=(t in bo)]
            assert all(D(s[t]['cap'])==D('.62') for s in (x,y) for t in s if t>D0)
            gap=abs(D(x[D0]['net'])-D(y[D0]['net']))
            bound=min(k['floor'],b['floor'])-gap
            assert bound>D('6.20')
            details=[[t,x[t]['symbol'],x[t]['hours'],elapsed(x[t]),elapsed(y[t])]
                     for t in shared if x[t]['exit']!=y[t]['exit'] or elapsed(x[t])!=elapsed(y[t])]
            assert all(x[t]['entry']==y[t]['entry'] and x[t]['symbol']==y[t]['symbol'] for t in shared)
            cases.append(dict(signal=signal,micro=fee,release_interval=skipped,
                funded_between=sum(t in x or t in y for t in released),
                later_reviews=len(later),changed_status=changed,changed_occupancy=occupied,
                occupied_reviews=[sum(t in pos for t in later) for pos in (ko,bo)],
                shared=len(shared),only_k=sorted(left-right),only_b=sorted(right-left),
                different_lot_sizes=sum(D(x[t]['units'])!=D(y[t]['units']) for t in shared),
                different_cap=sum(D(x[t]['cap'])!=D(y[t]['cap']) for t in shared),
                different_plan=sum(x[t]['hours']!=y[t]['hours'] for t in shared),
                changed_exit=details,
                planned24=sum(x[t]['hours']=='24' for t in shared),
                planned72=sum(x[t]['hours']=='72' for t in shared),
                ended_before_plan=[sum(elapsed(s[t])<int(s[t]['hours']) for t in shared) for s in (x,y)],
                event_units=[s[D0]['units'] for s in (x,y)],
                event_caps=[s[D0]['cap'] for s in (x,y)],
                observed_minimum=[str(t['floor']) for t in (k,b)],
                later_sizing_reviews=[t['reached'] for t in (k,b)],
                stressed_minimum=str(bound)))
    result=dict(task='PIP-464',pins=PINS,program=sha256(Path(__file__).read_bytes()).hexdigest(),
                decision=D0,symbol='ZEC',entry='2025-10-08T19:00Z',planned_hours=72,
                order=['kucoin','binance'],exit=[k['exit'],b['exit']],observed_hours=[72,50],
                between_fields=['decision','symbol','status_k','status_b'],
                changed_exit_fields=['decision','symbol','plan','elapsed_k','elapsed_b'],
                cases=cases,cap_floor='6.20',
                bound='Lower observed prior settlement across later reached sizing checks less the absolute booked event gap. Fixed later ledger.',
                limit='Execution sources can differ on unit counts. These comparisons do not identify causation or recreate a different ledger. Restarts exclude the event.')
    return (json.dumps(result,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit('Use Python 3.12 -B -I -S')
    value=render()
    assert value==(HERE/'Exposure.json').read_bytes()
    print('Verified PIP-464 event exposure',sha256(value).hexdigest())
