"""Tie each economic change, sale, payment and aggregate to the two matching replays."""
from pathlib import Path
import sys,csv,io,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from agreement import SCORE,OTHER,REVIEW
from inputs import HERE,sha,read,check
from model import KEY,ASSETS,D,Z,CAP,DUE,SPANS
from study import encode,stable
from collections import defaultdict
from itertools import groupby
CHECKED='09d3276f980984539c2730cf59c8df2df24402051d316228ab178197b42ab511'
def near(a,b,gap=D('1e-30')):
    return abs(D(a)-D(b))<=gap
def data(f,pin=None):
    return csv.DictReader(io.StringIO(read(f,pin).decode('ascii')))
def key(r):return tuple(r[x]for x in KEY)
def dump(rows,where):
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader();writer.writerows(rows)
    return stable(HERE/where,out.getvalue().encode('ascii'))
def changes(rs,metric):
    prev=Z
    for r in rs:
        now=D(r[metric])
        yield now-prev
        prev=now

def period(k,rs,lo,hi):
    subset=rs[lo:hi]
    opening=CAP if lo==0 else D(rs[lo-1]['economic'])
    start_paid=Z if lo==0 else D(rs[lo-1]['paid'])
    start_real=Z if lo==0 else D(rs[lo-1]['realized'])
    net=sum(D(r['change'])for r in subset)
    check(near(opening+net,subset[-1]['economic']),'subperiod')
    entitlements=sum(D(r['due'])for r in subset)
    return dict(zip(KEY,k),first=subset[0]['month'],last=subset[-1]['month'],months=hi-lo,opening=opening,
        net=net,mean=net/(hi-lo),target=DUE*(hi-lo),change_minus_target=net-DUE*(hi-lo),
        end_value=D(subset[-1]['economic']),liquid_after_draw=D(subset[-1]['liquid']),
        realized=D(subset[-1]['realized'])-start_real,full=sum(D(r['due'])==DUE for r in subset),due=entitlements,
        paid_at_check=D(subset[-1]['paid'])-start_paid,
        above=sum(D(r['change'])>=DUE for r in subset),negative=sum(D(r['change'])<0 for r in subset))
def results(k,rs,contrib,fees):
    n=len(rs)
    p=period(k,rs,0,n)
    r=[D(row['change'])for row in rs]
    a=list(changes(rs,'realized'))
    paid=D(rs[-1]['paid'])
    cash_end=D(rs[-1]['cash'])
    peak=CAP;pp='start';worst_frac=Z;worst_usd=Z
    from_mark=to_mark=''
    for row in rs:
        x=D(row['economic'])
        if x>peak:peak=x;pp=row['month']
        if (peak-x)/peak>worst_frac:worst_frac=(peak-x)/peak;from_mark=pp;to_mark=row['month']
        worst_usd=max(worst_usd,peak-x)
        check(near(D(row['open_cost'])+D(row['cash'])+D(row['paid'])-CAP,D(row['realized'])),'balance')
        check(near(D(row['liquid'])+D(row['paid']),D(row['economic'])),'value')
        check(Z<=D(row['due'])<=DUE,'payment')
    i=max(range(n),key=lambda j:r[j]);j=min(range(n),key=lambda j:r[j]);z=max(range(n),key=lambda j:a[j])
    check(near(p['net'],sum(contrib.values())) and near(p['net'],cash_end+paid-CAP) and near(p['net'],sum(a)),'terminal gains')
    check(near(p['due'],paid)and near(p['liquid_after_draw'],cash_end)and near(rs[-1]['fees'],sum(fees.values())),'terminal receipts')
    out=dict(zip(KEY,k),n=n,net=p['net'],mean=p['mean'],cash=cash_end,paid=paid,full=p['full'],
             positive=sum(D(row['due'])>0 for row in rs),
             drawdown=worst_frac,peak=peak,closures=sum(int(row['closures'])for row in rs),
             q4net=p['above'],q4realized=sum(x>=DUE for x in a),
             q4realized_only=sum(x>=DUE>y for x,y in zip(a,r)),
             q4net_only=sum(y>=DUE>x for x,y in zip(a,r)),
             q4overlap=sum(y>=DUE and x>=DUE for x,y in zip(a,r)),
             losses=p['negative'],best_month=rs[i]['month'],best=r[i],worst_month=rs[j]['month'],
             worst=r[j],no_best=p['net']-r[i],best_closing=rs[z]['month'],best_recognized=a[z],
             matching_growth=r[z],prior_recognition=a[z]-r[z],
             gate=sum(int(x['gate'])for x in rs),fees=sum(fees.values()),refused=sum(int(x['refused'])for x in rs))
    for nm in ASSETS:out[nm+'_contribution']=contrib[nm];out[nm+'_fees']=fees[nm]
    out.update(start_month=rs[0]['month'],end_month=rs[-1]['month'],target=p['target'],
               target_gap=p['change_minus_target'],economic=p['end_value'],released_per_month=paid/n,
               full_shortfall=(p['target']-paid if k[-1]=='Draw'else ''),
               buys=sum(int(x['buys'])for x in rs),sales=sum(int(x['sales'])for x in rs),
               drawdown_peak_month=from_mark,drawdown_trough_month=to_mark,max_dollar_decline=worst_usd)
    return out
def main():
    reads=json.loads(read(HERE/'Score.json',SCORE))['files']
    read(HERE/'Agreement.json',CHECKED);read(REVIEW/'Receipt.json',OTHER)
    income=defaultdict(lambda:defaultdict(lambda:Z))
    costs=defaultdict(lambda:defaultdict(lambda:Z))
    for tx in data(HERE/'Orders.csv',reads['Orders.csv']):
        income[key(tx)][tx['asset']]+=D(tx['pnl'])
        costs[key(tx)][tx['asset']]+=D(tx['fee'])
    out=[];yearly=[];checkpoints=[]
    for k,it in groupby(data(HERE/'Months.csv',reads['Months.csv']),key):
        rs=list(it)
        out.append(results(k,rs,income[k],costs[k]))
        if k[0]=='Long':
            for lo,hi in [(0,12),(12,16),(0,16),(0,72),(72,78)]:
                checkpoints.append(period(k,rs,lo,hi))
            for lo in range(0,len(rs),12):yearly.append(period(k,rs,lo,min(lo+12,len(rs))))
    check(len(out)==252 and len(yearly)==196 and len(checkpoints)==140,'all summaries')
    ref={key(r):r for r in data(REVIEW/'Checks.csv')}
    matched=0
    for row in out:
        r=ref.pop(key(row))
        for field,b in r.items():
            a=row[field]
            check(str(a)==b or near(a,b),'summary differs '+str(key(row))+' '+field+' '+str((a,b)))
            matched+=1
    check(not ref,'coverage')
    files={f:dump(v,f)for f,v in [('Summary.csv',out),('Yearly.csv',yearly),('Checkpoints.csv',checkpoints)]}
    report=dict(code=sha(read(HERE/'summary.py')),files=files,score=SCORE,agreement=CHECKED,
                independent=sha(read(REVIEW/'Checks.csv')),matched=matched)
    print('matched',matched,stable(HERE/'Summary.json',encode(report)))
if __name__=='__main__':main()
