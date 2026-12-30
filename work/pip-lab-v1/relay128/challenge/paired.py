"""Post-score explanation of the same fixed ledgers. No order fitting or alternatives."""
from datetime import datetime,timedelta
from decimal import Decimal as D
from pathlib import Path
import runpy,sys

HERE=Path(__file__).resolve().parent
source=runpy.run_path(str(HERE/'freeze.py'))
BASE,read,table=map(source.get,['BASE','read','table'])
WEEK=timedelta(days=7)
FIELDS='window feed micro'.split()

def key(r):
    return tuple(r[k] for k in FIELDS)

def parse(value):
    return datetime.fromisoformat(value)

def paired(create=False):
    control=read(BASE/'Sales.csv')
    delayed=read(HERE/'Sales.csv')
    bridge=[]
    for s in read(HERE/'Summary.csv'):
        k=key(s)
        def index(ledger,offset):
            records=[r for r in ledger if key(r)==k]
            amounts={(parse(r['decision'])-offset,r['symbol']):D(r['net']) for r in records}
            assert len(records)==len(amounts)
            return amounts
        current=index(control,timedelta())
        lag=index(delayed,WEEK)
        shared=current.keys() & lag.keys()
        paired_gain=sum(lag[x]-current[x] for x in shared)
        new=sum((lag[x] for x in lag.keys()-shared),D(0))
        dropped=sum((current[x] for x in current.keys()-shared),D(0))
        delta=D(s['delta'])
        assert len(current)==int(s['prior_sales']) and len(lag)==int(s['sales'])
        assert paired_gain+new-dropped==delta==sum(lag.values())-sum(current.values())
        zec=sum((lag.get(x,0)-current.get(x,0) for x in current.keys() | lag.keys() if x[1]=='ZEC'),D(0))
        assert delta-zec<0
        first=parse(('2025' if k[0]=='full' else '2026')+'-08-08T00:00Z')
        previous=[r for r in control if key(r)==k and parse(r['decision'])<first]
        assert len(previous)==int(s['prior_first_week'])
        carry=[r for r in previous if parse(r['exit'])>=first]
        assert sum((D(r['net']) for r in previous),D(0))==D(s['prior_week_net'])
        assert delta + D(s['prior_week_net'])==D(s['delta_less_prior_week'])
        bridge.append(dict(zip(FIELDS,k))|dict(paired_nomination=len(shared),paired_change=paired_gain,
            delayed_only=len(lag)-len(shared),delayed_only_net=new,current_only=len(current)-len(shared),
            current_only_net=dropped,delta=delta,zec_change=zec,other_change=delta-zec,
            prior_week_positions_exited_later=len(carry),prior_week_carry_net=sum((D(r['net']) for r in carry),D(0))))
    assert len(bridge)==8 and sum(r['prior_week_positions_exited_later'] for r in bridge)==4
    return table('Attribution.csv',bridge,create)

if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    print(paired(bool(sys.argv[1:])))
