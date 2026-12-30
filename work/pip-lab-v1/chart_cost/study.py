"""PIP-110: a conditional hurdle, never an exit quote or an execution path."""
from pathlib import Path
from hashlib import sha256
from importlib.util import spec_from_file_location,module_from_spec
from fractions import Fraction as F
from math import floor
from itertools import product
import time,sys,json
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
FIXED={'approval_path/run.py':'5892c66b0400ffa1cc86e30b67c1ba46c2dcfec40abb7adcd2e5bd21c56d3c27',
 'approval_path/path.py':'758f823d7e28f3b6853fa62f121c4996564cd36bf7cda23e930b13343aaae56b',
 'entry_clock/boundary3/scratch/live/admission.py':'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea',
 'teams/approval_chart_review/compare.py':'6ea5fa1a1af57d538f55d0b1be06246d41f43b4f1d631e655acf6f4773a50b5e',
 'teams/chart_hurdle/compare.py':'be45f3fb7791cfebfaa54a30c297d8d4daa8226615906ceae0bddfbf7d99cff7'}
AP='ab0b3dc19e5f0d4d8c79e4594c0b0a89d511cd342238e2df1365c7cf9c29eaf8'
def need(condition):
    if not condition:raise ValueError('hurdle conflict')
def sha(b):return sha256(b).hexdigest()
def read(p):
    need(p==p.resolve() and p.is_relative_to(LAB) and p.is_file() and p.stat().st_size<=2_000_000)
    return p.read_bytes()
def fixed(n):
    b=read(LAB/n);need(sha(b)==FIXED[n]);return b
def load(n,id):
    fixed(n)
    s=spec_from_file_location(id,LAB/n);m=module_from_spec(s);s.loader.exec_module(m)
    return m
for f in FIXED:fixed(f)
parent=load('approval_path/run.py','price_period')
ref_select=load('teams/approval_chart_review/compare.py','independent_chart').select
ref_class=load('teams/chart_hurdle/compare.py','independent_prices').classify
base,method,prices=parent.base,parent.method,parent.prices
day=parent.day;enc=day.reader.enc
def spec():
    for n in FIXED:fixed(n)
    parent.verify(AP)
    return dict(parent=AP,sources=FIXED,local={n:sha(read(HERE/n))for n in ('Plan.md','study.py','tests.py')})
def put(name,obj):
    target=HERE/name
    need(target.parent==HERE and target==target.resolve())
    b=(json.dumps(obj,allow_nan=False,sort_keys=True,indent=2)+'\n').encode()
    if not target.exists():
        with target.open('xb')as f:f.write(b)
    need(read(target)==b);return sha(b)
def verify(pin):
    z=day.confirmed(HERE/'Design.json',pin)
    need(type(z['stamp'])is int and z['stamp']<parent.WINDOWS[2][0] and z['method']==spec())
BYTES=dict(none=0,target=298,tracker=516,bridge=591,both=809)
M=dict(marks=F(1),bands=F(103,100)**2,drift=F(103,100)**2/F(97,100))
FEE=3000
LOW=420000;HIGH=820000
SAMPLES=420000,620000,820000
MOVE=F(1007,1000)
STATES='missing_chart missing_input opening short above'.split()
GROUPS='first repeat all'.split()
SLICES='any at_least_07'.split()
def setup_cost(setup):return F(BYTES[setup]*2575*60,1000)
def maximum(proposal,setup):
    need(type(proposal)is int and LOW<=proposal<=HIGH)
    start_fee=FEE+setup_cost(setup)
    p=min(proposal,floor(HIGH-start_fee))
    if (p<LOW or 97*p<=85*(p+start_fee)+100*FEE or 5*p<200*FEE):return None
    return p
def minimum_ratio(p,setup,mode):
    return F(p+floor(setup_cost(setup)+2*FEE)+1,p)/M[mode]
