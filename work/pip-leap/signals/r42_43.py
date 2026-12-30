"""Independent historical cooldown audit. Only the two frozen handoffs are read.
No requests, clock reads, source archives, observer packets, trading state or writes.
Run under Python 3.10+ without -O. Output is a JSON audit, amounts in micro or pp.
"""
from calendar import monthrange
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations, product
from math import comb, prod
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1] / "director"
DESIGN = "28c4ae4feeef9f47c58a5ed0b05345bf13b6dacdd467ffe545532d7c62d762bd"
CUT = "7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423"
PANELS = {"mixed": ("BNB","BTC","ETH","TAO","XRP","ZEC"),
          "ecosystem": ("BONK","JUP","ORCA","PYTH","RAY","WIF")}
P = 723662
FEE = 6129
factors = {"raw": (Q(1),0), "once": (Q(499,500),0),
           "primary": (Q(499,500)**2,FEE), "stress": (Q(199,200)**2,FEE)}
ZERO = Q(0)
STARTS = range(3,77)
SPLIT = 39


def checked(name,digest):
    raw = (ROOT / name).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"unexpected digest for {name}")
    return raw


def read_cut():
    checked("Weekly-design.md",DESIGN)
    cut = json.loads(checked("weekly-observations.json",CUT))
    assert cut['design'] == DESIGN
    dates = [datetime(2025,2,1,tzinfo=timezone.utc)+timedelta(weeks=i) for i in range(78)]
    assert cut['dates'] == [d.isoformat() for d in dates]
    assert set(cut['raw']) == set(PANELS)
    # The source digests are metadata. Raw archives are outside this audit.
    expected_months = Counter()
    invalid = []
    for panel,raw in cut['raw'].items():
        assert tuple(sorted(raw)) == PANELS[panel]
        interval = "1h" if panel=="mixed" else "5m"
        for name,records in raw.items():
            assert len(records) == 78
            for i,row in enumerate(records):
                fields = {k for k,required in [('open0',i<76),('before',0<i<77),
                                              ('open1',0<i<78)] if required}
                assert fields == set(row)
                for field,v in row.items():
                    boundary = dates[i] - timedelta(seconds=1) if field=='before' else dates[i]
                    expected_months[f"{name}USDT-{interval}-{boundary:%Y-%m}.zip"] += 1
                    if v is None:
                        invalid.append([name,i,field])
                    else:
                        assert type(v) is str and re.fullmatch(r'[0-9]+[.][0-9]+',v)
                        row[field] = Q(v)
                        assert row[field]>0
    assert sorted(invalid) == sorted(cut['invalid'])
    assert set(cut['sources']) == set(expected_months)
    for key,meta in cut['sources'].items():
        interval,year,month=key[:-4].split('-')[1:]
        expected_rows = monthrange(int(year),int(month))[1]*24*(1 if interval=='1h' else 12)
        assert meta['rows']==expected_rows
        assert re.fullmatch('[a-f0-9]{64}',meta['sha256'])
        assert meta['boundaries']==expected_months[key]
    assert len(expected_months)==216 and sum(expected_months.values())==2748
    assert sum(r['rows'] for r in cut['sources'].values())==1022112
    return cut['raw']


def gain(ratio,model):
    factor,fee = factors[model]
    proceeds = P*factor*ratio
    return proceeds.numerator//proceeds.denominator - P - fee


def pp(value):
    return None if value is None else value*Q(100,P)


def avg(items):
    rows=tuple(items)
    return sum(rows,ZERO)/len(rows) if rows else None


@dataclass(frozen=True)
class Week:
    i: int
    names: tuple
    repeat: tuple
    ratios: tuple

    @property
    def half(self):
        return 1 if self.i<=SPLIT else 2

    def outcome(self,model):
        return tuple(gain(ratio,model) for ratio in self.ratios)


def winner_pair(raw,i):
    ratios={}
    for name,records in raw.items():
        opening = records[i-1]['open0']
        closing = records[i]['before']
        if opening is None or closing is None:
            return None
        ratios[name] = closing/opening
    # Negative return key keeps the lexical tie break ascending.
    return tuple(min(sorted(raw)[j:j+3],key=lambda name:(-ratios[name],name))
                 for j in (0,3))


