"""Required unknown growth, conditional on press rankings. No realized decade value."""
from decimal import Decimal as D, getcontext
from collections import defaultdict
import csv,json,sys,hashlib
from pathlib import Path
getcontext().prec=58
ME=Path(__file__).resolve().parent
SRC=ME.parent/'teams'/'published_leaders'
SEED=D('40000')
GOAL=SEED+120*D('4000')
def need(x,reason):
    if not x:raise ValueError(reason)
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()
def documents():
    return [SRC/d/'Outcomes.csv'for d in ('early','middle','recent')]+[SRC/d for d in ('Register.csv','Fresh.csv','Carry.csv')]
def checked():
    t=defaultdict(dict)
    z={(int(x['year']),int(x['rank'])):x for x in csvrows(SRC/'Register.csv')}
    need(len(z)==50,'fifty slots')
    for path in documents()[:3]:
        for x in csvrows(path):
            year=int(x['signal_year'])+1
            k=year,int(x['rank'])
            member=z.pop(k)
            name=x['ticker']
            need(member['ticker']==name and member['method']==x['method'],'identity')
            if x['method']=='missing':
                need(year in (2016,2023)and not name,'unexpected gap')
                continue
            need(year not in (2016,2023)and name and name not in t[year],'date')
            if x['method']=='annual':
                change=D(1)+D(x['percent'])/100
            else:
                need(x['method']in('ratio','graph'),'ratio')
                change=D(x['end'])/D(x['start'])
            need(abs(100*(change-1)-D(member['pct']))<=D('0.00000051'),'factor')
            t[year][name]=change
    need(not z and set(t)==(set(range(2017,2023))|{2024,2025})and all(len(v)==5 for v in t.values()),'gaps')
    return t

def rule(year,rate,drop):
    # Each segment is A times its opening balance plus B. The two fees are distinct.
    omit=min(year,key=lambda n:(-year[n],n))if drop else None
    multiples=sum(v for k,v in year.items() if k!=omit)*(1-rate)/(1+rate)
    return (multiples+int(drop))/5,-multiples-(5-int(drop)),omit
def value(pair,opening):
    return pair[0]*opening+pair[1]
def combine(a,b):
    return (b[0]*a[0],b[0]*a[1]+b[1])

def pct(mult):
    return str(((mult-1)*100).quantize(D('.00000001')))
def money(x):
    return str(x.quantize(D('.01')))
def compare(tag,rate,drop,t):
    fields='without_best'if drop else 'basket'
    ledgers=[{int(x['year']):x for x in csvrows(SRC/p)if x['cost']==tag} for p in ('Fresh.csv','Carry.csv')]
    need(all(not part[k][fields] for k in (2016,2023)for part in ledgers),'gap filled')
    annual={y:rule(m,rate,drop)for y,m in t.items()}
    winners=[]
    lines=[]
    for years in (range(2017,2023),range(2024,2026)):
        u=(D(1),D(0))
        for y in years:
            equation=annual[y]
            u=combine(u,equation)
            for leg,z in zip(ledgers,(equation,u),strict=True):
                need(abs(value(z,SEED)-D(leg[y][fields]))<D('.000001'),'check '+str(y))
                if drop:need(equation[2]==leg[y]['omitted'],'omission')
            winners.append(value(equation,SEED)/SEED)
        lines.append(u)
    (a,b),(c,d)=lines
    need(min(a,c)>0 and max(b,d)<0,'slopes')
    target=(GOAL-d)/c
    same=((b*b+4*a*SEED*target).sqrt()-b)/(2*a*SEED)
    def check(x,y):
        need(min(x,y)>0 and abs((a*SEED*x+b)*y-target)<D('1e-40'),'boundary')
        smallest=None
        for years,first in ((range(2017,2023),SEED*x),(range(2024,2026),target)):
            p=first
            for yr in years:
                invested=(p/5-1)/(1+rate)
                smallest=invested if smallest is None else min(invested,smallest)
                p=value(annual[yr],p)
        if smallest<25:return None
        return dict(first_net_pct=pct(x),second_net_pct=pct(y),min_ticket=money(smallest))

    return dict(charges=tag,without_top=drop,observed_standalone_segments=[money(value(v,SEED))for v in lines],
                best_observed_pct=pct(max(winners)),equal=check(same,same),exceeds_best=same>max(winners),
                first_given=[check(D(i)/100,target/(a*SEED*i/100+b))for i in range(50,201,25)],
                second_given=[check((target*100/i-b)/(a*SEED),D(i)/100)for i in (75,100)])
def encode(z):
    return (json.dumps(z,sort_keys=True,indent=2)+'\n').encode('utf-8')
if __name__=='__main__':
    need(sys.version_info[:2]==(3,12)and sys.flags.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated,'python')
    prior={str(p.relative_to(ME.parents[0]).as_posix()):sha(p) for p in [Path(__file__).resolve(),ME/'Plan.md',*documents()]}
    op=sys.argv[1:]
    f=ME/'Prior.json'
    if op==['lock']:
        with f.open('xb')as out:out.write(encode(prior))
        print(sha(f))
        raise SystemExit(0)
    need(op in (['run'],['check'])and encode(prior)==f.read_bytes(),'inputs')
    mapped=checked()
    settings=[compare(name,rate,d,mapped)for name,rate in (('standard',D('.0005')),('higher',D('.002')))for d in (False,True)]
    output=encode(dict(hashes=sha(f),requirement=str(GOAL),years_missing=[2016,2023],cases=settings))
    record=ME/'Conditions.json'
    if op==['run']:
        with record.open('xb')as out:out.write(output)
    need(record.read_bytes()==output,'consistency')
    print(sha(record))
    for c in settings:
        print(c['charges'],c['without_top'],c['equal']['first_net_pct'],c['best_observed_pct'],c['first_given'][2]['second_net_pct'])
