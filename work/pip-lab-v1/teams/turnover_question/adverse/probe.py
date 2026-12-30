"""PIP-184. Invented candles only. No broker, historical prices or receipts."""
import ast
from collections import Counter
import collections
from hashlib import sha256
from pathlib import Path
import json, math, sys
from math import sqrt
from statistics import fmean

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PIN = {
    'engine/rules.py':'6d8314d1b7bcbfb34fd4658a5fca42102b1a0c07b72c6f2263bf27db5183622e',
    'engine/sim.py':'af0d9e1b74ff1176ac8db60feec80e2b5360134c3eb1351d44a373883af1b450',
    'engine/features.py':'6e360d88f3fe7d0dfe362a0e4de54e190db83e815df30a85ceda7d3731337e64',
    'Study.md':'f6053004baa8c6c1a861e03f9a6675b68eb0cef5ab1e94c77405751d6582e176',
    'teams/agent_debate/README.md':'ce08e0a38fe429f1512b4e55cf8611baf3af0365d69b907c6b7829e926dbc515',
}
STD = ('standard',20,3100)
HARD = ('stress',50,6200)
D = 180
VOID = (0.,)*7
START = 8_000_000


def check(x, label='unexpected value'):
    if not x:
        raise ValueError(label)


def same(x,y,msg):
    if x!=y:
        raise AssertionError(f'{msg}: {x!r} vs {y!r}')


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def archive():
    # The research-only oracle uses only these six named price functions plus pick,
    # row and score. The clock maps an invented index to a timestamp.
    scope = {'math':math,'collections':collections, 'sqrt':sqrt, 'fmean':fmean,
             'ok':check,'HOLD':(24,), 'START':START, 'LIMIT':620_000,'ts':lambda i:i*3600}
    for name,sha in PIN.items():
        path=LAB/name
        same(digest(path),sha,name)
        if name not in ('engine/rules.py','engine/sim.py'):
            continue
        tree=ast.parse(path.read_bytes())
        names={'row','score','pick','cost','position','outcome','buyhold','part'}
        tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
        exec(compile(tree,str(path),'exec'),scope)
    return scope


def bar(o=100., c=None, low=None, quote=100.):
    op=float(o)
    cl=float(c) if c is not None else op
    lo=float(low) if low is not None else min(op,cl)
    q=float(quote)
    if not 0<lo<=min(op,cl) or not q>0:
        raise ValueError('malformed fixture')
    return op,max(op,cl),lo,cl,q,2.,q/2


class Tape:
    symbols=['AAAUSDT','BBBUSDT','CCCUSDT','DDDUSDT','EEEUSDT','FFFUSDT','SOLUSDT']
    syms=symbols
    start=0
    n=960
    def __init__(self, rows=None):
        self.rows=rows or {}
        self.lock=None
    def bar(self,j,k):
        check(0<=j<len(self.syms) and 0<=k<self.n)
        if self.lock:
            check(self.lock[0]<=k<self.lock[1], 'read outside 168 completed hours')
        return self.rows.get((j,k),bar())
    def col(self,j,k,c):
        return self.bar(j,k)[c]
    def write(self,j,k,row):
        self.rows[j,k]=row
        return self


def rank_oracle(source,t,d):
    hist=[[t.bar(j,k) for k in range(d-168,d)] for j in range(len(t.syms))]
    feat=list(map(source['row'],hist))
    valid=[j for j,v in enumerate(feat) if v is not None]
    first=source['pick'](1,feat,t.syms,None)
    results=[]
    if len(valid)>=4:
        for j in valid:
            if source['score'](1,feat[j],False,0,None) is None:
                continue
            rows=hist[j]
            few=sum(z[4] for z in rows[-6:])
            earlier=sum(z[4] for z in rows[-30:-6])
            results.append((j,feat[j][2],few,earlier))
    results.sort(key=lambda x:(-x[1],x[0]))
    same(first,results[0][0] if results else None,'archived selection')
    return results,len(feat)-len(valid)