def weekly(raw):
    history = {i:winner_pair(raw,i) for i in range(1,77)}
    lost = defaultdict(list)
    measured = []
    for i in STARTS:
        names = history[i]
        if not names:
            lost['current'].append(i)
            continue
        if any(history[j] is None for j in (i-1,i-2)):
            lost['history'].append(i)
            continue
        repeat = tuple(int(any(history[j][side]==name for j in (i-1,i-2)))
                       for side,name in enumerate(names))
        marks = [(raw[x][i]['open1'],raw[x][i+1]['open1']) for x in names]
        if any(None in pair for pair in marks):
            lost['price'].append(i)
            continue
        measured.append(Week(i,names,repeat,tuple(b/a for a,b in marks)))
    assert sum(map(len,lost.values()))+len(measured)==74
    return history, dict(lost),measured


def conditional(rows,mode):
    """rows = all complete starts as (Week, (gain_A,gain_B)). K=2 throughout."""
    N = len(rows)
    assert N>0
    strata = defaultdict(list)
    for w,(a,b) in rows:
        if sum(w.repeat)!=1:
            continue
        key = {"uniform":("all",),"category":("all",),"half":(str(w.half),),
               "pair":w.names,"pair_half":(*w.names,str(w.half))}[mode]
        strata[key].append((w.i,w.repeat[0],a-b))
    groups = {}
    centered = variance = ZERO
    schedules = 1
    overlap = varying = 0
    row_weights = {}
    for key,cell in sorted(strata.items()):
        n = len(cell)
        k = sum(t for _,t,_ in cell)
        total = sum(d for _,_,d in cell)
        square = sum(d*d for _,_,d in cell)
        common = mode=='uniform'
        count = 2**n if common else comb(n,k)
        p = Q(1,2) if common else Q(k,n)
        center = p*total - sum(t*d for _,t,d in cell)
        pop_var = Q(n*square-total*total,n*n)
        var = Q(square,4) if common else (Q(k*(n-k),n-1)*pop_var if n>1 else ZERO)
        if not common and 0<k<n:
            d1 = avg(d for _,t,d in cell if t)
            d0 = avg(d for _,t,d in cell if not t)
            assert center == Q(k*(n-k),n)*(d0-d1)
        if 0<k<n:
            overlap+=n
        if var>0:
            varying+=n
        for i,t,d in cell:
            row_weights[i]=p-t
        centered += center
        variance += var
        schedules *= count
        groups['/'.join(key)] = dict(n=n,k=k,rows=[i for i,_,_ in cell],
            sum_D=total, sum_AD=sum(t*d for _,t,d in cell), sum_D2=square,
            assignments=count, contribution_micro=center/(2*N),
            variance_micro2=var/(4*N*N))
    return dict(excess_micro=centered/(2*N),excess_pp=pp(centered/(2*N)),
                variance_micro2=variance/(4*N*N), assignments=schedules,
                n_mixed=len(row_weights),overlap_rows=overlap, varying_rows=varying,
                overlapping_groups=sum(0<g['k']<g['n'] for g in groups.values()),
                strata=groups),row_weights


def exact_oracle(rows, result):
    """Check assignment moments by enumeration of indexed subset sums."""
    N = len(rows)
    indexes = {w.i:a-b for w,(a,b) in rows}
    laws,observed = [],0
    for g in result['strata'].values():
        n,k = g['n'],g['k']
        if 0<k<n:
            observed += g['sum_AD']
            v = [indexes[i] for i in g['rows']]
            laws.append([sum(items) for items in combinations(v,k)])
    size = prod(len(law) for law in laws)
    assert size == result['assignments']
    if size>300000:
        raise ValueError('oracle cap')
    total = squared = ties = count = lo = hi = 0
    for selected in product(*laws):
        shift = sum(selected)-observed
        total+=shift
        squared+=shift*shift
        count+=1
        ties+=int(shift==0)
        lo=min(lo,shift)
        hi=max(hi,shift)
    assert count==size and ties>0
    assert Q(total,size*2*N)==result['excess_micro']
    assert Q(squared*size-total**2, size**2*4*N*N)==result['variance_micro2']
    return dict(schedules=size,exact_ties=ties,min_gap_micro=Q(lo,2*N),max_gap_micro=Q(hi,2*N))


