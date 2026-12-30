"""A wider mathematical upper bound, separate from the whole-basis-point tests."""
from math import floor, isfinite
from pathlib import Path
from struct import Struct
import runpy

HERE=Path(__file__).resolve().parent
lib=runpy.run_path(str(HERE/"sources.py"))
require,P,multiplier=(lib[k] for k in ("require","P","multiplier"))
F=Struct(">d")
U=Struct(">Q")


def bits(x):
    require(type(x) is float and x>0 and isfinite(x),"positive finite coefficient")
    return U.unpack(F.pack(x))[0]


def number(k):
    return F.unpack(U.pack(k))[0]


def partition(lo,hi,ratio):
    """Return last coefficient index giving each floored SOL receipt."""
    require(lo<=hi and type(ratio) is float and isfinite(ratio) and ratio>0,"interval or passive ratio")
    receipt=lambda j:floor(number(j)*ratio)
    start=lo
    endpoints=[]
    while start<=hi:
        value=receipt(start)
        low,bad=start,hi+1
        while bad>low+1:
            mid=(low+bad)//2
            if receipt(mid)>value:
                bad=mid
            else:
                low=mid
        require(receipt(low)==value and (low==hi or receipt(low+1)>value),"passive endpoint")
        endpoints.append(low)
        start=low+1
    require(endpoints[-1]==hi and len(endpoints)<=receipt(hi)-receipt(lo)+1,"passive partition")
    return endpoints


def caps(subtotals):
    """Worst arithmetic margin across the supplied one or two dated observations."""
    out={}
    for trim in (False,True):
        cash,against,strict=[],[],[]
        for total,best,n,sol in subtotals:
            drop=trim and best>0
            n_use=n-int(drop)
            change=total-(best if drop else 0)
            cash.append(change)
            against.append(change-sol)
            strict.append(min((change-1)//(2*n_use), (change-sol-1)//(2*(n_use-1))))
        out["without_best" if trim else "full"]=(min(cash),min(against),min(strict))
    return out


def at(index,pairs):
    t=number(index)
    data=[]
    for active,sol in pairs:
        proceeds=[floor(t*r)-P for r in active]
        data.append((sum(proceeds),max(0,max(proceeds)),len(proceeds),floor(t*sol)-P))
    return caps(data)


def maxima(endpoints,pairs):
    best={}
    for i in endpoints:
        for label,current in at(i,pairs).items():
            if label not in best:
                best[label]=list(current)
            else:
                for j,value in enumerate(current):
                    if value>best[label][j]:
                        best[label][j]=value
    return {k:dict(max_cash=v[0], max_over_sol=v[1],
                   max_joint_fee=None if v[2]<0 else v[2]) for k,v in best.items()}


def ranges(eligible,results,paired):
    records={k:([r.ratio for r in rows],sol) for k,(rows,sol) in eligible.items()}
    groups={k:[k] for k in records}
    groups.update({k:[k+"|validation",k+"|later"] for k in paired})
    domains={}
    for upper_rate in (20,50):
        grid=[bits(multiplier(b)) for b in range(upper_rate+1)]
        lower,upper=min(grid),max(grid)
        partitions={sol:partition(lower,upper,sol) for sol in sorted({v[1] for v in records.values()})}
        families={}
        for key,members in groups.items():
            pairs=[records[name] for name in members]
            endpoints=sorted({i for _,ratio in pairs for i in partitions[ratio]})
            ceiling=maxima(endpoints,pairs)
            observed=maxima(grid,pairs)
            zero=maxima([grid[0]],pairs)
            for mode,fixed in (("full","full"),("without_best","omitted")):
                toint=lambda x:-1 if x is None else x
                require(all(toint(ceiling[mode][field])>=toint(observed[mode][field])
                            for field in ceiling[mode]),"whole rates exceeded theoretical envelope")
                require(ceiling[mode]["max_cash"]==zero[mode]["max_cash"],"cash monotonicity")
                if len(members)==1:
                    tested=[results[key]["rates"][b][fixed]["joint"]["cap"] for b in range(upper_rate+1)]
                else:
                    tested=[paired[key][b][fixed]["joint"] for b in range(upper_rate+1)]
                require(toint(observed[mode]["max_joint_fee"])==max(map(toint,tested)),"grid mismatch")
            families[key]=dict(cells=len(endpoints),upper=ceiling,observed=observed,zero=zero)
        domains[upper_rate]=dict(low_hex=number(lower).hex(),high_hex=number(upper).hex(),
                                  possible_binary64_values=upper-lower+1,
                                  groups=families)
    return domains
