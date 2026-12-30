"""Compact annual coverage distributions. Private study, no publication of market input."""
from pathlib import Path
import csv,sys,json,collections,math
from decimal import Decimal as D
from itertools import product
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
from engine import keep,packed,demand,sha,fingerprint,TAGS,TERMS,GROW,YEARS,PAY,POLICY,HEADER
def cohort_key(r):
    return '|'.join(r[k]for k in HEADER[:6])
def data():
    f=F/'Cases.csv'
    demand(sha(f)=='55a4eb6b64fa7f051901060620dbe9a303253459cc79efefdafff02969a66cfc','ledger pin')
    demand(sha(F/'Seal.json')=='5c839368cf0fef4d67ee86ccc8133545041990f31bc63afd1e8c9f8724315d07' and
        fingerprint()==json.loads((F/'Seal.json').read_bytes())['inputs'],'input pins')
    result=collections.defaultdict(list);better=equal=weaker=0
    with f.open('r',encoding='ascii',newline='')as fd:
        d=csv.DictReader(fd);demand(d.fieldnames==HEADER,'header')
        for r in d:
            k=cohort_key(r)
            yr,start,end,removed=map(int,(r['start'],r['years'],r['spend'],r['removed']or 0))
            cap=D(r['capital']);principal=int(r['principal'])
            demand(cap.is_finite()and cap>0 and principal==40000+12*start*int(r['saving']),'funding')
            demand((r['path']=='observed'and not removed)or(r['path']=='replace'and yr<=removed<yr+start),'stress')
            ceilings=[int(r[k]) if r[k]else None for k in POLICY]
            demand(ceilings[0]is not None and all(c is None or c>=0 for c in ceilings),'amount')
            if removed:
                base=result[k.replace('|replace|','|observed|')][-1]
                demand(base[0]==yr,'cohort timing')
                if cap==base[1]:equal+=1
                elif cap<base[1]:weaker+=1
                else:better+=1
            result[k].append((yr,cap,*ceilings))
    expected={(x,c,k,m,n,a)for x,c,k,m,n,a in product(TAGS,TERMS,('observed','replace'),GROW,YEARS,PAY)}
    for parts in expected:
        s='|'.join(map(str,parts))
        demand([x[0]for x in result[s]]==list(range(1928,2025-parts[3]-parts[4])),'missing cohort')
    demand(len(result)==len(expected)==800 and sum(map(len,result.values()))==52800,'grid')
    return result,dict(raised_capital=better,lowered_capital=weaker,unchanged=equal)
def rank(values,k=2):
    demand(values and k in (1,2,3),'quartiles')
    return sorted(values)[(len(values)*k+3)//4-1]
def select(values,window,m,n):
    if window=='all':return values
    if window=='common':return [r for r in values if r[0]<=1974]
    if window=='separate':return values[::m+n]
    if window=='late':return [r for r in values if r[0]>=1958]
    raise ValueError('window')
def metrics(values):
    result={'n':len(values),'first':values[0][0],'last':values[-1][0],'cap':int((rank([v[1]for v in values])*100).to_integral_value())}
    for j,t in enumerate(POLICY,2):
        valid=[v[j]for v in values if v[j]is not None]
        usable=[v[j]or 0 for v in values]
        key={'q':[rank(usable,k)for k in (1,2,3)],'nulls':len(values)-len(valid),
            'full':[sum(x>=limit for x in valid)for limit in (400000,300000,200000)],
            'minmax':[min(usable),max(usable)]}
        result[t]=key
    return result
def report():
    result,diagnostic=data()
    inputs={k:sha(F/k)for k in ('Seal.json','Receipt.json','Cases.csv','summary.py')}
    grid={}
    for k,values in result.items():
        m,n=map(int,k.split('|')[3:5])
        grid[k]={opt:metrics(select(values,opt,m,n))for opt in ('all','common','separate','late')}
        demand(grid[k]['common']['n']==47 and grid[k]['separate']['n']==96//(m+n),'conditioning')
    case={'task':'PIP-283','mode':'hypothetical annual payments only','pins':inputs,
        'unit':'cents, constant US purchasing power at launch, before taxes','sensitivity':diagnostic,
        'grid':grid}
    return case
if __name__=='__main__':
    demand(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12),'isolation')
    r=report()
    keep(F/'Summary.json',packed(r))
    print(r['sensitivity'],len(r['grid']),sha(F/'Summary.json'))
    print(r['grid']['Balanced|Base|observed|15|10|1000']['all'])
