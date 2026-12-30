"""Exact subset comparison for PIP-130. Local derived evidence only, no sockets or externally tradable objects."""
import sys,json,csv,hashlib,itertools
from pathlib import Path
from fractions import Fraction as F
from decimal import Decimal as D, getcontext, ROUND_HALF_UP
from statistics import median
from bisect import bisect_left,bisect_right
from datetime import date
getcontext().prec=56
ROOT=Path(__file__).resolve().parent
LAB=ROOT.parent
HOME=LAB/'teams'/'december_three'
EARLY=LAB/'teams'/'published_leaders'
METHODS=[EARLY/k/'Outcomes.csv' for k in ('early','middle','recent')]+[HOME/k/'Outcomes.csv' for k in ('first','second')]
REFS=[HOME/'Register.csv',HOME/'Annual.csv',HOME/'Plan.md',HOME/'Freeze.json',EARLY/'Plan.md']
FIXED=[''.join(map(str,k))for k in itertools.combinations(range(1,6),3)]
TOP=FIXED[0]
YEARS=list(range(2016,2026))
AMOUNT=F(40000)
COSTS={'standard':F(5,10000),'higher':F(20,10000)}
def require(a,tag):
    if not a:raise ValueError(tag)
def dec(x,n=2):
    return str((D(x.numerator)/D(x.denominator)).quantize(D(1).scaleb(-n),rounding=ROUND_HALF_UP))
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def encode(x):
    return (json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
def read(p):
    with p.open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def roster():
    regs={(int(a['year']),int(a['rank'])):a for a in read(HOME/'Register.csv')}
    require(len(regs)==46,'roster')
    book={y:{}for y in YEARS}
    for src in METHODS:
        for m in read(src):
            y=int(m['signal_year'])+1
            r=int(m['rank'])
            if m['method']=='missing':
                require(src in METHODS[:3] and y in (2016,2023) and not m['ticker'],'unexpected gap')
                continue
            ref=regs.pop((y,r))
            require(m['ticker']==ref['ticker']and m['ticker'] and m['method']==ref['method'],'ticker')
            require(date.fromisoformat(ref['published'])<date.fromisoformat(ref['start'])<date.fromisoformat(ref['end']),'dates')
            if m['method']=='annual':
                gross=1+F(m['percent'])/100
            else:
                require(m['method']in ('graph','ratio'),'method')
                gross=F(m['end'])/F(m['start'])
            require(abs((gross-1)*100-F(ref['pct']))<=F(1,10**9)and gross>0,'marks')
            book[y][r]=gross
    require(not regs,'all used')
    for y,g in book.items():require(sorted(g)==list(range(1,4 if y in (2016,2023)else 6)),'ranks')
    return book

ID=(F(1),F(0))
def act(p,x):
    return p[0]*x+p[1]
def next_line(a,b):
    return (a[0]*b[0],b[0]*a[1]+b[1])
def year(items,fee):
    # With k purchased tickets, the end is (B−k) × mean_after_variable_costs − k.
    n=len(items)
    a=sum(items)*(1-fee)/(1+fee)/n
    return (a,-n*(1+a))
def choose(g,rate):
    return {name:year([g[int(j)]for j in name],rate)for name in (FIXED if len(g)==5 else [TOP])}
def combinations(operators):
    combined=[ID]
    for line in operators:
        combined=[next_line(prev,new)for prev in combined for new in line.values()]
    return combined
def counts(sorted_starts,rests,bound):
    lo=0
    eq=0
    for a,b in rests:
        point=(bound-b)/a
        k=bisect_left(sorted_starts,point)
        lo+=k
        if k<len(sorted_starts)and sorted_starts[k]==point:eq+=bisect_right(sorted_starts,point)-k
    return dict(below=lo,at=eq,above=len(sorted_starts)*len(rests)-lo-eq)
def mid(sorted_starts,rests):
    if len(rests)==1:
        return act(rests[0],median(sorted_starts))
    # Only use floats to narrow the range of possible prices. Recover both exact
    # dollar order statistics in that band. Stop if either cannot be identified.
    n=len(sorted_starts)*len(rests)
    half=n//2
    quick=[float(y)for y in sorted_starts]
    aft=[(float(a),float(b))for a,b in rests]
    left=0.
    right=max(a*quick[-1]+b for a,b in aft)+1.
    for _ in range(39):
        c=(left+right)/2
        if sum(bisect_right(quick,(c-b)/a)for a,b in aft)>=half:right=c
        else:left=c
    for tolerance in (1,10,100):
        s=F(left)-tolerance
        t=F(right)+tolerance
        skipped=0
        possible=[]
        for a,b in rests:
            i=bisect_left(sorted_starts,(s-b)/a)
            j=bisect_right(sorted_starts,(t-b)/a)
            skipped+=i
            possible.extend(a*x+b for x in sorted_starts[i:j])
        k=half-skipped
        if 0<k<len(possible):
            possible.sort()
            return (possible[k-1]+possible[k])/2
    raise ValueError('median range')

def evaluate(book,rate,dates):
    n=len(dates)
    goal=AMOUNT+n*48000
    fixed={k:AMOUNT for k in FIXED}
    low=average=all_names=AMOUNT
    states=[]
    minimum=AMOUNT
    for y in dates:
        k=choose(book[y],rate)
        states.append(k)
        discounted=(low/3-1)/(1+rate)
        diversified=(all_names/len(book[y])-1)/(1+rate)
        minimum=min(minimum,discounted,diversified)
        require(minimum>=25,'minimum ticket')
        for r in FIXED:
            fixed[r]=act(k.get(r,k[TOP]),fixed[r])
        low=min(act(z,low)for z in k.values())
        require(low>=0,'sales')
        average=sum(act(z,average)for z in k.values())/len(k)
        all_names=act(year(list(book[y].values()),rate),all_names)
    first=sorted(act(q,AMOUNT)for q in combinations(states[:5]))
    last=combinations(states[5:])
    cases=len(first)*len(last)
    require(len(first)==10000 and cases==10**(4*n//5),'calendar')
    first_mean=sum(first)/len(first)
    split_mean=sum(act(p,first_mean)for p in last)/len(last)
    require(average==split_mean,'mean')
    require(average>=all_names,'fees')
    best=fixed[TOP]
    stat=counts(first,last,best)
    target=counts(first,last,goal)
    typical=mid(first,last)
    require(stat['at']>=1 and (best>typical)==(stat['below']>=cases//2) and (best<typical)==(stat['above']>=cases//2),'comparison')
    fixmid=median(fixed.values())
    return dict(start=dates[0],finish=dates[-1],target=int(goal),top=dec(best),average=dec(average),median=dec(typical),
        others=stat,hurdle=target,qualifying=target['at']+target['above'],positions=cases,
        full=dec(all_names),fee_difference=dec(average-all_names),minimum=dec(minimum),floor=dec(low),
        fixed_results={k:dec(v)for k,v in fixed.items()},fixed_middle=dec(fixmid),
        fixed_place=1+sum(v>best for v in fixed.values()),fixed_hits=sum(v>=goal for v in fixed.values()),
        above_middle=best>typical and best>fixmid,passed=best>=goal)

def synthetic():
    # Exhaustive small example with ties and nonzero fees.
    seq=[{k:year([F(7+q,10),F(6+i,10),F(13-i,10)],COSTS['standard'])
          for q,k in enumerate(('a','b','c'))}for i in range(4)]
    ss=sorted(act(g,AMOUNT)for g in combinations(seq[:2]))
    zz=combinations(seq[2:])
    exits=sorted(act(g,AMOUNT)for g in combinations(seq))
    for limit in set(exits)|{AMOUNT,min(exits)-1,max(exits)+1}:
        rows=counts(ss,zz,limit)
        require(tuple(rows.values())==(sum(v<limit for v in exits),exits.count(limit),sum(v>limit for v in exits)),'ties')
    require(mid(ss+[],zz+zz)==median(exits),'double example')
    require(counts([AMOUNT,AMOUNT],[ID],AMOUNT)['at']==2,'exact ties')
    require(mid([AMOUNT,AMOUNT],[ID])==AMOUNT,'median')
    require(mid([F(1),F(1)],[ID,(F(1),F(15))])==F('8.5'),'sparse median')
    for fn in (F('.0005'),F('.002')):
        for ticket in (F(24000),F(99999)):
            marks=(F('1.12'),F(2),F('.91'))
            total=sum(((ticket/3-1)/(1+fn))*e*(1-fn)-1 for e in marks)
            require(total==act(year(marks,fn),ticket),'fees')
def process():
    book=roster()
    source=read(HOME/'Annual.csv')
    records={}
    for tag,rate in COSTS.items():
        records[tag]=rows=[evaluate(book,rate,window)for window in (YEARS[:5],YEARS[5:],YEARS)]
        ref=[r for r in source if r['mode']=='carry'and r['cost']==tag and r['rule']=='three']
        require(len(ref)==10 and all(rows[i]['top']==dec(F(ref[j]['end']))for i,j in ((0,4),(2,9))),'team balance')
    return dict(hash=digest(ROOT/'Inputs.json'),promotion=False,controls=records,
      upper_half_all=all(q['above_middle']for c in records.values()for q in c),
      meets_every_target=all(q['passed']for c in records.values()for q in c))

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site,'Python 3.12 -B -I -S')
    choice=sys.argv[1:]
    synthetic()
    if choice==['test']:
        print('Synthetic costs, exact ties and medians verified')
        raise SystemExit
    data=[ROOT/'Plan.md',Path(__file__).resolve(),*METHODS,*REFS]
    key=encode({x.relative_to(LAB).as_posix():digest(x) for x in data})
    lock=ROOT/'Inputs.json'
    if choice==['lock']:
        roster()
        with lock.open('xb')as f:f.write(key)
        print(digest(lock))
        raise SystemExit
    require(choice in (['run'],['check'])and lock.read_bytes()==key,'operation')
    evidence=process()
    report=ROOT/'Results.json'
    if choice==['run']:
        with report.open('xb')as f:f.write(encode(evidence))
    require(encode(evidence)==report.read_bytes(),'changed replay')
    print(digest(report))
    for method,rows in evidence['controls'].items():
        for v in rows:
            print(method,v['start'],v['finish'],v['top'],v['median'],v['others'],v['qualifying'],v['fixed_place'],v['fixed_hits'])
