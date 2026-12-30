"""PIP-236 independent sequence and whole-period attribution. Pure normalized inputs."""
from collections import Counter
from fractions import Fraction

from .rules import BOOKS, amounts, compare, require, results
from .sequence import review


def validate(h):
    """Check the chronology of the entire supplied chain before any prefix comparison."""
    review(h)
    return True


def vector(entries):
    return tuple(sum((v[j] for v in entries), Fraction(0)) for j in range(3))


def values(entry):
    return {r["id"]:Fraction(r["price"]) for r in entry["rows"]
            if r["price"] is not None and r["id"] is not None} if entry is not None else {}


def gains(views, book):
    aggregate = {}
    groups = {}
    state = Counter()
    picked=0
    for ix,(earlier, later, all_books) in enumerate(views):
        data = all_books[book]
        state[data["state"]]+=1
        picked+=data["slots"]
        whole = []
        for leg in data["legs"]:
            if leg["status"] != "matched":
                continue
            i=leg["id"]
            value = results(earlier[i],later[i])
            aggregate.setdefault(i, []).append(value)
            whole.append(value)
        if data["state"] in {"observed","idle"}:
            groups[ix] = vector(whole)

    totals = {i:vector(x) for i,x in aggregate.items()}
    prices = sum(map(len,aggregate.values()))
    def entry(i):
        return {"id":i,"matched":len(aggregate[i]),**amounts(totals[i])}
    winners=sorted((i for i in totals if totals[i][1]>0),key=lambda i:(-totals[i][1],int(i)))
    # Detractors reverse the full positive-first order, including its tie direction.
    losers=sorted((i for i in totals if totals[i][1]<0),key=lambda i:(totals[i][1],-int(i)))
    minus=[totals[i] for i in totals if i not in winners[:1]]
    return {
        "periods":len(views),"fully_priced_or_idle":len(groups),"states":dict(state),
        "slots":picked,"matched":prices,"missing":picked-prices,"distinct_matched":len(aggregate),
        "complete_sequence":amounts(vector(list(groups.values())) if groups and len(groups)==len(views) else None),
        "matched_only":amounts(vector(list(totals.values())) if prices else None),
        "contributors":[entry(i) for i in winners[:3]],
        "detractors":[entry(i) for i in losers[:3]],
        "matched_without_best_id":amounts(vector(minus) if prices else None),
    }, groups


def reprice(h,cut):
    """Caller validates the schedule before use. Prefix excludes the unscheduled future."""
    require(type(cut) is int and 1<=cut<=len(h["slots"]),"prefix")
    seq=h["visits"][:cut]
    views=[(values(a),values(b),compare(a,b)) for a,b in zip(seq,seq[1:])]
    summaries={}
    intervals={}
    for s in BOOKS:
        summaries[s],intervals[s]=gains(views,s)
    paired={}
    for control in ("liquid","core"):
        lhs=intervals["broad"]
        rhs=intervals[control]
        common=[k for k in lhs if k in rhs]
        diffs=[tuple(x-y for x,y in zip(lhs[k],rhs[k],strict=True)) for k in common]
        paired["broad_minus_"+control]=dict(
            pairs=len(common),excluded=len(views)-len(common),
            more_after_20=sum(lhs[k][1]>rhs[k][1] for k in common),
            more_after_50=sum(lhs[k][2]>rhs[k][2] for k in common),
            difference=amounts(vector(diffs) if common else None))
    return summaries,paired


def crosscheck(h,cut,summary,paired):
    expected,comparisons=reprice(h,cut)
    require(expected==summary, "independent cumulative attribution")
    require(comparisons==paired, "independent paired periods")
    return True
