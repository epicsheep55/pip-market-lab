"""Analysis of frozen aggregate counts. No individual ballots or decisions are generated."""
from collections import Counter
from fractions import Fraction as F
from itertools import combinations
from math import comb, sqrt
from pathlib import Path
import json

LAB=Path(__file__).resolve().parents[2]
KEYS={"DEV_WATCHER":"holder_no","EXIT_MANAGER":"exit_no","LIQUIDITY_WARDEN":"liquidity_no",
      "MACRO_CHIEF":"gate_no","MIGRATION":"migration_no","POSITION_SIZER":"size_no",
      "RUG_GUARD":"rug_no","SNIPER_EXEC":"sniper_no"}
ROLES=sorted((*KEYS,"TG_SCANNER","VOLUME_ANALYST","WHALE_TRACKER","X_SENTIMENT"))
WAITERS={"TG_SCANNER","DEV_WATCHER","X_SENTIMENT"}
WINDOWS=("sample","diagnosis","impact","window","revisit","grouping","amounts")


def need(test,why):
    if not test:
        raise ValueError(why)


def read(file):
    return json.loads((LAB/file).read_bytes())


def margins(window):
    """Exactly 66 unordered role pairs in a complete 12-ballot review."""
    n=window["totals"]["rows"]
    hist=window["histogram"]
    yes={name:n-window["negative"][name] for name in ROLES}
    need(sum(hist)==n and len(hist)==13 and all(type(k) is int and k>=0 for k in hist),"histogram")
    need(sum(k*v for k,v in enumerate(hist))==sum(yes.values()),"vote total")
    pairs=dict(jointly_yes=sum(comb(k,2)*v for k,v in enumerate(hist)),
               jointly_no=sum(comb(12-k,2)*v for k,v in enumerate(hist)),
               disagreements=sum(k*(12-k)*v for k,v in enumerate(hist)))
    need(sum(pairs.values())==n*66,"pair total")
    if not n:
        return dict(n=0,mean_covariance=None)
    independent=sum(F(a*b,n) for a,b in combinations(yes.values(),2))
    mean_cov=(pairs["jointly_yes"]-independent)/(66*n)
    return dict(n=n,role_yes=yes,opportunities=66*n,**pairs,
                independent_joint_yes=str(independent),mean_covariance=str(mean_cov),
                agreement=str(F(pairs["jointly_yes"]+pairs["jointly_no"],66*n)))


def interval(n,a,b):
    need(0<=a<=n and 0<=b<=n,"non-nested groups")
    return max(0,a+b-n),min(a,b)


def table(n,a,b,yy):
    yn,ny,nn=a-yy,b-yy,n-a-b+yy
    need(min(yy,yn,ny,nn)>=0,"negative overlap")
    denom=a*b*(n-a)*(n-b)
    return dict(yy=yy,yn=yn,ny=ny,nn=nn,agree=yy+nn,
                phi=round((yy*nn-yn*ny)/sqrt(denom),9) if denom else None)


def groups(i):
    file=f"gate/window-{i}.json" if i<5 else f"day/reviews-{i:02d}.json"
    entry=read(file)
    history=read(f"visits/window-{i}.json")["summary"] if i<5 else entry["visits"]
    return entry["counts"],history["all"]


def strata(counts):
    # Check the nesting from observed counters before any subtractions.
    all_rows,rug,seven,gate=(counts[k] for k in ("all","rug_yes","seven","mandatory_except_holder"))
    need(seven["totals"].get("rug_yes",0)==seven["totals"]["rows"],"seven outside rug")
    need(gate["totals"].get("seven_plus",0)==gate["totals"]["rows"] and
         gate["totals"]["rows"]==gate["totals"].get("gate_yes",0)==all_rows["totals"].get("gate_yes",0),
         "not all Gate approvals in mandatory-except-holder")
    cells=[]
    for parent,subset in ((all_rows,rug),(rug,seven),(seven,{"by_cause":{}})):
        for cause in parent["by_cause"]:
            top=Counter(parent["by_cause"][cause])
            lower=Counter(subset["by_cause"].get(cause,{}))
            s={name:top[k]-lower[k] for name,k in KEYS.items()}
            n=top["rows"]-lower["rows"]
            need(all(0<=q<=n for q in s.values()),"bad stratum")
            cells.append((n,s))
    need(sum(n for n,_ in cells)==all_rows["totals"]["rows"],"partition")
    return cells


