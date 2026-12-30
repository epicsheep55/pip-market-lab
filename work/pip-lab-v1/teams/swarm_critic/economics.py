"""PIP-232. Ordinary double-precision marginal and conditional probabilities.
No live or external input. The second implementation lives under math/.
"""
from functools import lru_cache
from math import comb, exp, expm1, fsum, log1p
from itertools import accumulate
from bisect import bisect_right
from random import Random

N=100
WEIGHTS=(1,10,100,1000,10000)
COSTS=(40,100)
SEED=232000000
REPS=80000
TAG=0.001
MEASURES=('tag_seen','top_tag','apparent_mean','apparent_positive','honest_mean',
          'honest_positive','false_start','tag_mean','tag_positive','fixed_mean',
          'fixed_positive','cutoff','guarded_positive','guarded_mean')
def require(expr,msg='contract'):
    if not expr: raise ValueError(msg)

def mass(p):
    vals=[comb(N,k)*p**k*(1-p)**(N-k) for k in range(N+1)]
    require(abs(fsum(vals)-1)<1e-12)
    return tuple(x/fsum(vals) for x in vals)
FAIR=mass(.5)
STRONG=mass(.7)

def maximum(pmf,n):
    """P(max=k) via difference of tails adjusted for cancellation."""
    require(n>0 and all(x>0 for x in pmf))
    a=[]
    for k,x in enumerate(pmf):
        right=fsum(pmf[k+1:])
        if right>=1:
            prob=(fsum(pmf[:k+1])**n)-(fsum(pmf[:k])**n)
        else:
            up=exp(n*log1p(-right))
            frac=x/(1-right)
            prob=up if frac>=1 else up*(-expm1(n*log1p(-frac)))
        a.append(prob)
    require(min(a)>=0 and abs(fsum(a)-1)<1e-10,'max law')
    return a

def visible_cutoff(n):
    return next(k for k in range(N+2)if n*fsum(FAIR[k:]) <= .05)
def payoff(k,m,c):
    return 4*k+m-250-c
def sign_gate(k,c):
    return fsum(FAIR[m]for m in range(N+1)if payoff(k,m,c)>0)
def mean_win(p,c):
    return p*400-200-c
def exact(n,plant,c):
    require(n in WEIGHTS and plant in (0,1)and c in COSTS)
    strong=STRONG if plant else FAIR
    mix=[x*TAG+y*(1-TAG)for x,y in zip(strong,FAIR)]
    law=maximum(mix,n)
    cut=visible_cutoff(n)
    # Once the maximum private count is known, its winner's tag has the
    # same posterior as any asset with that count. The lowest-index
    # tiebreaker does not depend on tags.
    posterior=[TAG*x/z for x,z in zip(strong,mix)]
    recent=[sign_gate(k,c)for k in range(N+1)]
    seen=-expm1(n*log1p(-TAG))
    ordinary_pos=fsum(x*y for x,y in zip(FAIR,recent))
    tagged_pos=fsum(x*y for x,y in zip(strong,recent))
    ordinary_mean=mean_win(.50,c)
    tagged_mean=mean_win(.70 if plant else .50,c)
    positive=[(1-v)*ordinary_pos+v*tagged_pos for v in posterior]
    profit=[(1-v)*ordinary_mean+v*tagged_mean for v in posterior]
    dot=lambda f:fsum(x*f(k) for k,x in enumerate(law))
    out=dict(tag_seen=seen,top_tag=dot(lambda k:posterior[k]),
             apparent_mean=dot(lambda k:payoff(k,50,c)),
             apparent_positive=dot(lambda k:recent[k]),
             honest_mean=dot(lambda k:profit[k]),
             honest_positive=dot(lambda k:positive[k]),
             false_start=dot(lambda k:recent[k]*(1-positive[k])),
             tag_mean=seen*tagged_mean, tag_positive=seen*tagged_pos,
             fixed_mean=(1-TAG)*ordinary_mean+TAG*tagged_mean,
             fixed_positive=(1-TAG)*ordinary_pos+TAG*tagged_pos,
             cutoff=cut,guarded_positive=dot(lambda k:positive[k]if k>=cut else 0),
             guarded_mean=dot(lambda k:profit[k]if k>=cut else 0))
    require(tuple(out)==MEASURES)
    return out

