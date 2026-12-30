"""Prepare full-quantity comparisons in memory. Public outputs contain cash or counts only."""
from collections import Counter
from dataclasses import dataclass
from selection import require

TICKET=620_000
CAP=800_000
BASE=8_000_000
GOALS=(62_000,620_000)


def rounded(price, lamports):
    return (price*lamports+999_999_999)//1_000_000_000


def gas(price):
    return rounded(price,50_000)


def ceiling_test(price, principal, locked):
    cost=gas(price)
    return principal*97-100*cost > 85*(principal+cost+locked)


def funding(price):
    forecast=rounded(price,5_050_000)
    seats={}
    for n in (400_000,420_000,TICKET):
        seats[str(n)]=dict(provisional=n+forecast, fits=n+forecast<=CAP)
    profiles={}
    for rate in (0,2575,5080):
        for modern in (False,True):
            target=rounded(price,rate*(298 if modern else 293))
            bridge=rounded(price,rate*293)
            cost=TICKET+target+bridge+2*gas(price)
            profiles[f"{rate}_{170 if modern else 165}"]=dict(
                both=cost, target_only=cost-bridge, exact_fit=cost<=CAP,
                possible_stop=ceiling_test(price,TICKET,target+bridge),
                possible_target_only_stop=ceiling_test(price,TICKET,target))
    return dict(quoted_in_micro=price, network_leg=gas(price), tickets=seats, setup=profiles,
                immediate_before_network=589_000+2*gas(price))


@dataclass(repr=False)
class Path:
    pool: object
    acquisition: object
    quotes: tuple
    prices: tuple
    reverse: dict

    def profit(self, j, basis):
        if isinstance(self.quotes[j],str):
            return None
        return self.quotes[j]-gas(self.prices[j])-basis


def price_archive(selection,cut,model,reverse):
    outcomes={}
    prices=tuple(selection.prices)
    selected={p.key for top in selection.top.values() for p in top}
    for pool in selection.raw:
        entry=pool.tape[0]
        lot=model.acquire(entry,prices[0],cut)
        checks={}
        if isinstance(lot,str):
            quotes=("entry_missing",)*16
        else:
            quotes=tuple(model.sell(ref,lot,price,cut) for ref,price in zip(pool.tape,prices,strict=True))
            if pool.key in selected:
                checks=reverse(entry,prices[0],cut)
                direct=quotes[0]-2*gas(prices[0]) if type(quotes[0]) is int else None
                require(checks["unchanged"]["net_after_network"]==direct,"Immediate pricing mismatch")
        outcomes[pool.key]=Path(pool,lot,quotes,prices,checks)
    return outcomes


def classify(peak,count,threshold):
    if peak is not None and peak>=threshold:
        return "witness"
    return "below" if count==13 else "unknown"


def observation(path):
    open_cost=TICKET+gas(path.prices[0])
    after={j:path.profit(j,open_cost) for j in range(3,16)}
    known={j:v for j,v in after.items() if v is not None}
    peak=max(known.values(),default=None)
    first=next((j for j,x in known.items() if x==peak),None)
    return dict(priced_buy=not isinstance(path.acquisition,str), comparisons=len(known),
                complete=len(known)==13, observed_peak=peak, first_peak_minute=first,
                ten=classify(peak,len(known),GOALS[0]), double=classify(peak,len(known),GOALS[1]))


def group(pools,rows):
    data=[rows[p.key] for p in pools]
    total=len(data)
    details=dict(starts=total, priced_buys=sum(r["priced_buy"] for r in data),
                 priced_comparisons=sum(r["comparisons"] for r in data),
                 complete=sum(r["complete"] for r in data),
                 any_later_price=sum(r["comparisons"]>0 for r in data),
                 best=max((r["observed_peak"] for r in data if r["observed_peak"] is not None), default=None))
    details["unpriced_comparisons"]=13*total-details["priced_comparisons"]
    for measure in ("ten","double"):
        tally=Counter(r[measure] for r in data)
        details[measure]={k:tally[k] for k in ("witness","unknown","below")}
        require(sum(details[measure].values())==total,"Threshold classification")
    return details


def describe(selection,priced):
    info={key:observation(path) for key,path in priced.items()}
    all_groups={"active":selection.raw,"eligible":selection.eligible,"excluded":selection.excluded}
    best=group(selection.eligible,info)["best"]
    leaders={}
    for name,top in selection.top.items():
        group_keys={p.key for p in top}
        all_groups[name]=top
        all_groups["outside_"+name]=[p for p in selection.eligible if p.key not in group_keys]
        leaders[name]=[dict(rank=n,**info[p.key],
                            best_in_roster=best is not None and info[p.key]["observed_peak"]==best)
                       for n,p in enumerate(top,1)]
    summary={name:group(bucket,info) for name,bucket in all_groups.items()}
    for measure in ("ten","double"):
        for state in ("witness","unknown","below"):
            eligible=summary["eligible"][measure][state]
            require(summary["active"][measure][state]==eligible+summary["excluded"][measure][state],
                    "Exclusion mismatch")
            for name in selection.top:
                require(eligible==summary[name][measure][state]+summary["outside_"+name][measure][state],
                        "Ranking mismatch")
    summary["selected"]=leaders
    return summary