def bounds(counts,history,w):
    n=w["totals"]["rows"]
    cell=strata(counts)
    byno=w["negative"]
    need(all(sum(row[k] for _,row in cell)==byno[k] for k in KEYS),"role gate margins")
    result={}
    for a,b in combinations(ROLES,2):
        if a in KEYS and b in KEYS:
            limits=[interval(s,row[a],row[b]) for s,row in cell]
            lo=sum(q[0] for q in limits)
            hi=sum(q[1] for q in limits)
        elif {a,b}=={"WHALE_TRACKER","VOLUME_ANALYST"}:
            lo=hi=byno[a]+byno[b]-n+history["smart_and_volume"]
        else:
            lo,hi=interval(n,byno[a],byno[b])
            if a in WAITERS and b in WAITERS:
                lo=max(lo,history["waiting_all"])
        need(0<=lo<=hi<=min(byno[a],byno[b]),"bad overlap interval")
        # Convert the NO/NO intersection to YES/YES.
        result[(a,b)]=(n-byno[a]-byno[b]+lo,n-byno[a]-byno[b]+hi)
    return result


def limits(c):
    all_rows,rug,seven,gate=(c[k] for k in ("all","rug_yes","seven","mandatory_except_holder"))
    def vector(x):
        return [x["totals"]["rows"],x["totals"].get("holder_no",0),x["quote_state"].get("verified_full",0)]
    g,s,r,a=map(vector,(gate,seven,rug,all_rows))
    need(g[0]==g[2] and r[2]==a[2],"full-measurement subset")
    total=[0,0]
    for outer,inner in ((r,s),(s,g),(g,[0,0,0])):
        n,h,q=[x-y for x,y in zip(outer,inner)]
        lo,hi=interval(n,h,q)
        total[0]+=lo
        total[1]+=hi
    return total


def named_join(samples,totals):
    observed=totals["jointly_yes"]
    raw={}
    for a,b in combinations(ROLES,2):
        lower=sum(row[(a,b)][0] for row in samples)
        upper=sum(row[(a,b)][1] for row in samples)
        raw[(a,b)]=(lower,upper)
    lo=sum(v[0] for v in raw.values())
    hi=sum(v[1] for v in raw.values())
    need(lo<=observed<=hi,"full pair total outside intervals")
    precise,unresolved={},{}
    for (a,b),(lower,upper) in raw.items():
        l=max(lower,observed-(hi-upper))
        u=min(upper,observed-(lo-lower))
        name=a+"|"+b
        x,y=totals["role_yes"][a],totals["role_yes"][b]
        if l==u:
            precise[name]=table(totals["n"],x,y,l)
        else:
            unresolved[name]=[l,u]
    return dict(exact_tables=precise,unresolved_yy_bounds=unresolved)


