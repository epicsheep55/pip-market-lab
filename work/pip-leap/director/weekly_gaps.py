"""Post-result diagnostic of unavailable history. No inferred prices or replacement ledger."""
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from itertools import product
from math import prod
import json
ROOT=Path(__file__).resolve().parent
OBS='7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423'
LEDGER='c1a578f3d7835fcbffc02387fbdb86788fb888b5a5c5dcf9e7901693a8e07a75'
P=723662
def require(condition,message):
    if not condition:raise ValueError(message)
def read(name,digest):
    data=(ROOT/name).read_bytes()
    require(sha256(data).hexdigest()==digest,'release hash')
    return json.loads(data)
def candidates(hist,group,t):
    known=[]
    unknown=[]
    for symbol in group:
        x=hist[symbol][t-1]['open0']
        y=hist[symbol][t]['before']
        if None in (x,y):unknown.append(symbol)
        else:known.append((-F(y)/F(x),symbol))
    return tuple(sorted(unknown+([min(known)[1]] if known else [])))
def value(hist,symbol,t):
    x,y=(hist[symbol][j]['open1']for j in (t,t+1))
    if None in (x,y):return None
    sale=P*F(y)/F(x)*F(499,500)**2
    return int(sale)-P-6129
def linear(weights,values):
    ans=0
    for k,v in zip(weights,values,strict=True):
        if k and v is None:return None
        if k:ans+=k*v
    return ans

# Both effect values use four times the normalized gain in micros.
def impact(mask,values):
    m=sum(mask)
    return {'A':int(mask[0]),'B':int(mask[1]),'mixed':int(m==1),
            'skip':linear([-2*b for b in mask],values),
            'residual':linear([m-2*b for b in mask],values)}

def enumerate_steps(hist,choices):
    terms={}
    missing=set()
    for t in range(3,len(choices)):
        terms[t]={}
        for u,v,w in product(*choices[t-2:t+1]):
            mask=tuple(z in (a,b) for a,b,z in zip(u,v,w,strict=True))
            values=[value(hist,z,t)for z in w]
            for z,y,r in zip(w,values,mask,strict=True):
                if y is None:missing.add((t,z,r))
            terms[t][u,v,w]=impact(mask,values)
    return terms,sorted(missing)

def interval(choices,terms,subset,measure):
    ranges={}
    unresolved=[]
    for t in sorted(subset):
        scores=[r[measure]for r in terms[t].values()]
        if None in scores:
            unresolved.append(t)
        else:
            ranges[t]=[min(scores),max(scores)]
    # Numerical bounds are only computed on a single common set of supported terms.
    state={(a,b):(0,0,1)for a,b in product(choices[1],choices[2])}
    for t in range(3,len(choices)):
        nxt={}
        for (a,b),(low,high,paths) in state.items():
            for c in choices[t]:
                x=terms[t][a,b,c][measure] if t in ranges else 0
                k=b,c
                if k in nxt:
                    lo,hi,count=nxt[k]
                    nxt[k]=min(lo,low+x),max(hi,high+x),count+paths
                else:
                    nxt[k]=low+x,high+x,paths
        state=nxt
    require(sum(c for _,_,c in state.values())==prod(map(len,choices[1:])),'path loss')
    low=min(a for a,b,c in state.values())
    high=max(b for a,b,c in state.values())
    outer=[sum(bounds[0]for bounds in ranges.values()),sum(bounds[1]for bounds in ranges.values())]
    require(outer[0]<=low<=high<=outer[1],'outer bound violated')
    unit=4 if measure in ('skip','residual') else 1
    return dict(unsupported=unresolved,included=len(ranges),
                fixed=[t for t,r in ranges.items()if r[0]==r[1]],
                joint=[low/unit,high/unit],separate=[x/unit for x in outer])

def inspect(hist,ledger):
    names=sorted(hist)
    require(len(names)==6,'size')
    choices=[None]
    for t in range(1,77):
        possibilities=list(product(candidates(hist,names[:3],t),candidates(hist,names[3:],t)))
        choices.append(possibilities)
    terms,unknown=enumerate_steps(hist,choices)
    rows={r['i']:r for r in ledger['rows'] if r['i']>=3}
    included={t for t,r in rows.items()if r['status']=='priced'}
    omitted=set(rows)-included
    require(len(rows)==74,'missing schedule')
    for t,r in rows.items():
        require((r['status']=='history')==(len(terms[t])>1),'rank support changed')
    for field,summary in [('skip','effect'),('residual','excess')]:
        actual=sum(next(iter(terms[t].values()))[field]for t in included)
        require(F(actual,4*len(included))==F(ledger['controls']['primary'][summary]),'ledger conflict')
    bounds={key:interval(choices,terms,omitted,key) for key in ('A','B','mixed','skip','residual')}
    possible={t:sorted(set(str(r['A'])+str(r['B'])for r in terms[t].values()))for t in sorted(omitted)}
    return dict(symbolic_paths=prod(map(len,choices[1:])),excluded=sorted(omitted),
                repeat_masks=possible,unknown_price_by_repeat=unknown,diagnostics=bounds)
def tests():
    require(impact([0,0],[None,None])['skip']==0,'fresh')
    require(impact([1,1],[None,None])['residual']==0,'all repeat')
    require(impact([1,0],[20,None])['skip']==-40,'missing fresh')
    require(impact([1,0],[20,None])['residual'] is None,'unknown excess')
    require(impact([1,0],[None,5])['skip'] is None,'unknown skipped value')
    # At t3 and t4 opposite locally favorable choices conflict.
    choices=[None,[0],[0],[0,1],[1]]
    terms={3:{(0,0,x):{'A':x}for x in (0,1)},4:{(0,x,1):{'A':1-x}for x in (0,1)}}
    x=interval(choices,terms,{3,4},'A')
    require(x['joint']==[1,1] and x['separate']==[0,2],'impossible path')

if __name__=='__main__':
    tests()
    inputs=read('weekly-observations.json',OBS)
    result=read('weekly-results.json',LEDGER)
    require(result['source']==OBS,'inconsistent releases')
    report=dict(observations=OBS,source=LEDGER,
              note='Partial arithmetic only on excluded weeks. Repeat masks are A then B. Amounts are sums of normalized micro gains, not full-window estimates. Missing marks never receive a value.',
              panels={k:inspect(v,result['panels'][k])for k,v in inputs['raw'].items()})
    data=(json.dumps(report,indent=2)+'\n').encode()
    dest=ROOT/'weekly-gaps.json'
    if dest.exists():require(dest.read_bytes()==data,'previous diagnostic differs')
    else:
        with dest.open('xb')as f:f.write(data)
    print(sha256(data).hexdigest())
    print(report['panels']['ecosystem'])