def decompose(weeks, model, *, audit=False, details=False):
    rows = [(w,w.outcome(model)) for w in weeks]
    N = len(rows)
    if not N:
        return None
    masks = Counter()
    delta,random,all_legs,kept = {},{},{},{}
    base,counts = Counter(),Counter()
    for w,(a,b) in rows:
        ra,rb=w.repeat
        masks['AB' if ra and rb else 'A' if ra else 'B' if rb else 'none']+=1
        delta[w.i]=-Q(ra*a+rb*b,2)
        random[w.i]=-Q((ra+rb)*(a+b),4)
        all_legs[w.i]=Q(a+b,2)
        kept[w.i]=Q((1-ra)*a+(1-rb)*b,2)
        assert kept[w.i] - all_legs[w.i] == delta[w.i]
        for name,r,x in zip(w.names,w.repeat,(a,b)):
            if r:
                base[name]-=x
                counts[name]+=1
    mu=avg(delta.values())
    assert mu==Q(sum(base.values()),2*N)
    C = {}
    for mode in ('uniform','category','half','pair','pair_half'):
        cond,weights = conditional(rows,mode)
        expected = ZERO
        for w,(a,b) in rows:
            if w.i in weights:
                p=weights[w.i]+w.repeat[0]
                expected -= (p*a+(1-p)*b)/2
            else:
                expected += delta[w.i]
        assert mu - expected/N == cond['excess_micro']
        cond['expected_effect_pp']=pp(expected/N)
        if audit and mode in ('pair','pair_half'):
            cond['enumeration']=exact_oracle(rows,cond)
        if not details:
            del cond['strata']
        C[mode]=cond
    assert C['uniform']['excess_micro']==mu-avg(random.values())
    terms={}
    for path in [('uniform','category','pair','pair_half'),
                 ('uniform','category','half','pair_half')]:
        E = [C[m]['expected_effect_pp'] for m in path]
        parts = [E[0],E[1]-E[0],E[2]-E[1],E[3]-E[2],pp(mu)-E[3]]
        assert sum(parts)==pp(mu)
        terms[path[2]+'_first']=parts
    best = max(delta.values())
    drop = None if N==1 else (mu*N-best)/(N-1)
    return dict(n=N,side_counts=dict(masks),omitted_legs=sum(counts.values()),
        original_pp=pp(avg(all_legs.values())),skip_pp=pp(avg(kept.values())),
        delta_micro=mu,delta_pp=pp(mu),controls=C,telescope_pp=terms,
        base={x:dict(omissions=counts[x],gain_micro=base[x],contribution_pp=pp(Q(base[x],2*N)),
                     muted_pp=pp(mu-Q(base[x],2*N))) for x in sorted(base)},
        best=[i for i,d in delta.items() if d==best],drop_best_pp=pp(drop),
        by_start=delta if details else None)


def summarize(raw):
    hist,lost,weeks=weekly(raw)
    names=sorted(raw)
    result=dict(exclusions=lost,valid=[w.i for w in weeks],
                winner_codes=[None if hist[i] is None else ''.join(str(names.index(n)) for n in hist[i])
                              for i in range(1,77)])
    hold={}
    for x in names:
        ratio=raw[x][77]['open1']/raw[x][3]['open1']
        hold[x]=dict(raw_exact_pp=100*(ratio-1),raw_micro=gain(ratio,'raw'),
                     primary_micro=gain(ratio,'primary'))
    result['hold']=dict(by_name=hold,
        raw_exact_pp=avg(x['raw_exact_pp'] for x in hold.values()),
        raw_pp=pp(avg(x['raw_micro'] for x in hold.values())),
        primary_pp=pp(avg(x['primary_micro'] for x in hold.values())))
    subsets={'all':weeks,'first':[w for w in weeks if w.half==1],
             'second':[w for w in weeks if w.half==2]}
    for label,subset in subsets.items():
        cost={}
        for model in factors:
            cost[model]=decompose(subset,model,details=model=='primary',
                                  audit=label=='all' and model=='primary')
        assert all(cost[key]['n']==len(subset) for key in factors)
        fixed=Q(cost['primary']['omitted_legs']*FEE,2*len(subset))
        prop=cost['primary']['delta_micro']-cost['raw']['delta_micro']-fixed
        assert prop==Q(sum(gain(x,'raw')-gain(x,'primary')-FEE for w in subset
                           for x,r in zip(w.ratios,w.repeat) if r),2*len(subset))
        cost['primary_cost_terms_pp']=dict(raw=cost['raw']['delta_pp'],
                                           proportional_including_floors=pp(prop),fixed=pp(fixed))
        result[label]=cost
    whole=result['all']['primary']
    first=result['first']['primary']
    second=result['second']['primary']
    for key in ('original_pp','skip_pp','delta_pp'):
        assert whole[key]*whole['n']==first[key]*first['n']+second[key]*second['n']
    for mode in ('uniform','pair_half','half'):
        s=[x['controls'][mode] for x in (whole,first,second)]
        assert s[0]['excess_pp']*whole['n']==s[1]['excess_pp']*first['n']+s[2]['excess_pp']*second['n']
        assert s[0]['assignments']==s[1]['assignments']*s[2]['assignments']
    # Refit only the control in a best-start deletion. Never rewrite later labels.
    best=min(whole['best'])
    result['drop_best_refit']=decompose([w for w in weeks if w.i!=best],'primary')
    assert result['drop_best_refit']['delta_pp']==whole['drop_best_pp']
    return result