def day():
    summary=read("day/Summary-14.json")["complete"]
    windows=summary["windows"]
    pairs=[]
    ranges=[]
    totals=Counter()
    gate_no=Counter()
    quotes=Counter()
    required=Counter()
    reasons={}
    side=[]
    hist=[0]*13
    negative=Counter()
    for i,w in enumerate(windows):
        need(w["index"]==i,"window order")
        counts,h=groups(i)
        all_rows=counts["all"]
        s=all_rows["totals"]
        need(s["rows"]==h["rows"]==w["totals"]["rows"],"coverage")
        need(sum(all_rows["quote_state"].values())==h["rows"],"quote partition")
        m=margins(w)
        pairs.append(dict(index=i,**m))
        ranges.append(bounds(counts,h,w))
        hist=[a+b for a,b in zip(hist,w["histogram"])]
        negative.update(w["negative"])
        totals.update(s)
        gate_no.update(all_rows["gate_no"])
        quotes.update(all_rows["quote_state"])
        required.update(counts["mandatory_except_gate"]["totals"])
        side.append(limits(counts))
        for cause,ctr in counts["rug_yes"]["by_cause"].items():
            reasons.setdefault(cause,Counter()).update(ctr)
    n=totals["rows"]
    need(negative==Counter(summary["negative"]),"aggregate margins")
    all_pairs=margins(dict(histogram=hist,negative=negative,totals=dict(rows=n)))
    within=sum(F(x["mean_covariance"])*x["n"] for x in pairs if x["n"])/n
    residual=n-totals["rug_yes"]
    gate=totals["gate_yes"]
    holder_no=reasons["positive"]["holder_no"]
    need(gate==totals["route_no_0"]==summary["totals"]["both"],"risk check")
    need(gate_no["exit_no"]==gate_no["sniper_no"]==gate_no["rows"]==
         totals["exit_no"]==totals["sniper_no"]==totals["gate_no"],"decision overlap")
    need(required["gate_no"]==0 and required["rows"]==gate-holder_no and
         required["stored_approvals"]==totals["stored_approvals"]==required["ten_plus"],"approval overlap")
    need(required["first_pool"]==required["first_20m"]==0,"first markers")
    need(totals["crosses_with_network"]==summary["causes"]["immediate_loss"],"screened fee")
    loss=reasons["immediate_loss"]
    need(loss["rows"]==loss["crosses_with_network"]==loss["route_no_2"]==
         totals["route_no_2"]==loss["sniper_no"]==loss["exit_no"] and
         loss["liquidity_no"]==0,"incomplete cost disagreement")
    named=named_join(ranges,all_pairs)
    non_skip={k:dict(rows=v["rows"],holder_no=v["holder_no"]) for k,v in reasons.items()
              if not k.startswith("skipped_")}
    order=dict(rug_no=residual,rug_yes=totals["rug_yes"],
               gate_no_among_rug_yes=gate_no["rug_yes"],
               holder_no_among_rug_yes=sum(v["holder_no"] for v in reasons.values()),
               holder_no_after_both_vetoes_clear=holder_no,
               verified_full_and_holder_no_bounds=[sum(x[i] for x in side) for i in (0,1)],
               rug_yes_non_skip_gate_reasons=non_skip,
               non_skip_gate_reason_rows=sum(v["rows"] for v in non_skip.values()),
               non_skip_gate_reason_holder_no=sum(v["holder_no"] for v in non_skip.values()),
               approvals_on_first_pool=0,approvals_on_first_20m_marks=0,
               verified_prequote_holder_no=None,additional_calls_saved=None)
    header=dict(rows=n,yes=sum(all_pairs["role_yes"].values()),role_opportunities=n*12,
                first_pool=totals["first_pool"],first_20m=totals["first_20m"],
                repeated_pool=totals["repeat_reviews"],risk_pass=gate,all_mandatory=required["rows"],
                ten_or_more=totals["ten_plus"],threshold_with_all_required=required["ten_plus"],
                approved=totals["stored_approvals"],verified_full=quotes["verified_full"],
                verified_sales_added=0,executable_count=None,realized_result=None,
                gate_refused=totals["gate_no"],same_reason_all_three=gate_no["route_same_all_three"],
                same_reason_any=gate_no["route_same_any"],all_three_no=gate_no["route_no_3"],
                crossing_cost_threshold=totals["crosses_with_network"],quote_partition=dict(quotes),
                primary_gate_reason=summary["causes"],ordered_review=order)
    return dict(population="Archived nonreference reviews, 2026-12-27T23:10:00Z to 2026-12-28T23:00:00Z exclusive.",
                source="day/Summary-14.json and 14 nested archived reason tables, no reconstructed ballots.",
                cell_order="YY, YN, NY and NN refer to the left and right named roles. Null phi means constant margin.",
                day=header,summary=all_pairs,per_window=pairs,
                window_weighted_mean_covariance=str(within),
                full_quote_holder_no_bounds_by_window=side,**named)
