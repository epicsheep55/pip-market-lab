"""PIP-184. Public historical bars only. No external imports or live interaction."""
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from math import floor, isfinite
from pathlib import Path
from struct import Struct
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PLAN = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
PAPER = 'ce08e0a38fe429f1512b4e55cf8611baf3af0365d69b907c6b7829e926dbc515'
RUN = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
ARM = '578902a8db752800e18145418855d3659805de7a040b030f732563be7b63e445'
BAR = Struct('<7d')
START = 8_000_000
MAX = 620_000
HOLD = 24


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',',':'), allow_nan=False)+'\n').encode()


def load(name, pin):
    p = LAB/name
    check(p.is_relative_to(LAB) and p == p.resolve(strict=True) and p.is_file(), 'missing or unsafe '+name)
    blob = p.read_bytes()
    check(digest(blob)==pin, 'pin mismatch '+name)
    return blob


def immutable(name, blob):
    p = HERE/name
    check(p.parent==HERE and p.resolve()==p and not p.is_symlink(), 'unsafe output')
    if p.exists():
        check(p.read_bytes()==blob, 'new output differs: '+name)
    else:
        with p.open('xb') as f:
            f.write(blob)
    return digest(blob)


def binding():
    check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'use CPython 3.12 -B')
    load('teams/agent_debate/README.md', PAPER)
    cfg = json.loads(load('protocol.json', PLAN))['data']
    load('Study.md',cfg['spec'])
    receipt = json.loads(load('run01/receipt.json',RUN))
    check(receipt['plan']==PLAN and [x['sha'] for x in receipt['records'] if x['worker']==1]==[ARM], 'ledger receipt')
    arm = json.loads(load('run01/arm-01.json',ARM))
    check(arm['plan']==PLAN and arm['arm']==1 and cfg['hours'][0]==HOLD and cfg['start']==START, 'arm')
    for name,pin in cfg['rules'].items():
        load('engine/'+name, pin)
    check(cfg['scenarios'][:2]==[['standard',20,3100],['stress',50,6200]], 'costs')
    return cfg,arm['books']


class Tape:
    def __init__(self, group, pins):
        prefix = 'inputs/'+group
        meta = json.loads(load(prefix+'.json',pins['json']))
        self.features = load(prefix+'.jsonl',pins['jsonl'])
        self.data = load(prefix+'.bin',pins['bin'])
        self.symbols, self.start, self.n = meta['symbols'], meta['start'], meta['hours']
        check(meta['group']==group and meta['bar']=='open high low close quote count takerQuote', 'schema')
        check(self.symbols==sorted(set(self.symbols)) and len(self.symbols)==7, 'symbols')
        check(meta['sha']==pins['bin'] and self.n*3600==meta['end']-self.start and len(self.data)==7*self.n*BAR.size, 'time')
        self.missing = 0
        for row in BAR.iter_unpack(self.data):
            if all(v==0.0 for v in row):
                self.missing += 1
                continue
            o,h,l,c,q,n,b = row
            check(all(map(isfinite,row)) and 0<l<=min(c,o)<=max(c,o)<=h and q>0 and n>0 and n.is_integer() and 0<=b<=q, 'corrupt candle')

    def bar(self,j,k):
        if not 0<=j<len(self.symbols) or not 0<=k<self.n:
            raise IndexError('time boundary')
        return BAR.unpack_from(self.data,(j*self.n+k)*BAR.size)

    def index(self,month):
        t = int(datetime.fromisoformat(month+'-01').replace(tzinfo=UTC).timestamp())
        k,r = divmod(t-self.start,3600)
        check(not r and 168<=k<=self.n,'window')
        return k


def feature(tape,i,j):
    # D is excluded. Quote turnover is field 4, not swap count or taker buys.
    hist = [tape.bar(j,k) for k in range(i-168,i)]
    if any(row[3] <= 0 for row in hist):
        return None
    recent = sum(row[4] for row in hist[-6:])
    prior = sum(row[4] for row in hist[-30:-6])
    if min(recent,prior)<=0:
        return None
    end = hist[-1][3]
    return end/hist[-7][3]-1, end/hist[-25][3]-1, recent, prior


def ranking(tape,i,cached=None):
    ranked=[]
    missing=0
    for j in range(len(tape.symbols)):
        v = feature(tape,i,j)
        if cached is not None:
            saved=cached[j]
            check((saved is None)==(v is None), 'availability differs')
            if v is not None:
                check((saved[1],saved[2],saved[6])==(v[0],v[1],4*v[2]/v[3]), 'archived returns/turnover differ')
                check((saved[6]<1)==(4*v[2]<v[3]),'turnover comparison differs')
        if v is None:
            missing+=1
        elif min(v[0],v[1])>0:
            ranked.append((j,v[1],v[2],v[3]))
    if len(tape.symbols)-missing<4:
        return [], missing
    return sorted(ranked,key=lambda r:(-r[1],r[0])), missing