def challenge():
    # Six possible names per panel, preserving two scheduled warmups.
    codes = ['11','22','13','22','33','13','21','12','13','31']
    gains = [(480,0),(-320,-320),(960,0)]+[(0,0)]*5
    rows=[]
    for j in range(2,len(codes)):
        mask=tuple(int(codes[j][s] in (codes[j-1][s],codes[j-2][s])) for s in (0,1))
        w=Week(34+j,('A'+codes[j][0],'B'+codes[j][1]),mask,())
        rows.append((w,gains[j-2]))
    assert [sum(w.repeat) for w,_ in rows]==[1,2,1,1,0,1,1,0]
    for mode,wanted in [('uniform',15),('category',24),('pair',-10),('pair_half',-15)]:
        result,_=conditional(rows,mode)
        assert result['excess_micro']==wanted
        if mode!='uniform':
            exact_oracle(rows,result)
    deterministic = [(Week(9,('A','B'),(1,0),()),(3,1)),
                     (Week(14,('A','B'),(0,1),()),(1,-1))]
    law,_=conditional(deterministic,'pair')
    assert law['assignments']==2 and law['variance_micro2']==0 and law['excess_micro']==0
    assert exact_oracle(deterministic,law)['exact_ties']==2
    for model,flat in [('raw',0),('once',-1448),('primary',-9021),('stress',-13348)]:
        assert gain(Q(1),model)==flat


def audit():
    challenge()
    cut = read_cut()
    result={label:summarize(cut[label]) for label in PANELS}
    assert result['mixed']['exclusions']=={}
    assert result['ecosystem']['exclusions']=={
        'current':[47,48,50,51,52,56,57,60,61,64,75,76],
        'history':[49,53,54,58,59,62,63,65,66],
        'price':[67]}
    for name,n,delta,pair,finest,supported in (
            ('mixed',74,-1554337,233280,15552,26),
            ('ecosystem',52,1498612,42000,1440,19)):
        out=result[name]['all']['primary']
        assert out['n']==n and out['delta_micro']==Q(delta,2*n)
        assert out['controls']['pair']['assignments']==pair
        assert out['controls']['pair_half']['assignments']==finest
        assert out['controls']['pair_half']['overlap_rows']==supported
    return result


def concise(data):
    out={}
    for name,panel in data.items():
        x=panel['all']['primary']
        out[name]={k:x[k] for k in ('n','original_pp','skip_pp','delta_pp','side_counts',
                                   'telescope_pp','base','best','drop_best_pp')}
        out[name].update(
            variant_delta_pp={k:panel['all'][k]['delta_pp'] for k in factors},
            costs_pp=panel['all']['primary_cost_terms_pp'],
            hold={k:v for k,v in panel['hold'].items() if k!='by_name'},
            controls={k:{j:v for j,v in a.items() if j!='strata'} for k,a in x['controls'].items()},
            halves=[dict(n=panel[h]['primary']['n'],
                         delta=panel[h]['primary']['delta_pp'],
                         fine=panel[h]['primary']['controls']['pair_half']['excess_pp'])
                    for h in ('first','second')])
    return out


if __name__=='__main__':
    import sys
    if not __debug__:
        raise RuntimeError('keep assertions enabled')
    results=audit()
    if '--full' in sys.argv:
        print(json.dumps(results,default=str,indent=2))
    else:
        print(json.dumps(concise(results),default=float,indent=2))