def classify(proposal,setup,ratio,mode):
    need(type(ratio)is F and ratio>0)
    p=maximum(proposal,setup)
    if p is None:
        answer='opening'
    else:
        answer='above' if ratio>=minimum_ratio(p,setup,mode)else 'short'
        room=floor(F(p)*ratio*M[mode])-p-setup_cost(setup)-2*FEE
        need((answer=='above')==(room>0))
    need(ref_class(proposal,setup,ratio.numerator,ratio.denominator,mode)==answer)
    return answer
def thresholds():
    examples={}
    for num in SAMPLES:
        group=examples[str(num)]={}
        for code in BYTES:
            p=maximum(num,code)
            d=group[code]=dict(largest=p,setup=str(setup_cost(code)),cases={})
            for mode in M:
                t=minimum_ratio(p,code,mode) if p is not None else None
                answer=classify(num,code,MOVE,mode)
                d['cases'][mode]=dict(ratio=str(t)if t is not None else None,
                    at_07=answer,margin_at_07_micro=str(floor(p*MOVE*M[mode])-p-2*FEE-setup_cost(code))if p else None)
    return examples
def report_thresholds(pin):
    verify(pin)
    data=thresholds()
    verify(pin)
    print('thresholds',put('Thresholds.json',dict(method=pin,proposals=data)))
    for k,v in data['820000'].items():
        print(k,v['largest'],v['cases']['marks'],[v['cases'][m]['at_07']for m in M])
def price_ratio(rows,a,lo,hi):
    reason,b=method.follow(rows,a,lo,hi)
    ratio=None
    code=method.mark(a,b)if b is not None else 'unavailable'
    found=ref_select(rows,a,lo,hi)
    if code in method.RATES:
        ratio=F(str(b['observed']['price']))/F(str(a['observed']['price']))
        need(found is not None and rows[found[0]] is b and (ratio.numerator,ratio.denominator)==found[1:])
        need((ratio>=MOVE)==(code in method.GAINS))
    else:need(found is None)
    return ratio
def decision(a,ratio):
    if ratio is None:return None,'missing_chart'
    proposal=a.get('proposed')
    if a['quote_kind']!='bound' or type(proposal)is not int or not LOW<=proposal<=HIGH:
        return None,'missing_input'
    need(a['lot']['entry']==proposal and not a['lot']['par'])
    return proposal,None
def empty():
    return {s:{m:dict.fromkeys(STATES,0)for m in M}for s in BYTES}
def whole(c):return sum(c.values())
def groups(selected):
    counts=empty()
    for a,ratio in selected:
        p,fail=decision(a,ratio)
        for setup,mode in product(BYTES,M):
            outcome=fail or classify(p,setup,ratio,mode)
            counts[setup][mode][outcome]+=1
    return counts
def combine(a,b):
    if type(a)is int and type(b)is int:return a+b
    need(type(a)is type(b)is dict and a.keys()==b.keys())
    return {k:combine(x,b[k])for k,x in a.items()}
def inputs(i,ref):
    need(type(i)is int and 0<=i<=6)
    start,end=parent.WINDOWS[i];through=end+3600
    need(time.time()>=through+30)
    original=day.confirmed(parent.HERE/f'Block-{i}.json',ref)
    need(original==dict(pin=AP,index=i,start=start,end=end,through=through,result=original['result']))
    parent.validate(original['result'])
    reader=day.gate.visits()
    decode=reader.parse;assets=base.constants()
    reader.parse=lambda raw:prices.decorate(raw,lambda v:base.lot.item(decode,v),assets)
    raw,bad=reader.source(start,through)
    visits,audit=base.lot.prepare(reader,raw,bad,start,through)
    need(enc(method.summary(prices,visits,start,end,audit))==enc(original['result']))
    return visits,original