def position(cash,fee):
    limit=min(820_000,cash//10)-2*fee
    ticket=min(MAX,(limit//10000)*10000)
    return ticket if ticket>=420000 else 0


def sale(tape,i,j):
    entry = i+1
    first=tape.bar(j,entry)[0]
    if first<=0:
        return 'no_entry',entry,0.0
    for k in range(entry,entry+HOLD):
        o,_,low,*rest = tape.bar(j,k)
        if o<=0:
            return 'unpriced',k,0.0
        if low<=first*.85:
            return 'stop',k,min(.85,o/first)
    close=tape.bar(j,entry+HOLD)[0]
    if close<=0:
        return 'unpriced',entry+HOLD,0.0
    return 'time',entry+HOLD,close/first


def pnl(stake,ratio,bp,fee):
    return floor(stake*((10000-bp)/10000)**2 * ratio)-stake-2*fee


def simulate(tape,a,b,choices,case,challenge):
    tag,bp,fee=case
    mark=lambda k:tape.start+3600*k
    cash=peak=START
    busy=-1
    counts=Counter()
    gross_by_sale=[]
    receipts=[]
    actions={}
    lost=None
    draw=0
    last=-1
    for i,j,weak in choices:
        check(i>last, 'unordered decisions')
        last=i
        if not a<=i<b: continue
        counts['reviews']+=1
        if j is None:continue
        counts['signals']+=1
        ticket=position(cash,fee)
        if i<=busy:
            why='overlap'
        elif i+1+HOLD>=b:
            why='window_end'
        elif not ticket:
            why='too_small'
        elif challenge and weak:
            why='veto'
        else:
            check(420000<=ticket<=MAX and ticket+2*fee<=min(cash//10,820000), 'unaffordable')
            why,k,r=sale(tape,i,j)
        actions[str(mark(i))]=why
        counts[why]+=1
        if why=='unpriced':
            lost=dict(decision=mark(i),asset=tape.symbols[j],entry=mark(i+1),unknown=mark(k),size=ticket)
            break
        if why not in ('time','stop'): continue
        net=pnl(ticket,r,bp,fee)
        cash+=net
        check(cash>=0 and 0<r and isfinite(r), 'bad close')
        peak=max(peak,cash)
        draw=max(draw,peak-cash)
        busy=k
        gross_by_sale.append(floor(ticket*r)-ticket)
        receipts.append([mark(i),tape.symbols[j],mark(i+1),mark(k),why,ticket,round(r,12),net,cash])
    n=len(receipts)
    sol,=[j for j,sym in enumerate(tape.symbols) if sym.startswith('SOLUS')]
    start,end=tape.bar(sol,a+1)[0],tape.bar(sol,b-1)[0]
    sol_net=pnl(MAX,end/start,bp,fee) if min(start,end)>0 else None
    closed=cash-START
    gross=sum(gross_by_sale)
    costs=gross-closed
    fixed=2*fee*n
    saved_costs=sum(floor(t[5]*t[6])-t[5]-t[7] for t in receipts)
    gains=[t[7] for t in receipts]
    no_best=closed-max(gains) if n>1 else None
    check(sum(gains)==closed and costs>=fixed and n==counts['time']+counts['stop'], 'accounting')
    check(counts['signals']==sum(c for h,c in counts.items() if h not in ('signals','reviews')), 'signal partitions')
    return dict(scenario=tag,bps=bp,fee=fee,n=n,wins=sum(v>0 for v in gains),flat=sum(v==0 for v in gains),
                net=closed if lost is None else None,closed_net=closed,draw=draw,cost_total=saved_costs,
                without_best=no_best,hold_sol=sol_net,unresolved=lost,trades=receipts,audit=dict(counts),
                gross=gross,fees=costs,fixed=fixed,variable=costs-fixed,vetoes=counts['veto'],
                gross_by_sale=gross_by_sale,actions=actions,rounded_drift=saved_costs-costs,
                final_without_best=no_best if lost is None else None,principal=sum(t[5] for t in receipts),
                unsettled_buy_debit=lost['size']+fee if lost else 0,free_cash=cash-(lost['size']+fee if lost else 0))


def selections(tape,group,left,right):
    a,b=tape.index(left),tape.index(right)
    records=tape.features.splitlines()
    check(len(records)==len(range(168,tape.n,6)), 'incomplete feature grid')
    choices=[]
    ledger=[]
    availability=Counter()
    for pos,i in enumerate(range(168,tape.n,6)):
        if not a<=i<b:continue
        z,_,row=json.loads(records[pos])
        check(z==i and len(row)==7,'missing scheduled features')
        rank,absent=ranking(tape,i,row)
        # Place every rank on record before the filter. This is the full grid,
        # including unused signals after a halted account.
        ledger.append([group,tape.start+3600*i,absent,rank])
        availability['reviews']+=1
        availability['missing_histories']+=absent
        availability['incomplete_dates']+=int(absent>0)
        availability['insufficient_field']+=int(7-absent<4)
        if rank:
            j,_,recent,prior=rank[0]
            availability['ranked']+=1
            availability['equal']+=int(recent*4==prior)
            choices.append((i,j,4*recent<prior))
        else:
            choices.append((i,None,False))
    check(len(choices)==len(range(a,b,6)), 'review grid')
    return a,b,choices,ledger,dict(availability)


def all_paths(challenge=False, corrupt=False):
    cfg,books=binding()
    paths={}
    coverage={}
    grid_bytes=bytearray()
    mutations={}
    for group in ('majors','solana'):
        tape=Tape(group,cfg['sources'][group])
        band=cfg['periods'][group]
        book=books[group]
        check(book['duration']==HOLD and book['id']==1 and book['label']=='Momentum', 'strategy differs')
        for phase,left,right in [('validation',band[1],band[2]), ('later',band[2],band[3])]:
            a,b,choices,ranks,counts=selections(tape,group,left,right)
            name=group+'/'+phase
            coverage[name]=dict(start=left,end=right,source_hours=tape.n,source_missing=tape.missing,**counts)
            grid_bytes.extend(b''.join(encode(x) for x in ranks))
            if corrupt:
                mutations[name]=future_check(tape,choices,ranks)
            for tag,bp,fee in cfg['scenarios'][:2]:
                original,=[p for p in book['outcomes'] if p['phase']==phase and p['scenario']==tag]
                key=name+'/'+tag
                for changing in ((False,True) if challenge else (False,)):
                    obj=simulate(tape,a,b,choices,(tag,bp,fee),changing)
                    obj.update(group=group,id=1,start=left,end=right,phase=phase)
                    obj['not_reached']=len(choices)-obj['audit']['reviews']
                    if not changing:
                        projected={k:obj[k] for k in original}
                        check(encode(projected)==encode(original), 'baseline mismatch '+key+': '+repr([k for k in original if original[k]!=obj[k]]))
                    paths[key+('/challenge' if changing else '/base')]=obj
    return paths,coverage,bytes(grid_bytes),mutations


def future_check(tape,choices,ranks):
    class Changed:
        symbols=tape.symbols
        def bar(self,j,k):
            if k>=self.at:
                self.count+=1
                return (0.,)*7 if k%2 else (91.,93.,89.,90.,1.e21,23.,0.)
            return tape.bar(j,k)
    other=Changed()
    count=0
    for (i,j,weak),(_,stamp,absent,rank) in zip(choices,ranks,strict=True):
        other.at=i
        other.count=0
        altered,gaps=ranking(other,i)
        check(other.count==0 and rank==altered and absent==gaps,'future bar affected selection')
        if rank:
            check(j==altered[0][0] and weak==(4*altered[0][2]<altered[0][3]),'future veto changed')
        count+=1
    return dict(all_decision_and_later_bars_replaced=count,forbidden_reads=0,changes=0)


def baseline(paths,coverage,raw):
    return dict(proposal=PAPER,receipt=RUN,plan=PLAN,arm01=ARM,coverage=coverage,
                ranking_sha256=digest(raw),ledger_matches=8,
                base={k:{j:x[j] for j in ('closed_net','n','net','unresolved','gross','fees','fixed','rounded_drift','hold_sol','without_best','audit')} for k,x in paths.items() if k.endswith('/base')})


def preflight():
    paths,coverage,raw,_=all_paths()
    s=baseline(paths,coverage,raw)
    check(len(s['base'])==8, 'missing baseline')
    print('Ranking grid',immutable('Rankings.jsonl',raw))
    print('Baseline',immutable('Baseline.json',encode(s)))
    print('Availability',coverage)
    print('Baselines',len(paths),'sales',sum(p['n'] for p in paths.values()),'open',sum(p['unresolved'] is not None for p in paths.values()))


if __name__=='__main__':
    check(sys.argv[1:]==['baseline'], 'use baseline only')
    preflight()

