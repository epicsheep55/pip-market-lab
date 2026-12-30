"""One date-only screen shared across the full rules, costs and restarts. No data requests."""
import sys
from pathlib import Path
from datetime import datetime,timedelta
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'support'))
from prepare_v2 import DIR,D,rows,hashed,pack,keep,defaultdict
def check():
    funds=DIR/'Accounts.csv'
    sales=DIR/'Sales.csv'
    assert hashed(funds)=='19c9461000d240cb938818e0c6d61c045d293b42809ae0f771a98b4b9149eabd'
    assert hashed(sales)=='e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33'
    labels=lambda r:'|'.join((r['period'],r['strategy'],r['micro']))
    accounts={labels(r):r for r in rows(funds) if r['micro']in ('0','200')}
    assert len(accounts)==18
    by=defaultdict(Counter)
    windows=set()
    lots=set()
    stops=set()
    account_net=defaultdict(D)
    for r in rows(sales):
        if r['micro']not in ('0','200'):continue
        k=labels(r)
        assert k in accounts
        d,e,j=map(datetime.fromisoformat,(r['decision'],r['entry'],r['exit']))
        assert all(t.utcoffset()==timedelta(0) for t in(d,e,j))
        assert d+timedelta(hours=1)==e<=j<=e+timedelta(hours=24)
        box=r['symbol'],e,j
        windows.add(box)
        assert D(r['units'])>0
        lots.add((*box,D(r['units'])))
        if r['reason']=='stop':stops.add(box)
        else:assert r['reason']=='time'and j-e==timedelta(days=1)
        by[k].update({'sales':1,'first_entry':int(e.day==1),'first_exit':int(j.day==1),
            'matched':int(e.day==1==j.day),'stop':int(r['reason']=='stop')})
        account_net[k]+=D(r['credit'])-D(r['debit'])
        assert account_net[k]+8==D(r['settled'])
    assert set(accounts)==set(by)
    for k,record in accounts.items():
        assert by[k]['sales']==int(record['sales']) and by[k]['stop']==int(record['stops'])
        assert account_net[k]+8==D(record['cash'])
    totals=dict(accounts=len(by),sales=sum(q['sales']for q in by.values()),windows=len(windows),lots=len(lots),
          first_entries=sum(e.day==1 for _,e,j in windows),first_exits=sum(j.day==1 for _,e,j in windows),
          pairs=sum(e.day==1==j.day for _,e,j in windows),stop_windows=len(stops),
          stops_touching_either=sum(1 in(e.day,j.day)for _,e,j in stops))
    return dict(code=hashed(HERE/'calendar_check.py'),files={p.name:hashed(p)for p in(funds,sales)},counts=totals,rows=by)
if __name__=='__main__':
    arg,=sys.argv[1:]
    assert arg in ('save','verify')
    record=check()
    print(keep(HERE/'Calendar.json',pack(record),arg=='save'),record['counts'])
