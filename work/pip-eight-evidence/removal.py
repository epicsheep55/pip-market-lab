"""Analyze the three extra deterministic seats without retuning or generating approval."""
import native as n
from native import ROOT,S,CH,T,read,write,ok,L,U
from itertools import permutations
from collections import Counter,defaultdict
import math,csv,sys,random,statistics,time
SCOPE=('dev','a','b','ab','dec')
TEAM='teams/creative-council/'
BALLOTS=TEAM+'decisions.csv'
SEATS=('Price vs turnover-weighted cost','Up versus down turnover','Room to the prior high')
HASH='b4381f1b2bd241729a56d5863b1f2c83af0ac59ed06c7983542d8736566fafe1'
def vote(v,mask):
    ok(type(mask)is int and 0<=mask<=7 and len(v)==15 and set(v)<=set('YNA'),'panel')
    return v.startswith('YY')and (v[:12].count('Y')+sum(v[12+i]=='Y'for i in range(3)if mask&(1<<i))>=10+mask.bit_count())
def digest():
    ok(n.hashes([BALLOTS])[BALLOTS]==HASH,'changed votes')
    return n.hashes(['Removal.md','removal.py','test_removal.py','native.py',BALLOTS,TEAM+'PLAN.md',TEAM+'audit.json'])
def choices(p):
    lo,hi=n.bounds(p)
    with (ROOT/BALLOTS).open(encoding='utf-8-sig',newline='')as f:
        recs=[a for a in csv.DictReader(f)if a['period']==p]
    ok([int(v['signal'])for v in recs]==list(range(lo,hi-T-S+1,CH)),'missing decision')
    groups=[[]for _ in range(8)]
    for r in recs:
        t=int(r['signal']);v=r['votes']
        ok(r['utc']==n.iso(t) and (r['veto']=='1')==(v[:2]!='YY'),'clock or risk')
        for m in range(8):
            if vote(v,m):groups[m].append(t)
        for m,num in [(0,'12'),(7,'15')]:
            ok(vote(v,m)==bool(int(r['signal'+num]))and v[:int(num)].count('Y')==int(r['yes'+num]),'founder results')
    for m,g in enumerate(groups):
        ok(set(groups[7])<=set(g)<=set(groups[0]),'resurrected signal')
    return groups,recs
def stats(net):
    v=sorted(net)
    if not v:return None
    return [v[math.floor(.025*len(v))],statistics.median(v),v[math.ceil(.975*len(v))-1]]
def effects(x):
    out=[[]for i in range(3)]
    for sequence in permutations(range(3)):
        m=0
        for i in sequence:
            b=m|(1<<i)
            out[i].append(x[b]-x[m]);m=b
    means=[statistics.mean(g)for g in out]
    ok(math.isclose(sum(means),x[7]-x[0],abs_tol=1e-9),'unexplained change')
    return means
def buckets(full,limited):
    start=defaultdict(list)
    ok(len(set(full))==len(full) and len(set(limited))==len(limited) and set(limited)<=set(full),'calendar inputs')
    ends=Counter(n.iso(t)[:7]for t in limited)
    for t in sorted(full):start[n.iso(t)[:7]].append(t)
    return [(v,ends[label])for label,v in sorted(start.items())]
def draw(rng,months):
    times=[]
    for source,count in months:
        if count:times.extend(sorted(rng.sample(source,count)))
    return times
def prices(q,full):
    out={}
    for t in full:
        end,x,_=n.exit_at(q,t+S)
        out[t]=(q[t+S][0],end,x)
    return out
def fast(cash,inputs,selected):
    prev=-1;gas=10**7;profit=0.;count=0
    for t in selected:
        if t<=prev:continue
        price,sell,close=inputs[t]
        u,why=n.affordability(cash,gas,price,50000)
        if not u:continue
        qty=math.floor((u/U)/price*.999*L)
        back=math.floor(qty/L*close*.999*U)
        gas-=100000;cash+=back-u;prev=sell;count+=1
        profit+=(back-u)/U-(price+close)*50000/L
    return profit,count
def thin(q,lo,hi,full,limited,target,size,n_runs=10000):
    cash=math.floor((8-.01*q[lo][0])*U+1e-7)
    inputs=prices(q,full)
    rng=random.Random(19);cal=buckets(full,limited);values=[];hits=[];trades=[]
    observed,count=fast(cash,inputs,limited)
    ok(abs(observed-target)<1e-9 and count==size,'realized baseline')
    for j in range(n_runs):
        ticks=draw(rng,cal)
        val,num=fast(cash,inputs,ticks)
        if j<3 or j%1000==0:
            check=n.path(q,ticks,lo,hi,n.Friction())
            ok(len(ticks)==len(limited) and n.iso(ticks[0])<=n.iso(ticks[-1]) and num==check['n'] and abs(val-check['net'])<1e-10,'cached outcomes')
        trades.append(num);values.append(val)
        if num==size:hits.append(val)
    def row(vals):
        return dict(n=len(vals),equal=sum(abs(a-observed)<1e-10 for a in vals),higher=sum(a-observed>1e-10 for a in vals),
                    at_least=sum(a>=observed-1e-10 for a in vals),positive=sum(a>0 for a in vals),limits=stats(vals))
    return dict(reduced=row(values),matched=row(hits),median_trades=statistics.median(trades),
                monthly=[[n.iso(g[0])[:7],len(g),m]for g,m in cal],distribution=n.sha(n.dump([values,trades])))
def study(p):
    q=n.tape(p);lo,hi=n.bounds(p)
    groups,records=choices(p)
    rows=[]
    for mask,g in enumerate(groups):
        trials=[n.path(q,g,lo,hi,n.CASES[k])for k in ('primary','stress','reserve')]
        a,b,c=trials
        if mask in (0,7):
            suffix='12'if mask==0 else'15'
            for name,v in zip(('fill','stress_fill'),trials):
                ok([t['signal']for t in v['trades']]==[int(r['signal'])for r in records if r[name+suffix]=='1'],'recorded fills')
        rows.append(dict(mask=mask,signal=len(g),n=a['n'],wins=a['win'],net=a['net'],fees=a['fees'],stress=b['net'],
                    after_idle=a['vs_idle'],without=a['no_best'],required=c['n'],required_net=c['net'],
                    timestamps=[t['signal']for t in a['trades']]))
    audit=thin(q,lo,hi,groups[0],groups[7],rows[7]['net'],rows[7]['n'])
    marginal={k:effects([v[k]for v in rows])for k in ('n','net','stress','fees')}
    print(p,rows[7]['net'],audit['reduced'],audit['matched']['n'],marginal['net'],flush=True)
    return dict(combos=rows,attribution=marginal,control=audit)
def run():
    f=read('removal-freeze.json')
    ok(f['files']==digest(),'changed design')
    result={p:study(p)for p in SCOPE}
    ok(f['files']==digest(),'changed replay')
    print(write('removal-results.json',dict(seats=SEATS,periods=result,freeze=n.hashes(['removal-freeze.json']))))
if __name__=='__main__':
    if sys.argv[1]=='lock':
        ok(not(ROOT/'removal-results.json').exists(),'already tested')
        print(write('removal-freeze.json',dict(at=time.time(),files=digest())))
    else:run()

