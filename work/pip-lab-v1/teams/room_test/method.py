"""PIP-146 independent offline method. No strategy, service, archive or order imports."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from struct import Struct
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PLAN = '4888c43eb6f90986e4d77527ac735a5c97e9541426a4f352bb678d966c7de9c8'
SOURCE = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
RECEIPT = 'd5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
BAR = Struct('<7d')
P = 620000
CASH = 8000000
CASES = {'standard':(20,3100), 'stress':(50,6200)}
HORIZONS = [24,12,24,12,48,12,24,24,12,96,24,24]
PERIODS = {'majors':['2024-08','2025-08','2026-02','2026-08'],
           'solana':['2025-01','2025-12','2026-06','2026-12']}
LABELS = ('retained','below','unavailable','undersized')


def need(condition,reason):
    if not condition:
        raise ValueError(reason)


def environment():
    need(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
         sys.dont_write_bytecode and __debug__,'run under Python 3.12 -B -I -S')


def hash_file(path):
    need(path.is_file() and path.resolve()==path,'source missing or redirected')
    digest=sha256()
    with path.open('rb') as f:
        while chunk:=f.read(256*1024):
            digest.update(chunk)
    return digest.hexdigest()


def verified(path,expected):
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==expected and path.resolve()==path,'unexpected bytes '+path.name)
    return raw


def save(filename,data):
    path=HERE/filename
    raw=(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    need(path.read_bytes()==raw,'failed readback or changed output '+filename)
    return sha256(raw).hexdigest()


def manifest():
    sources={'protocol.json':SOURCE,'run01/receipt.json':RECEIPT}
    protocol=json.loads(verified(LAB/'protocol.json',SOURCE))['data']
    receipt=json.loads(verified(LAB/'run01/receipt.json',RECEIPT))
    need(receipt['plan']==SOURCE and protocol['hours']==HORIZONS and protocol['periods']==PERIODS,
         'original design mismatch')
    need(len(receipt['records'])==12 and {r['worker'] for r in receipt['records']}==set(range(1,13)),
         'original run roster')
    for r in receipt['records']:
        sources[f"run01/arm-{r['worker']:02d}.json"]=r['sha']
    sources['run01/outcomes.json']=receipt['digest']
    for group in PERIODS:
        for ext in ('json','jsonl','bin'):
            sources[f'inputs/{group}.{ext}']=protocol['sources'][group][ext]
    for name,expected in sources.items():
        need(hash_file(LAB/name)==expected,'pinned input mismatch '+name)
    need(hash_file(HERE/'Plan.md')==PLAN,'plan changed')
    return sources


def utc(month):
    return int(datetime.fromisoformat(month+'-01').replace(tzinfo=timezone.utc).timestamp())


def decision_month(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m')


class Tape:
    def __init__(self,group,manifest):
        key='inputs/'+group
        meta=json.loads(verified(LAB/(key+'.json'),manifest[key+'.json']))
        self.raw=verified(LAB/(key+'.bin'),manifest[key+'.bin'])
        self.symbols=meta['symbols']
        self.start=meta['start']
        self.count=meta['hours']
        need(meta['group']==group and len(set(self.symbols))==len(self.symbols)==7 and
             meta['bar']=='open high low close quote count takerQuote' and
             self.start+3600*self.count==meta['end'] and
             meta['sha']==manifest[key+'.bin'] and len(self.raw)==BAR.size*7*self.count,'tape shape')

    def opening(self,name,t):
        k,off=divmod(t-self.start,3600)
        need(off==0,'non-hour')
        if not 0<=k<self.count:
            return None
        offset=BAR.size*(self.symbols.index(name)*self.count+k)
        o,h,l,c,volume,trades,taker=BAR.unpack_from(self.raw,offset)
        need(all(isfinite(x) for x in (o,h,l,c,volume,trades,taker)),'nonfinite tape')
        if min(o,h,l,c,volume,trades)<=0:
            return None
        need(l<=min(o,c)<=max(o,c)<=h and trades.is_integer() and 0<=taker<=volume,'malformed bar')
        return o


def threshold(median):
    need(median>=0,'absolute movement')
    return P*(1+median)*998**2//1000**2 > P+6200


def screen(tape,name,decision,principal,hours):
    """The only inputs are those observable before the decision and the original ticket."""
    need(hours in HORIZONS and decision%21600==0,'invalid timing')
    if principal!=P:
        return 'undersized'
    anchors=[]
    for step in range(7*hours+1):
        stamp=decision-(1+7*hours-step)*3600
        opening=tape.opening(name,stamp)
        if opening is None:
            return 'unavailable'
        if step%hours==0:
            anchors.append(Fraction(str(opening)))
    need(len(anchors)==8,'anchor count')
    movements=sorted(abs(right/left-1) for left,right in zip(anchors[:-1],anchors[1:],strict=True))
    return 'retained' if threshold(movements[3]) else 'below'


def affordable(cash,fee,principal=P):
    required=principal+2*fee
    return 420000<=principal<=P and principal%10000==0 and required<=820000 and required*10<=cash


def schedules(sources):
    for arm in range(1,13):
        name=f'run01/arm-{arm:02d}.json'
        info=json.loads(verified(LAB/name,sources[name]))
        need(info['arm']==arm and info['plan']==SOURCE and set(info['books'])==set(PERIODS),'roster')
        for basket,book in info['books'].items():
            hours=HORIZONS[arm-1]
            need(book['duration']==hours and book['id']==arm,'holding horizon')
            for j,phase in enumerate(('validation','later'),1):
                pair=[]
                for cost,(bps,fixed) in CASES.items():
                    row,=[r for r in book['outcomes'] if r['phase']==phase and r['scenario']==cost]
                    need((row['group'],row['id'],row['bps'],row['fee'])==(basket,arm,bps,fixed)
                         and [row['start'],row['end']]==PERIODS[basket][j:j+2],'calendar or costs')
                    pair.append(row)
                yield f'{basket}/{arm:02d}/{phase}',basket,hours,*pair


def decisions(row):
    for r in row['trades']:
        yield r[0],r[1],r[5]
    if row['unresolved'] is not None:
        gap=row['unresolved']
        yield gap['decision'],gap['asset'],gap['size']


def calendar_check(row,hours):
    start,end=utc(row['start']),utc(row['end'])
    previous=start-1
    balance=CASH
    for i,(d,s,size) in enumerate(decisions(row)):
        need(type(d) is int and d%21600==0 and start<=d and previous<d and
             d+(hours+1)*3600<end and type(size) is int and affordable(balance,row['fee'],size),
             'schedule or original cap')
        need(size==min(P,(min(balance//10,820000)-2*row['fee'])//10000*10000),'changed size')
        if i==len(row['trades']):
            gap=row['unresolved']
            need(gap['entry']==d+3600 and gap['entry']<=gap['unknown']<=d+(hours+1)*3600,
                 'unresolved start')
            continue
        trade=row['trades'][i]
        buy,sale,why=trade[2:5]
        need(buy==d+3600 and sale%3600==0 and (
             (why=='time' and sale==buy+hours*3600) or
             (why=='stop' and buy<=sale<buy+hours*3600)),'unmatched sale timing')
        need(type(trade[7]) is int and type(trade[8]) is int,'amount type')
        balance+=trade[7]
        need(balance==trade[8],'original cash')
        previous=sale
    need(row['n']==len(row['trades']) and row['closed_net']==balance-CASH and
         row['net']==(None if row['unresolved'] is not None else balance-CASH),'original summary')


def masks_and_coverage(sources):
    tapes={b:Tape(b,sources) for b in PERIODS}
    masks={}
    coverage={}
    for label,basket,hours,standard,_ in schedules(sources):
        statuses=[screen(tapes[basket],coin,t,size,hours) for t,coin,size in decisions(standard)]
        masks[label]=statuses
        unresolved=standard['unresolved'] is not None
        closed=statuses[:-1] if unresolved else statuses
        selections=Counter(closed)
        counts={key:selections[key] for key in LABELS}
        need(sum(counts.values())==standard['n'],'decision count')
        coverage[label]=dict(original_sales=len(closed),**counts,unresolved=unresolved,
                            unresolved_decision=statuses[-1] if unresolved else None)
    need(len(masks)==len(coverage)==48,'evaluation roster')
    return masks,coverage


def fraction(x):
    return None if x is None else [x.numerator,x.denominator]


def random_controls(cells):
    """Values in each group are (admitted flag, signed booked net) on supported tickets."""
    weighted=Fraction(0)
    n=count=total=0
    mixed=all_in=all_out=0
    for members in cells.values():
        k=sum(keep for keep,_ in members)
        m=len(members)
        value=sum(net for _,net in members)
        weighted+=Fraction(k*value,m)
        n+=k
        count+=m
        total+=value
        mixed+=int(0<k<m)
        all_in+=int(k==m)
        all_out+=int(k==0)
    simple=Fraction(n*total,count) if count else Fraction(0)
    return weighted,simple,mixed,all_in,all_out,total


def retained_account(legs,fee):
    balance=CASH
    for t in legs:
        if not affordable(balance,fee,t[5]):
            return None,False
        balance+=t[7]
    return balance-CASH,True


def signs(values):
    return dict(negative=sum(v<0 for v in values),zero=values.count(0),positive=sum(v>0 for v in values))


def score(standard,stress,mask,base):
    cells=defaultdict(list)
    kept=[]
    skipped=[]
    rejected=[]
    stress_records={tuple(t[:6]):t for t in stress['trades']}
    need(len(stress_records)==len(stress['trades']),'duplicate stress booking')
    for t,decision in zip(standard['trades'],mask[:len(standard['trades'])],strict=True):
        passed=decision=='retained'
        if passed:
            kept.append(t)
        else:
            skipped.append(t[7])
        if decision=='below':
            rejected.append(t[7])
        if decision in ('below','retained'):
            cells[decision_month(t[0]),t[1]].append((passed,t[7]))
    high=[stress_records[tuple(t[:6])] for t in kept if tuple(t[:6]) in stress_records]
    missed=len(kept)-len(high)
    amount,feasible=retained_account(kept,3100)
    if feasible and base['unresolved_decision']=='retained':
        feasible=affordable(CASH+amount,3100)
    costly,stress_ok=retained_account(high,6200) if not missed else (None,None)
    weighted,simple,mixed,all_in,all_out,pool=random_controls(cells)
    known=not base['unresolved']
    realized=[t[7] for t in kept]
    need(sum(realized)+sum(skipped)==standard['closed_net'] and
         sum(realized)+sum(rejected)==pool and len(kept)==base['retained'],'kept/skipped totals')
    if not known or not feasible:
        amount=None
    if amount is None or base['unresolved_decision']=='retained':
        costly=None
    ex_best=amount-max([0]+realized) if amount is not None else None
    controls=dict(cash=0,original=standard['net'],hold_sol=standard['hold_sol'],
                  usable=pool if known else None,random=weighted if known else None,
                  unstratified=simple if known else None)
    beats={name:None if amount is None or ref is None else amount>ref for name,ref in controls.items()}
    screen_complete=(not base['unavailable'] and base['unresolved_decision']!='unavailable')
    informative=known and feasible and mixed>0
    window_pass=bool(informative and screen_complete and all(beats.values())
                     and ex_best>0 and costly is not None and costly>0)
    return dict(**base,net=amount,affordable=feasible,original=standard['net'],
        original_stress=stress['net'],hold_sol=standard['hold_sol'],cash=0,without_best=ex_best,
        retained_signs=signs(realized),skipped_signs=signs(skipped),below_signs=signs(rejected),
        supported_sales=len(kept)+len(rejected),usable_net=pool if known else None,
        stress=costly,stress_unmatched=missed,stress_affordable=stress_ok,
        mixed=mixed,groups=len(cells),all_in=all_in,all_out=all_out,
        random=fraction(controls['random']),unstratified=fraction(controls['unstratified']),
        timing_delta=fraction(amount-weighted) if amount is not None else None,beats=beats,
        full_history=screen_complete,informative=informative,original_100=base['original_sales']>=100,
        retained_100=len(kept)>=100,window_pass=window_pass)
