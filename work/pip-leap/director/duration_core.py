"""Independent arithmetic for the predeclared duration comparison.
Operates only on verified cells. A separate adapter enforces the source
clock, identity, receipt validity and digest requirements.
"""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product

STARTS=tuple(range(19,50))
TEAMS=tuple('majors networks scaling defi ai infrastructure gaming payments memes'.split())
HORIZONS=(0,2,11)
DISJOINT=(19,31,43)
ALLOWANCES=(20,0,50)
PROTOCOL='a1aba1ce25833877acfbb681d0ff185434ff352059729036c4efd8298185c35d'
PLAN='6f1401c257a05ac83329290ce5a8ea065268cdb766f4ec8d55702cc28067c267'


def require(check,why):
    if not check:raise ValueError(why)


@dataclass(frozen=True)
class Cell:
    start:int
    team:str
    state:str
    symbol:str|None=None
    quote:str|None=None
    votes:int|None=None
    ask:F|None=None
    bids:tuple=()
    minimum:F|None=None
    issues:tuple=()
    def __post_init__(self):
        require(type(self.start)is int and self.start in STARTS,'start outside scope')
        require(self.team in TEAMS and self.state in ('invalid','empty','leader'),'unknown team or status')
        require(type(self.bids)is tuple and type(self.issues)is tuple,'misplaced outcomes')
        if self.state!='leader':
            require(not self.bids and all(x is None for x in
                    (self.symbol,self.quote,self.votes,self.ask,self.minimum)),'a missing team has a price')
            return
        require(type(self.symbol)is str and type(self.quote)is str and self.quote and
                self.symbol.endswith(self.quote)and len(self.symbol)>len(self.quote),'identity')
        require(type(self.votes)is int and 10<=self.votes<=12,'score')
        require(type(self.ask)is F and self.ask>0,'bad exact ask')
        require(self.minimum is None or (type(self.minimum)is F and self.minimum>=0),'minimum')
        require(len(self.bids)==len(self.issues)==3,'missing horizon roles')
        for price,error in zip(self.bids,self.issues):
            if price is None:require(type(error)is str and error.strip(),'omission reason')
            else:require(type(price)is F and price>0 and error is None,'unverified bid')


def avg(values):
    a=list(values)
    return sum(a,F(0))/len(a)if a else None


def label(rate):
    return 'gain'if rate>0 else 'loss'if rate<0 else 'flat'


def affordability(cells):
    return Counter('unknown'if c.minimum is None else
                   'fits'if c.minimum<=F(82,100)else 'too_high'for c in cells)


def price_changes(c,bps):
    require(bps in ALLOWANCES and type(bps)is int,'unstated allowance')
    k=F(10000-bps,100)
    realized=tuple(None if v is None else k*v/c.ask-100 for v in c.bids)
    delta=None
    if realized[0]is not None and realized[2]is not None:
        delta=k*(c.bids[2]-c.bids[0])/c.ask
        assert realized[2]-realized[0]==delta
    return realized,delta


def matched(rows,bps):
    by_start={}
    transition=Counter()
    all_values=[[]for _ in range(3)]
    count=0
    for i,team_rows in rows.items():
        changes=[price_changes(c,bps)for c in team_rows]
        assert changes and all(None not in v for v,g in changes)
        for v,g in changes:
            count+=1
            transition[label(v[0])+'_to_'+label(v[2])]+=1
            for values,z in zip(all_values,v):values.append(z)
        by_start[i]=dict(net=tuple(avg(v[j]for v,g in changes)for j in range(3)),
                         delta=avg(g for v,g in changes),members=len(changes))
    net=tuple(avg(r['net'][j]for r in by_start.values())for j in range(3))
    delta=avg(r['delta']for r in by_start.values())
    omit=None
    if by_start:
        assert net[2]-net[0]==delta
        omit=min(by_start,key=lambda i:(-by_start[i]['delta'],i))
    without=avg(r['delta']for i,r in by_start.items()if i!=omit)
    disjoint={i:by_start.get(i)for i in DISJOINT}
    spaced=avg(x['delta']for x in disjoint.values()if x is not None)
    return dict(bps=bps,contributing_starts=len(by_start),leaders=count,
                by_start=by_start,net_versus_cash=net,long_minus_short=delta,
                signs=[Counter(map(label,z))for z in all_values],transitions=transition,
                omitted_start=omit,without_best=without,disjoint=disjoint,
                disjoint_supported=sum(x is not None for x in disjoint.values()),
                disjoint_delta=spaced)


def summarize(cells):
    index={}
    for c in cells:
        require(type(c)is Cell,'unexpected row type')
        key=(c.start,c.team)
        require(key not in index,'duplicate cell')
        index[key]=c
    require(set(index)==set(product(STARTS,TEAMS)),'not a 31 by 9 grid')
    marked={}
    matches={}
    leaders=[]
    rows=[]
    for i in STARTS:
        grid=[index[i,k]for k in TEAMS]
        offered=[c for c in grid if c.state=='leader']
        if any(c.state=='invalid' for c in grid):status='invalid'
        elif not offered:status='empty'
        elif any(None in c.bids for c in offered):status='incomplete'
        else:
            status='matched'
            matches[i]=offered
        marked[i]=status
        leaders.extend(offered)
        for c in offered:
            change={bps:price_changes(c,bps)for bps in ALLOWANCES}
            rows.append(dict(start=i,team=c.team,symbol=c.symbol,status=status,
                             issues=c.issues,results=change))
    outcome={bps:matched(matches,bps)for bps in ALLOWANCES}
    base=outcome[0]
    for bps,out in outcome.items():
        assert base['omitted_start']==out['omitted_start']
        for k in ['long_minus_short','without_best','disjoint_delta']:
            if base[k]is not None:assert out[k]==base[k]*F(10000-bps,10000)
    all_matched=[c for team in matches.values()for c in team]
    return dict(protocol=PROTOCOL,plan=PLAN,start_state=marked,starts=Counter(marked.values()),
                team_cells=Counter(x.state for x in index.values()),
                leaders=len(leaders),leaders_with_any_missing_bid=sum(None in c.bids for c in leaders),
                missing_by_offset={n:sum(c.bids[i]is None for c in leaders)
                                   for i,n in enumerate(HORIZONS)},
                minimum_all=affordability(leaders),minimum_matched=affordability(all_matched),
                matched=outcome,rows=rows)
