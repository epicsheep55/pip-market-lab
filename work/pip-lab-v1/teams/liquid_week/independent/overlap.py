"""Independent supplemental market-time and capacity diagnostics. No new strategies."""
from pathlib import Path
import bisect,sys,json,csv,io
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import D,check,report,raw,sha,load,encode,HERE,date
from collections import Counter
from replay import M,limits
from fractions import Fraction as Q
from math import floor

def maximum(intervals):
    runs=sorted(intervals)
    opt=[0]
    ends=[]
    retained=[]
    for e,s,c in runs:
        check(s<=e,'span')
        idx=bisect.bisect_left(ends,s)
        opt.append(max(opt[-1],opt[idx]+1))
        ends.append(e)
        if not retained or s>retained[-1][0]:
            retained.append((e,s,c))
    check(len(retained)==opt[-1],'packing challenge')
    return [(s.isoformat(),e.isoformat(),c) for e,s,c in retained]

def inspect(books,marks,panel):
    allow=limits()
    summary={}
    for key in sorted(set(r['case'] for r in books if r['case'].endswith('/liquid'))):
        activity=Counter()
        count=0
        starts=set()
        ends=set()
        blocked=[]
        intervals=[]
        held={}
        principal={}
        rawsales=[r for r in books if r['case']==key]
        for r in rawsales:
            s,e=date.fromisoformat(r['bought']),date.fromisoformat(r['sold'])
            c=r['name']
            if r['reason']!='final':
                starts.add(s)
                ends.add(e)
                intervals.append((e,s-29*D,c))
            activity[s,c]+=int(r['principal'])
            activity[e,c]+=int(r['gross'])
            check(min(int(r['principal']),int(r['gross']))>=allow[c],'minimum')
            entered=panel[s][c].open
            for j in range((e-s).days):
                day=s+j*D
                check((day,c) not in held,'duplicate active name')
                held[day,c]=floor(Q(r['principal'])*panel[day][c].close/entered)
                principal[day,c]=int(r['debit'])
        def volume(d,c):
            prior=panel[d-2*D][c]
            return prior.low*prior.volume*M
        peak,d,c=max((Q(value)/volume(d,c),d,c) for (d,c),value in activity.items())
        check(peak<=Q(1,100),'guard')
        for (dt,name),gross in held.items():
            count+=1
            reason = ('minimum' if gross<allow[name] else
                      'turnover' if gross+activity[dt,name]>volume(dt,name)/100 else None)
            if reason:blocked.append((dt.isoformat(),name,reason))
        b=Q(int(key.split('/')[1]),10_000)
        markcount=0
        for row in marks:
            if row['case']!=key:continue
            dt=date.fromisoformat(row['day'])
            names=row['held'].split()
            markcount+=len(names)
            locked=sum(principal[dt,c] for c in names)
            simulated=sum(floor(held[dt,c]*(1-b)) for c in names)
            check(locked==int(row['open_debit']),'locked mark')
            check(int(row['cash'])+simulated==int(row['marked']),'mark')
        check(markcount==count,'missing marked exposure')
        path=maximum(intervals)
        summary[key]=dict(ordinary=len(intervals),entry_dates=len(starts),sale_dates=len(ends),
            disjoint=len(path),witness=path,orders=2*len(rawsales),ticker_days=len(activity),
            peak_asset=c,peak_date=d.isoformat(),max_turnover_ratio=str(peak),max_pct=float(100*peak),
            max_pct_of_1pct_cap=float(10000*peak),open_lot_days=count,unqualified_marks=blocked)
    check(len(summary)==4,'test range')
    return summary

def seal():
    return {n:sha(raw(HERE/n)) for n in ('Overlap.md','overlap.py','compare.py','Seal.json')}

def run(pin):
    prev=json.loads(raw(HERE/'DiagnosticSeal.json'))
    check(prev==seal(),'supplement drift')
    rb=raw(HERE/'Run.json')
    check(sha(rb)==pin,'pinned run')
    rec=json.loads(rb)
    def rows(name):
        data=raw(HERE/name)
        check(sha(data)==rec['outputs'][name],'csv drift')
        return list(csv.DictReader(io.StringIO(data.decode('ascii'))))
    result=inspect(rows('Sales.csv'),rows('Daily.csv'),load())
    print(report('SpanCheck.json',encode(result)))
    for k,r in result.items():
        print(k,r['ordinary'],r['entry_dates'],r['sale_dates'],r['disjoint'],r['max_pct'],len(r['unqualified_marks']))

if __name__=='__main__':
    if sys.argv[1:]==['seal']:
        day=date(2024,1,1)
        shape=[(day+7*D,day,'A'),(day+D,day,'B'),(day+2*D,day+D,'C'),
               (day+2*D,day+2*D,'D'),(day+8*D,day+8*D,'F')]
        check(len(maximum(shape))==3,'overlap fixture')
        print(report('DiagnosticSeal.json',encode(seal())))
    elif len(sys.argv)==2:run(sys.argv[1])
    else:raise ValueError('seal or Run.json SHA-256')
