"""Additional descriptive audit of sealed results, preserving exact calendar cuts."""
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime, UTC
import sys,json,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from accounting import save, sha, HOME, month

def stamp(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m-%d %H UTC')

def tail(record, months):
    m=record['months'][:months]
    assert len(m)==months
    cutoff=m[-1][0]
    trades=[z for z in record['sales'] if month(z[3])<=cutoff]
    paid=sum(D(z[4]) for z in m)
    net=sum(D(z[10]) for z in trades)
    assert net==sum(D(z[3]) for z in m)==D(m[-1][1])+paid-40000
    flags=[z for z in trades if z[-1]]
    bycoin=collections.defaultdict(D)
    curve=collections.defaultdict(D)
    for trade in trades:
        bycoin[trade[1]]+=D(trade[10])
        curve[trade[3]]+=D(trade[10])
    first=stamp(flags[0][3]) if flags else None
    prefix=sum((D(z[10]) for z in trades if not flags or z[3]<flags[0][3]),D(0))
    best=max(trades,key=lambda z:D(z[10]))
    bestmonth=max(m,key=lambda z:D(z[3]))
    peak=balance=D(40000)
    loss=D(0)
    for hour in sorted(curve):
        balance+=curve[hour]
        peak=max(balance,peak)
        loss=max(loss,peak-balance)
    if months==17:
        assert loss==D(record['settled_dd'])
    return dict(sales=len(trades),stops=sum(z[4]=='stop' for z in trades),net=net,payouts=paid,
                closes=m[-1][1],free=m[-1][2],partial=sum(0<D(z[4])<4000 for z in m),full=sum(D(z[4])==4000 for z in m),
                positive=sum(D(z[3])>0 for z in m),negative=sum(D(z[3])<0 for z in m),above=sum(D(z[3])>=4000 for z in m),
                best=[best[1],stamp(best[3]),best[10]],month=[bestmonth[0],bestmonth[3]],coin=bycoin,
                peak=peak,loss=loss,over=len(flags),first=first,prefix=prefix)

def main():
    result=HOME/'Results.json'
    match=json.loads((HOME/'Match.json').read_bytes())
    assert match['independent']==sha(result) and match['mismatches']==0
    paths=json.loads(result.read_bytes())
    summary={k:{str(m):tail(v,m) for m in (12,16,17)} for k,v in paths.items()}
    save('Cuts.json',dict(result=sha(result),source=sha(Path(__file__)),summary=summary))
    for k,v in summary.items():
        line=[]
        for i,t in v.items():
            line.append([i,round(t['net'],2),round(t['payouts'],2),round(D(t['closes']),2),t['sales'],t['stops'],t['positive'],t['negative'],t['above'],t['full'],t['partial'],t['over']])
        print(k,line)
        if k in ('1/10/retain','3/10/retain'):
            print(v['12'],v['16'])
if __name__=='__main__':
    main()