# The simulation skips generation of unobserved assets' private paths by
# drawing each subgroup's maximum directly. This independently samples
# the tag mixture and handles ties using a conditional occupancy draw.
def cumulative(pmf):
    a=list(accumulate(pmf))
    a=[min(x,1.) for x in a]
    a[-1]=1.
    return tuple(a)
CDFS=(cumulative(FAIR),cumulative(STRONG))
@lru_cache(maxsize=1024)
def cdfmax(n,strong):
    return tuple(x**n for x in CDFS[strong])
def choose_count(n,strong,k,rng):
    """Given a subgroup max k, sample how many members have k wins."""
    if n==1: return 1
    p=(STRONG if strong else FAIR)[k]/CDFS[strong][k]
    if p>=1: return n
    if n*p>=.4:
        while True:
            t=rng.binomialvariate(n,p)
            if t:return t
    # Small conditional occupancy. Direct inversion avoids a rare-event loop.
    nonzero=-expm1(n*log1p(-p))
    t=1
    part=n*p*(1-p)**(n-1)/nonzero
    u=rng.random()
    while u>=part and t<n:
        u-=part
        part*=((n-t)/(t+1))*(p/(1-p))
        t+=1
        if part==0: raise ArithmeticError('occupancy tail')
    return t

def sample_winner(n,t,planted,rng):
    a=bisect_right(cdfmax(n-t,0),rng.random())if n>t else -1
    b=bisect_right(cdfmax(t,planted),rng.random())if t else -1
    if a!=b:return max(a,b),b>a
    x=choose_count(n-t,0,a,rng)
    y=choose_count(t,planted,b,rng)
    return a,rng.randrange(x+y)<y

def simulate(n,planted,reps=REPS):
    rng=Random(SEED+2*n+planted)
    cut=visible_cutoff(n)
    totals={c:[0]*len(MEASURES) for c in COSTS}
    draw=lambda p:bisect_right(CDFS[p],rng.random())
    for _ in range(reps):
        t=rng.binomialvariate(n,TAG)
        k,tag=sample_winner(n,t,planted,rng)
        found=t>0
        m=draw(0)
        next_m=draw(0)
        last_top=draw(int(tag)*planted)
        first_tag=draw(planted)if found else 0
        fixed=draw(int(rng.randrange(n)<t)*planted)
        for c,ag in totals.items():
            old=payoff(k,m,c)
            new=payoff(last_top,next_m,c)
            marker=payoff(first_tag,next_m,c)if found else 0
            ordinary=payoff(fixed,next_m,c)
            filt=new if k>=cut else 0
            for i,v in enumerate((found,tag,old,old>0,new,new>0,old>0>=new,marker,marker>0,
                                  ordinary,ordinary>0,cut,filt>0,filt)):
                ag[i]+=v
    return {c:dict(zip(MEASURES,(x/reps for x in ag)))for c,ag in totals.items()}

def unique_count(listings,copies):
    require(type(listings)is int and listings>=1 and type(copies)is int and copies>=1)
    return (listings+copies-1)//copies

def literal(rows,shock,c):
    """Each listed alias consists of its parent ID, fixed tag, D wins and H wins."""
    require(rows and len(shock)==2)
    unique={}
    for ident,tag,d,h in rows:
        require(type(tag)is bool and all(type(v)is int and 0<=v<=100 for v in (d,h,*shock)))
        require(unique.setdefault(ident,(tag,d,h))==(tag,d,h),'conflicting alias')
    winner=max(unique,key=lambda x:unique[x][1])
    planned=next((x for x in unique if unique[x][0]),None)
    return (len(unique),winner,planned,payoff(unique[winner][1],shock[0],c),
            payoff(unique[winner][2],shock[1],c),max(payoff(h,shock[1],c)for _,d,h in unique.values()))
