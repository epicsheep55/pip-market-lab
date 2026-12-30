"""PIP-289 | Local-only walk forward. Designed without prices outside the archive."""
import sys, io, csv, hashlib, json, datetime as dt
from collections import defaultdict
from pathlib import Path
from math import erf, fsum, sqrt, exp, isfinite
from statistics import stdev
F=Path(__file__).resolve().parent
A=F.parent/'multi_asset'/'Adjusted.csv'
SOURCE='09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
PAIRS=('QQQ-SPY','GLD-SPY','XLE-SPY','NVDA-GOOGL')
METHODS=('Plain','Local','Trend','Reverse','Equal','Panel','Flat')
T=(-2,-1,0,1,2)
H='k,pair,method,open,end,mask,p0,p1,p2,p3,p4,w0,w1,w2,w3,loss,center'.split(',')
def need(ok,why):
    if not ok:raise ValueError(why)
def sha(d):
    return hashlib.sha256(d).hexdigest()
def keep(p,b):
    if not p.exists():
        with p.open('xb')as w:w.write(b)
    need(p.read_bytes()==b,'changed '+p.name)
def pack(obj):
    return (json.dumps(obj,sort_keys=True,allow_nan=False,indent=1,ensure_ascii=True)+'\n').encode('ascii')
def avg(xs):
    seq=list(xs)
    return fsum(seq)/len(seq)
def parse(raw):
    reader=csv.reader(io.StringIO(raw.decode('ascii')))
    names=next(reader)
    need(names[0]=='Date' and names[1:]==sorted(set(names[1:])) and len(names)==25,'columns')
    need(all(a in names for z in PAIRS for a in z.split('-')),'missing instrument')
    dates=[]; prices=[]
    for row in reader:
        need(len(row)==25 and dt.date.fromisoformat(row[0]).isoformat()==row[0],'row')
        vals=tuple(map(float,row[1:]))
        need(all(isfinite(x) and x>0 for x in vals),'mark')
        dates.append(row[0]);prices.append(dict(zip(names[1:],vals,strict=True)))
    need(dates==sorted(set(dates)) and len(dates)==2902 and
         (dates[0],dates[-1])==('2014-12-31','2026-07-17'),'dates')
    return dates,prices
def spreads(prices,pair):
    a,b=pair.split('-')
    return [100*(n[a]/o[a]-n[b]/o[b]) for o,n in zip(prices[:-10:10],prices[10::10],strict=True)]
def rms(xs):
    return max(.05,sqrt(avg(x*x for x in xs)))
def forecast(history,losses):
    need(len(history)>=30 and len(history)==30+len(losses),'clock')
    need(all(isfinite(q) for q in history),'bad observation')
    v=rms(history[-6:]);s=rms(history)
    m=max(-.5*v,min(.5*v,.5*avg(history[-6:])))
    z=[exp(-4*fsum(loss[i]for loss in losses[-26:]))for i in range(4)]
    mix=tuple(x/fsum(z)for x in z)
    components=[]
    for mu,scale in ((0,s),(0,v),(m,v),(-m,v)):
        pp=tuple(min(.99,max(.01,(1+erf((mu-t)/(scale*sqrt(2))))/2))for t in T)
        components.append(pp)
    output=[]
    for q in range(7):
        if q==6:
            output.append(((.5,)*5,(0.,)*4))
            continue
        w=(mix if q==5 else (.25,)*4 if q==4 else tuple(float(i==q)for i in range(4)))
        p=tuple(fsum(w[i]*components[i][j]for i in range(4))for j in range(5))
        if w[2]==w[3] or m==0:
            p=p[:2]+(.5,)+p[3:]
        need(abs(fsum(w)-1)<1e-14 and list(p)==sorted(p,reverse=True),'mixture')
        need(min(p)>=.01-1e-14 and max(p)<=.99+1e-14,'probability')
        output.append((p,w))
    return output
def score(y,p):
    return tuple((u-float(y>t))**2 for t,u in zip(T,p,strict=True))
def stream(dates,pair,xs):
    seen=list(xs[:30])
    log=[]
    for k in range(30,len(xs)):
        preds=forecast(seen,log)
        y=xs[k]
        labels=''.join('1'if y>t else '0' for t in T)
        loss=[]
        for name,(p,w)in zip(METHODS,preds,strict=True):
            errs=score(y,p)
            l=avg(errs)
            yield dict(zip(H,(k,pair,name,dates[k*10],dates[k*10+10],labels,*p,*w,l,errs[2]),strict=True))
            loss.append(l)
        log.append(tuple(loss[:4]));seen.append(y)
def run(dates,prices):
    res=[]
    for pair in PAIRS:
        xs=spreads(prices,pair)
        need(len(xs)==290 and all(isfinite(x)for x in xs),'horizon')
        res.extend(stream(dates,pair,xs))
    need(len(res)==7280 and len(set((r['k'],r['pair'],r['method'])for r in res))==7280,'complete')
    return res
