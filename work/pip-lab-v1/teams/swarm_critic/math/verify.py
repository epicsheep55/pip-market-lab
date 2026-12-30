"""Independent synthetic winner law via ordered segments. No lead output or code imported."""
import csv,io,sys
from decimal import Decimal as D,localcontext
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from law import binom,best,normalized,product_weighted,require
from bind import verified,output,encode

KIND=('n','planted','cost')
KEYS=('tag_seen','top_tag','apparent_mean','apparent_positive','honest_mean','honest_positive',
      'false_start','tag_mean','tag_positive','fixed_mean','fixed_positive','cutoff','guarded_positive','guarded_mean')
TOL=D('1e-55')
ZERO=D(0)
ONE=D(1)

def then(a,b):
    """Right segment can win on k only if all of the left segment was strictly below k."""
    l,w,u,t=a
    x,y,v,r=b
    return (l*x,w*y,u*y+l*v,t*y+l*r)

def repeated(item,n):
    require(type(n)is int and n>0,'width')
    accum=(ONE,ONE,ZERO,ZERO)
    while n:
        if n%2:
            accum=then(accum,item)
        n//=2
        item=then(item,item)
    return accum

def histogram(n,p0,p1,tag):
    """Independent segments with an identical tag prior, private win laws differ by tag."""
    require(0<tag<1 and len(p1)==len(p0),'histogram')
    prev=ZERO
    rows=[]
    for q0,q1 in zip(p0,p1):
        a=q0*(1-tag)
        b=q1*tag
        after=prev+a+b
        # clip last cumulative mass only to counter Decimal accumulation
        if len(rows)==len(p0)-1:
            require(abs(after-ONE)<TOL,'input probability')
            after=ONE
        lo,weak,untagged,tagged=repeated((prev,after,a,b),n)
        require(min(lo,weak,untagged,tagged)>=0 and abs(weak-lo-untagged-tagged)<TOL,'indexed winner')
        rows.append((untagged,tagged))
        prev=after
    require(abs(sum(x+y for x,y in rows)-1)<TOL,'maximum normalization')
    return rows

def critical(n,mass):
    p,q=mass
    remaining=q
    for k,v in enumerate(p+[0]):
        if 20*n*remaining<=q:
            return k
        remaining-=v
    raise ArithmeticError('missing cutoff')

def positive(k,cost,shock):
    """Strictly positive, including common sign for each observation."""
    count,total=shock
    threshold=251+cost-4*k
    return D(sum(count[max(0,threshold):]))/total

def compute(n,planted,cost):
    common=binom(100,1,2)
    alternate=binom(100,7,10) if planted else common
    p0,p1=normalized(common),normalized(alternate)
    t=D(1)/1000
    seen=ONE-(ONE-t)**n
    top=histogram(n,p0,p1,t)
    # Independent CDF cross-check using the exact integer weights of the marginal private mixture.
    p,q=common
    r,s=alternate
    marginal=([999*x*s+y*q for x,y in zip(p,r)],q*s*1000)
    direct=best(marginal,n)
    require(all(abs(x+y-z)<TOL for (x,y),z in zip(top,direct,strict=True)),'cdf')
    hpos=[positive(k,cost,common) for k in range(101)]
    require(all(a<=b for a,b in zip(hpos,hpos[1:])),'shock order')
    means=[4*k-200-cost for k in range(101)]
    hwin=tuple(product_weighted(zip(hpos,dist)) for dist in (p0,p1))
    hmean=tuple(product_weighted(zip(means,dist)) for dist in (p0,p1))
    require(abs(hmean[0]+cost)<TOL and abs(hmean[1]+cost-80*planted)<TOL,'cash flow')
    values={k:ZERO for k in KEYS}
    cut=critical(n,common)
    values.update(tag_seen=seen,cutoff=cut,tag_mean=seen*hmean[1],tag_positive=seen*hwin[1],
                  fixed_mean=(ONE-t)*hmean[0]+t*hmean[1],fixed_positive=(ONE-t)*hwin[0]+t*hwin[1])
    for k,(p,q) in enumerate(top):
        values['top_tag']+=q
        values['apparent_mean']+=(p+q)*means[k]
        values['apparent_positive']+=(p+q)*hpos[k]
        for j,w in enumerate((p,q)):
            values['honest_mean']+=w*hmean[j]
            values['honest_positive']+=w*hwin[j]
            values['false_start']+=w*hpos[k]*(ONE-hwin[j])
            if k>=cut:
                values['guarded_mean']+=w*hmean[j]
                values['guarded_positive']+=w*hwin[j]
    for key,value in values.items():
        if key.endswith('_mean'):
            require(-250-cost<=value<=250-cost,'mean')
        elif key=='cutoff':
            require(type(value)is int and 0<=value<=101,'integer threshold')
        else:
            require(0<=value<=ONE,'probability')
    require(values['false_start']<=values['apparent_positive'] and values['guarded_positive']<=values['honest_positive'],'joint')
    if not planted:
        require(abs(values['top_tag']-t)<TOL and abs(values['honest_mean']+cost)<TOL,'selection control')
        require(abs(values['false_start']-values['apparent_positive']*(ONE-values['honest_positive']))<TOL,'factorization')
    if n==1:
        require(abs(values['honest_mean']-values['apparent_mean'])<TOL and abs(values['top_tag']-seen)<TOL,'one asset')
    return values

def run(precision):
    with localcontext() as ctx:
        ctx.prec=precision
        effects={}
        for n in (1,10,100,1000,10000):
            for planted in (0,1):
                for cost in (40,100):
                    case=(n,planted,cost)
                    row=effects[case]=compute(*case)
                    if n>1:
                        previous=effects[n//10,planted,cost]
                        for key in ('tag_seen','apparent_mean','apparent_positive'):
                            require(row[key]>previous[key],'increasing search')
                    if cost==100:
                        lower=effects[n,planted,40]
                        for key in ('tag_seen','top_tag','cutoff'):
                            require(row[key]==lower[key],'width and tag invariance')
                        for key in ('apparent_mean','honest_mean','fixed_mean'):
                            require(abs(lower[key]-row[key]-60)<TOL,'fee change')
                        require(abs(lower['tag_mean']-row['tag_mean']-60*row['tag_seen'])<TOL,'tag fee')
        return effects

def score(pin):
    verified('Freeze.json',pin)
    low=run(80)
    full=run(125)
    require(set(low)==set(full) and len(full)==20,'cases')
    largest=max(abs(low[c][k]-full[c][k]) for c in full for k in KEYS)
    require(largest<TOL,'precision')
    with localcontext() as ctx:
        ctx.prec=128
        result=io.StringIO(newline='')
        writer=csv.writer(result,lineterminator='\n')
        writer.writerow(KIND+KEYS)
        for case,row in full.items():
            writer.writerow([*case]+[v if type(v)is int else format(v,'.25f') for v in (row[k] for k in KEYS)])
    verified('Freeze.json',pin)
    output('Exact.csv',result.getvalue().encode('ascii'))
    output('Precision.json',encode({'seal':pin,'max_difference':str(largest),'digits':[80,125],
                                    'rows':len(full),'comparisons':len(full)*len(KEYS),'synthetic':True}))

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'3.12 -B -I -S')
    score(sys.argv[1])