def rank_cases():
    def basic():
        return Tape().write(0,D-1,bar(120)).write(1,D-1,bar(120)).write(2,D-1,bar(110))
    yield 'tie-equality',basic(),D,[0,1,2],0,False
    yield 'weak-winner-no-substitute',basic().write(0,D-6,bar(100,quote=99)),D,[0,1,2],0,True
    yield 'earliest-prior-24',basic().write(0,D-30,bar(100,quote=101)),D,[0,1,2],0,True
    yield 'last-prior-24',basic().write(0,D-7,bar(100,quote=101)),D,[0,1,2],0,True
    yield 'outside-both-bands',basic().write(0,D-31,bar(100,quote=10000)),D,[0,1,2],0,False
    yield 'small-deficit',basic().write(0,D-7,bar(100,quote=100.0000000001)),D,[0,1,2],0,True
    yield 'strict-returns',basic().write(0,D-7,bar(120)).write(1,D-25,bar(120)),D,[2],0,False
    yield 'first-history-hour-gone',basic().write(0,D-168,VOID),D,[1,2],1,False
    yield 'hour-before-window',basic().write(0,D-169,VOID),D,[0,1,2],0,False
    t=basic()
    for j in range(4,7):
        t.write(j,D-52,VOID)
    yield 'minimum-coverage',t,D,[0,1,2],3,False
    yield 'insufficient-coverage',Tape(t.rows.copy()).write(3,D-120,VOID),D,[],4,None
    yield 'quiet',Tape(),D,[],0,None
    for delta in (0,1,6,24,25,35):
        # Change prices and turnover to enormous values, or remove the next open.
        t=basic().write(0,D+delta,bar(10000,quote=90000.)).write(1,D+delta,VOID)
        yield 'future-corruption-'+str(delta),t,D,[0,1,2],0,False


def sale_cases():
    yield 'first-hour-exact-stop',Tape().write(0,D+1,bar(100,low=85)),('stop',D+1,.85)
    yield 'just-missed-stop',Tape().write(0,D+1,bar(100,low=85.00000001)),('time',D+25,1.)
    yield 'gap-through-stop',Tape().write(0,D+2,bar(70)),('stop',D+2,.7)
    yield 'last-held-low',Tape().write(0,D+24,bar(100,low=85)),('stop',D+24,.85)
    yield 'scheduled-low',Tape().write(0,D+25,bar(100,low=80)),('time',D+25,1.)
    yield 'scheduled-open-below-stop',Tape().write(0,D+25,bar(70)),('time',D+25,.7)
    yield 'missing-entry',Tape().write(0,D+1,VOID),('no_entry',D+1,0.)
    yield 'missing-mid',Tape().write(0,D+5,VOID),('unpriced',D+5,0.)
    yield 'missing-at-exit',Tape().write(0,D+25,VOID),('unpriced',D+25,0.)
    yield 'later-gap-after-stop',Tape().write(0,D+6,bar(80)).write(0,D+8,VOID),('stop',D+6,.8)
    yield 'entry-used-after-choice',Tape().write(0,D,bar(10000)).write(0,D+1,bar(80)),('time',D+25,1.25)



def fixture():
    t=Tape().write(0,D-1,bar(120,quote=99)).write(1,D-1,bar(110))
    for k in range(D,D+25):
        t.write(0,k,bar(100,120))
        t.write(1,k,bar(130) if k<D+8 else bar(91))
    # AAA opens flat at D+1 and falls back to its entry by D+25.
    # BBB becomes the clear new winner at D+6, opens at 130, then gaps to 91.
    return t


def choice(src,t,k):
    r,_=rank_oracle(src,t,k)
    return (k,r[0][0],4*r[0][2]<r[0][3]) if r else (k,None,False)


def book_cases(src):
    t=fixture()
    choices=[choice(src,t,d) for d in range(D,D+36,6)]
    same(choices[:2],[(D,0,True),(D+6,1,False)],'reopen fixture')
    yield 'reopen',t,D+36,choices
    yield 'censored-reopen',fixture().write(1,D+8,VOID),D+36,choices[:2]
    yield 'empty-entry',Tape().write(0,D+1,VOID),D+48,[(D,0,False),(D+6,1,False)]
    yield 'weak-missing-entry',Tape().write(0,D+1,VOID),D+48,[(D,0,True),(D+6,1,False)]
    yield 'gap-occupies-sale',Tape().write(0,D+6,bar(80)),D+48,[(D,0,False),(D+6,1,True),(D+12,2,False)]
    yield 'end-before-veto',Tape(),D+25,[(D,0,True)]
    yield 'first-possible-sale',Tape(),D+26,[(D,0,False)]
    yield 'unresolved-no-followup',Tape().write(0,D+21,VOID),D+48,[(D,0,False),(D+6,0,True),(D+12,1,False)]
    yield 'unresolved-second-buy',Tape().write(1,D+55,VOID),D+64,[(D,0,False),(D+30,1,False),(D+36,2,True)]
    yield 'ignored-after-stop',Tape().write(0,D+1,bar(100,low=85)).write(0,D+2,VOID),D+48,[(D,0,False),(D+6,1,False)]
    yield 'control-missing',Tape().write(6,D+1,VOID),D+36,[(D,0,False)]
    yield 'quiet',Tape(),D+48,[(D,None,False),(D+6,None,False)]
    t=Tape()
    for i in range(12):
        t.write(0,D+6*i+2,bar(1))
    yield 'funding-before-veto',t,D+102,[(D+6*i,0,i==11) for i in range(12)]


