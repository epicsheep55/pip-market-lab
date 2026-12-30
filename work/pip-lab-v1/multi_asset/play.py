"""Run the precommitted historical comparison once. Future replays verify identical files."""
from pathlib import Path
import sys,io,csv,json,statistics,datetime as dt,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
from engine import *
OUT=HERE/'results'
PIN=HERE/'Lock.json'
def pack(v):return json.dumps(v,ensure_ascii=True,sort_keys=True,allow_nan=False,indent=1).encode()+b'\n'
def write(p,raw):
    need(p.resolve()==p and p.is_relative_to(HERE),'destination')
    if not p.exists():
        with p.open('xb')as out:out.write(raw)
    need(read(p)==raw,'different from first run '+p.name)
    return sha(raw)
def tab(rows):
    out=io.StringIO()
    w=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    return out.getvalue().encode('ascii')
def source():
    files=[HERE/n for n in ('Source.md','Source.json','Portfolio.md','Interface.md','Adjusted.csv','engine.py','play.py','tests.py')]
    files+=[TEAMS/f/'rule.py'for f in FOLDERS]+[TEAMS/'index_trend'/'ceiling.py']
    return {p.relative_to(HERE.parent).as_posix():sha(read(p))for p in files}
def seal():
    need(not OUT.exists()and not PIN.exists(),'sealed')
    print('sealed',write(PIN,pack(dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(),files=source()))))
def group_id(r):return r['strategy'],r['cost'],r['mode']
def diagnostics(spans):
    assets={}
    for s in ['NVDA','GOOGL','SPY','QQQ']:
        sub=[(d,p[s]) for block in spans[13:]for d,p in block]
        low,top=0,0
        for d,v in sub:
            top=max(v,top)
            if 1-v/top>low:low=1-v/top;date=d
        assets[s]=dict(start=sub[0][0],end=sub[-1][0],total_return=sub[-1][1]/sub[0][1]-1,
                       peak_drop=low,trough=date)
    closes=tuple(d[-1][1]['SPY']for d in spans[12:])
    limits=checked_module('index_trend','ceiling').rolling(closes)
    need(len(limits)==115,'rolling')
    impossible=[dict(start=spans[13+j][0][0][:7],end=spans[24+j][0][0][:7],amount=float(v),
                     threshold=int(v>=88000))for j,v in enumerate(limits)]
    return assets,impossible
def summarize(accounts,months,windows):
    by=defaultdict(list);full=defaultdict(list)
    spy={}
    for w in windows:
        by[group_id(w)].append(w)
        if w['strategy']=='spy':spy[w['cost'],w['mode'],w['start']]=w['net']
    for m in months:full[group_id(m)].append(m)
    for r in accounts:
        name,cost,mode=group_id(r)
        rows=full[group_id(r)]
        need(len(rows)==126,'timing')
        a=by[group_id(r)]
        y=[w for w in a if w['start'].endswith('-01')]
        need((len(a),len(y))==((115,10)if name in RULES else(0,0)),'starts')
        roi={}
        for label,s,k in [('first',0,60),('later',60,126),('year1',0,12),('last12',114,126)]:
            t=rows[s:k]
            roi[label]=dict(wealth_gain=fsum(x['net']for x in t),payment=fsum(x['paid']for x in t),
                            average=fsum(x['net']for x in t)/len(t),fees=fsum(x['fees']for x in t),balance=t[-1]['closing'])
        strong=max(rows,key=lambda x:x['net'])
        sub=dict(**r,per_month=r['net']/126,target=126*4000,shortfall=126*4000-r['net'],
                 best_month=strong['month'],best=strong['net'],without_highest=r['net']-max(0,strong['net']),
                 paid_monthly=r['paid']/126,intervals=roi)
        def measure(w):
            result=[x['net'] for x in w]
            return dict(n=len(w),best=max(result),median=statistics.median(result),worst=min(result),
                 best_start=w[result.index(max(result))]['start'],worst_start=w[result.index(min(result))]['start'],
                 losing=sum(v<0 for v in result),pass_year=sum(v>=48000 for v in result),
                 pass_spy=sum(x['net']>spy[cost,mode,x['start']]+EPS for x in w),
                 hits=[x['start']for x in w if x['net']>=48000],full_pays=sum(x['full_payouts']==12 for x in w))
        sub['fresh']=measure(a)if a else None
        sub['january']=measure(y)if y else None
        yield sub
def score(pin):
    need(sha(read(PIN))==pin and json.loads(read(PIN))['files']==source(),'pin')
    mo,spans,syms=price_history()
    plans=signals(spans)
    assets,upper=diagnostics(spans)
    trade=spans[13:]
    aim=[dict(strategy=key,month=mo[i+13],symbol=s,weight=f)for key,items in plans.items()
         for i,d in enumerate(items)for s,f in d.items()if f>0]
    accounts=[];months=[];windows=[]
    for key in plans:
        for cost in COST:
            for mode in ('retain','pay'):
                if key in OMIT and(mode=='pay'or cost=='lower'):continue
                acc,journal=run(trade,plans,key,cost,mode,0,len(trade))
                accounts.append(acc);months+=journal
                if key in RULES:
                    for start in range(len(trade)-11):
                        windows.append(run(trade,plans,key,cost,mode,start,12)[0])
    need((len(accounts),len(months),len(windows))==(96,12096,9660),'account count')
    summary=list(summarize(accounts,months,windows))
    need(json.loads(read(PIN))['files']==source(),'revision')
    OUT.mkdir(exist_ok=True)
    tables={'Targets.csv':tab(aim),'Accounts.csv':tab(accounts),'Starts.csv':tab(windows),'Months.csv':tab(months),
            'Ceiling.csv':tab(upper),'Assets.json':pack(assets),'Summary.json':pack(summary)}
    receipt={'frozen':pin,'digests':{key:write(OUT/key,b)for key,b in tables.items()},
             'shape':dict(accounts=len(accounts),monthly=len(months),annual=len(windows),targets=len(aim))}
    print('result',write(OUT/'Evidence.json',pack(receipt)),receipt['shape'])
    for r in summary:
        if r['mode']=='retain' and r['cost']=='standard' and r['strategy']in RULES:
            print(r['strategy'],'%.2f %.2f %.2f'%(r['cash'],r['per_month'],r['drawdown']*100),r['goal_months'],r['fresh']['pass_year'])
if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__,'Python 3.12 -B -I -S')
    if sys.argv[1:]==['seal']:seal()
    elif len(sys.argv)==3 and sys.argv[1]=='score':score(sys.argv[2])
    else:raise SystemExit('require seal or score with matching lock')