def calculate(visits,original):
    result={}
    for tag,(lo,hi)in method.LIMITS.items():
        seen={g:[]for g in GROUPS}
        for rows in visits.values():
            repeated=False
            for a in rows:
                if not (original['start']<=a['at']<original['end']and a['approved']):continue
                ratio=price_ratio(rows,a,lo,hi)
                seen['repeat' if repeated else 'first'].append((a,ratio))
                seen['all'].append((a,ratio))
                repeated=True
        val=result[tag]={}
        for g,pairs in seen.items():
            valid=[(a,q)for a,q in pairs if q is not None and q>=MOVE]
            val[g]=dict(any=groups(pairs),at_least_07=groups(valid))
    validate(result,original['result'])
    return result
def validate(result,earlier):
    need(set(result)==set(method.LIMITS))
    for tag,section in result.items():
        need(set(section)==set(GROUPS))
        need(enc(section['all'])==enc(combine(section['first'],section['repeat'])))
        for g,sets in section.items():
            need(set(sets)==set(SLICES))
            ref=earlier[tag][g]['chart']
            total=sum(ref.values());priced=sum(ref.get(k,0)for k in method.RATES)
            gained=sum(ref.get(k,0)for k in method.GAINS)
            for name,case in sets.items():
                need(set(case)==set(BYTES))
                for code,rows in case.items():
                    need(set(rows)==set(M))
                    for mode,v in rows.items():
                        need(set(v)==set(STATES) and all(type(n)is int and n>=0 for n in v.values()))
                        need(whole(v)==(total if name=='any'else gained))
                        need(v['missing_chart']==(total-priced if name=='any'else 0))
                        for item in ('missing_chart','missing_input','opening'):
                            need(v[item]==rows['marks'][item])
                        for item in STATES:
                            need(v[item]<=sets['any'][code][mode][item])
                    need(rows['marks']['above']<=rows['bands']['above']<=rows['drift']['above'])
def show(data):
    for lag,z in data.items():
        print(lag,'missing/unknown/opening/short/above by assumption')
        for k,t in z['all']['any'].items():
            print(k,[t['marks'][j]for j in STATES],'above in sensitivities',t['bands']['above'],t['drift']['above'],'at least .7%',whole(z['all']['at_least_07'][k]['marks']))
def collect(pin,i,ref):
    verify(pin)
    visits,original=inputs(i,ref)
    data=calculate(visits,original)
    verify(pin)
    h=put(f'Block-{i}.json',dict(pin=pin,parent=ref,index=i,counts=data))
    print('hurdle',i,h)
    show(data)
def totals(pin,hashes):
    verify(pin);need(len(hashes)in (2,4,7))
    periods=[];summary={};original={}
    for i,both in enumerate(hashes):
        ref,child=both.split('/')
        earlier=day.confirmed(parent.HERE/f'Block-{i}.json',ref)
        part=day.confirmed(HERE/f'Block-{i}.json',child)
        need(earlier['pin']==AP and earlier['index']==i)
        need(part==dict(index=i,parent=ref,pin=pin,counts=part['counts']))
        q=earlier['result'];z=part['counts'];parent.validate(q);validate(z,q)
        key='early' if i<2 else 'new'
        original[key]=q if key not in original else method.plus(original[key],q)
        summary[key]=z if key not in summary else combine(summary[key],z)
        periods.append(dict(parent=ref,result=child))
    for k in summary:validate(summary[k],original[k])
    verify(pin)
    print('summary',len(hashes),put(f'Through-{len(hashes)-1}.json',dict(pin=pin,parts=periods,result=summary)))
    show(summary['new'if 'new'in summary else'early'])
def main(args):
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12))
    if args==['seal']:
        stamp=int(time.time());need(stamp<parent.WINDOWS[2][0] and not(HERE/'Design.json').exists())
        print('frozen',put('Design.json',dict(stamp=stamp,method=spec())));return
    op,pin,*extra=args
    if op=='fixed'and not extra:report_thresholds(pin)
    elif op=='take'and len(extra)==2:collect(pin,int(extra[0]),extra[1])
    elif op=='total':totals(pin,extra)
    else:need(False)
if __name__=='__main__':
    try:main(sys.argv[1:])
    except Exception:raise SystemExit('Result withheld. Check the frozen calculation and public source.')