def write(rows):
    s=io.StringIO()
    enc=csv.DictWriter(s,fieldnames=H,lineterminator='\n')
    enc.writeheader();enc.writerows(rows)
    return s.getvalue().encode('ascii')
def calibration(rows,which):
    groups=[[] for _ in range(10)]
    for row in rows:
        for j in which:
            p=row['p'+str(j)];y=int(row['mask'][j])
            groups[int(p*10)].append((p,y))
    return [dict(bin=i,n=len(g),prob=avg(q[0]for q in g) if g else None,
                 actual=avg(q[1]for q in g) if g else None)for i,g in enumerate(groups)]
def metrics(rows):
    def reward(r):
        if r['p2']==.5:return .5
        return float((r['p2']>.5)==(r['mask'][2]=='1'))
    return dict(n=len(rows),loss=avg(r['loss']for r in rows),center=avg(r['center']for r in rows),
                direction=avg(reward(r)for r in rows),predicted=avg(r['p2']for r in rows),
                observed=avg(float(r['mask'][2])for r in rows))
def summarize(rows):
    books=defaultdict(list)
    for row in rows:books[row['method']].append(row)
    allset=set(range(30,290))
    def series(subset=allset,pairs=PAIRS):
        return {m:metrics([q for q in book if q['k']in subset and q['pair']in pairs])for m,book in books.items()}
    def advantage(z,name='Plain'):
        return z[name]['loss']-z['Panel']['loss']
    methods=series()
    halves=[series(range(k,k+130)) for k in (30,160)]
    one={name:series(pairs={name})for name in PAIRS}
    omit={name:series(pairs=set(PAIRS)-{name})for name in PAIRS}
    groups=[]
    for n in range(20):
        subset=range(30+n*13,43+n*13)
        mt=series(subset)
        subsetrows=[r for r in books['Plain']if r['k'] in subset]
        groups.append(dict(index=n+1,first=min(r['open']for r in subsetrows),end=max(r['end']for r in subsetrows),
                          metrics=mt,adv=advantage(mt)))
    adv=[g['adv']for g in groups]
    best=adv.index(max(adv))
    interval=[avg(adv)+sign*2.093*stdev(adv)/sqrt(20)for sign in (-1,1)]
    removed=series(allset-set(range(30+best*13,43+best*13)))
    need(abs(avg(adv)-advantage(methods))<1e-14,'group average')
    freq={m:{'center':calibration(r,[2]),'all':calibration(r,range(5))}for m,r in books.items()}
    passes=dict(interval=interval[0]>0,halves=all(advantage(x)>0 for x in halves),
                omissions=all(advantage(x)>0 for x in omit.values()),strongest=advantage(removed)>0,
                local=advantage(methods,'Local')>0,equal=advantage(methods,'Equal')>0,
                direction=methods['Flat']['center']>methods['Panel']['center'])
    return dict(span_start=rows[0]['open'],span_end=rows[-1]['end'],blocks=260,first_k=30,unused_sessions=1,methods=methods,
                halves=halves,pairs=one,omit=omit,interval=interval,advantage=advantage(methods),
                groups=groups,remove=best+1,removed=removed,bins=freq,checks=passes,next_practice_test=all(passes.values()))
def pins():
    return {x:sha((F/x).read_bytes()) for x in ['Plan.md','replay.py','tests.py','../multi_asset/Adjusted.csv']}
def main(args):
    need(sys.version_info[:2]==(3,12)and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
        and __debug__,'python 3.12 -B -I -S')
    sealed=F/'Seal.json'
    p=pins()
    need(p['../multi_asset/Adjusted.csv']==SOURCE,'price archive')
    if args==['seal']:
        need(not any(x.exists()for x in [sealed,F/'Scores.csv',F/'Summary.json']),'already frozen')
        keep(sealed,pack(dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(),files=p)))
        print(sha(sealed.read_bytes()));return
    need(len(args)==2 and args[0]in ('score','verify')and sha(sealed.read_bytes())==args[1]
        and json.loads(sealed.read_bytes())['files']==p,'seal mismatch')
    if args[0]=='verify':need(all((F/x).is_file()for x in ['Scores.csv','Summary.json','Result.json']),'unscored')
    inp=A.read_bytes()
    need(sha(inp)==SOURCE,'input changed')
    ans=run(*parse(inp))
    s=write(ans);t=summarize(ans);j=pack(t)
    keep(F/'Scores.csv',s)
    keep(F/'Summary.json',j)
    keep(F/'Result.json',pack(dict(seal=args[1],summary=sha(j),scores=sha(s),complete=len(ans),missing=0)))
    print(len(ans),sha(j),t['interval'],t['checks'])
if __name__=='__main__':main(sys.argv[1:])