def archived(src,t,b,requests,case):
    return src['part'](t,'invented',1,requests,D,b,'invented',case)


def expected(src,t,b,requests,case,challenged):
    # Rerun the unmodified archived rule on the kept prefix for each next veto candidate.
    # Removing only the weak choices that actually reached the size gate makes timing explicit.
    prefix=[]
    veto=0
    for i,j,weak in requests:
        if challenged and weak and j is not None:
            pre=archived(src,t,b,prefix,case)
            last=pre['trades'][-1][3]//3600 if pre['trades'] else -1
            if (pre['unresolved'] is None and i>last and i+25<b
                    and src['position'](START+pre['closed_net'],case[2])>0):
                j=None
                veto+=1
        prefix.append((i,j))
    record=archived(src,t,b,prefix,case)
    if veto:
        record['audit']['veto']=veto
        record['audit']['signals']=record['audit'].get('signals',0)+veto
    return record


def compact(r):
    return {k:r[k] for k in ['trades','net','unresolved','closed_net','audit']}


def test(candidate=None):
    src=archive()
    counts=Counter()
    sample={}
    for name,t,i,ranks,missing,weak in rank_cases():
        oracle=rank_oracle(src,t,i)
        winners,n=oracle
        same(([e[0] for e in winners],n),(ranks,missing),name)
        same(4*winners[0][2]<winners[0][3] if winners else None,weak,name)
        if candidate:
            t.lock=(i-168,i)
            actual=candidate['ranking'](t,i)
            same(actual,oracle,name)
        counts['ranking']+=1
    for name,t,want in sale_cases():
        same(src['outcome'](t,0,D,24),want,name)
        if candidate:
            same(candidate['sale'](t,D,0),want,name)
        counts['sale']+=1
    for case in STD,HARD:
        fee=case[2]
        for amount in range(420000,630000,10000):
            barrier=10*(amount+2*fee)
            for cash in [barrier-1,barrier,barrier+1,START,12_000_000]:
                expected_amount=src['position'](cash,fee)
                if cash==barrier:
                    same(expected_amount,amount,'exact funding threshold')
                if cash==barrier-1:
                    same(expected_amount,amount-10000 if amount>420000 else 0,'below threshold')
                if candidate:
                    same(candidate['position'](cash,fee),expected_amount,'funding')
                counts['position']+=1
        for name,t,b,requests in book_cases(src):
            for flag in (False,True):
                tag='veto' if flag else 'original'
                r=expected(src,t,b,requests,case,flag)
                if candidate:
                    out=candidate['simulate'](t,D,b,requests,case,flag)
                    for field in ['trades','net','unresolved','closed_net']:
                        same(out[field],r[field],name+' '+field)
                    if 'hold_sol' in out:
                        same(out['hold_sol'],r['hold_sol'],name+' hold')
                    same({k:v for k,v in out['audit'].items() if v},r['audit'],name+' audit')
                counts['paths']+=1
                if name=='funding-before-veto':
                    check(r['audit']['too_small']>0 and not r['audit'].get('veto'),name)
                    check(r['trades'][-1][5]<620000,name)
                if name=='reopen':
                    same((len(r['trades']),r['trades'][0][1],r['trades'][0][4]),
                         (1,'BBBUSDT','stop') if flag else (1,'AAAUSDT','time'),name)
                if name=='censored-reopen':
                    same(r['net'] is None,flag,name)
                if name in ('reopen','censored-reopen','funding-before-veto','gap-occupies-sale'):
                    sample[name+'/'+case[0]+'/'+tag]={'settled_count':r['n'],'net':r['net'],
                          'last_stake':r['trades'][-1][5] if r['n'] else None, 'audit':r['audit']}
    return {'cases':dict(counts),'examples':sample,'source_sha256':PIN,'probe':digest(Path(__file__))}


if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'use Python 3.12 -B')
    if len(sys.argv)==1:
        print(json.dumps(test(),sort_keys=True,indent=2))
    else:
        raise SystemExit('Use the separate adapter for candidate tests.')

