"""Independent historical weekly calendar and matched omission accounting.
Use CPython 3.12 -I -B -X utf8. Default verifies and prints a summary.
--release creates an immutable-by-default local evidence bundle.
"""
import calendar
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations, product
import json
from math import comb, prod
from pathlib import Path
import re
import sys


BASE = Path(__file__).resolve().parent
SOURCE = BASE.parent.parent / "director"
DIGESTS = {
    "Weekly-design.md": "28c4ae4feeef9f47c58a5ed0b05345bf13b6dacdd467ffe545532d7c62d762bd",
    "weekly-observations.json": "7f3c6a94fac54e8e33c4355a726708e8255200422bcc0787d47e0bc3c522a423",
}
PANELS = {"mixed": ("BNB","BTC","ETH","TAO","XRP","ZEC"),
          "ecosystem": ("BONK","JUP","ORCA","PYTH","RAY","WIF")}
START = datetime(2025,2,1,tzinfo=timezone.utc)
CALENDAR = [START + timedelta(weeks=i) for i in range(78)]
MODES = {"raw": (1,1,0), "once": (499,500,0),
         "primary": (249001,250000,6129), "stress": (39601,40000,6129)}
P = 723662
SCALE = 10**8
CONTROL = ("uniform", "global", "pair", "pair_half")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest_bytes(name):
    buf = (SOURCE/name).read_bytes()
    require(sha256(buf).hexdigest() == DIGESTS[name], "digest " + name)
    return buf


def qjson(v):
    if isinstance(v, Q):
        return v.numerator if v.denominator==1 else str(v)
    raise TypeError(repr(v))


def atom(x):
    if x is None:
        return None
    require(type(x) is str and re.fullmatch(r"\d+(\.\d+)?", x), "price encoding")
    q = Q(x)*SCALE
    require(q.denominator==1 and q>0, "invalid price")
    return q.numerator


def inputs():
    digest_bytes("Weekly-design.md")
    packet = json.loads(digest_bytes("weekly-observations.json"))
    require(packet["design"] == DIGESTS["Weekly-design.md"], "wrong design")
    require(packet["dates"] == [d.isoformat() for d in CALENDAR], "bad dates")
    require(set(packet["raw"]) == set(PANELS), "bad panel list")
    require(CALENDAR[77].isoformat()[:10] == "2026-07-25", "last Saturday")
    months = [(y,m) for y,m1,m2 in ((2025,2,12),(2026,1,7)) for m in range(m1,m2+1)]
    refs = Counter()
    metadata = {}
    invalid = []
    for panel,names in PANELS.items():
        raw = packet["raw"][panel]
        frame = "1h" if panel == "mixed" else "5m"
        step = 60 if frame == "1h" else 5
        require(set(raw) == set(names), "panel membership")
        for name in names:
            for y,m in months:
                key = f"{name}USDT-{frame}-{y:04}-{m:02}.zip"
                metadata[key] = calendar.monthrange(y,m)[1] * 24 * 60 // step
            require(len(raw[name]) == 78, "boundary count")
            for i,r in enumerate(raw[name]):
                when = CALENDAR[i]
                required = {}
                if i <= 75:
                    required["open0"] = when
                if 1 <= i <= 76:
                    required["before"] = when - timedelta(minutes=step)
                if i >= 1:
                    required["open1"] = when + timedelta(hours=1)
                require(set(r) == set(required), "unexpected fields")
                for kind,dt in required.items():
                    refs[f"{name}USDT-{frame}-{dt:%Y-%m}.zip"] += 1
                    r[kind] = atom(r[kind])
                    if r[kind] is None:
                        invalid.append([name,i,kind])
    require(sorted(invalid) == sorted(packet["invalid"]), "null ledger mismatch")
    require(set(metadata) == set(packet["sources"]), "manifest names")
    for fname,s in packet["sources"].items():
        require(s["rows"] == metadata[fname], "manifest nominal rows "+fname)
        require(s["boundaries"] == refs[fname], "manifest endpoint count "+fname)
        require(bool(re.fullmatch("[a-f0-9]{64}",s["sha256"])), "digest format")
    return packet["raw"], {
        "verified_files": DIGESTS, "calendar_boundaries": len(CALENDAR),
        "source_descriptors_only": len(metadata),
        "nominal_source_rows": sum(metadata.values()), "requested_fields": sum(refs.values()),
        "invalid_fields": invalid, "archive_bytes_or_original_trade_counts_checked": False,
    }


def gain(x, y, mode):
    """Terminal floor exactly once. x is entry and y is exit."""
    a,b,c = MODES[mode]
    require(type(x) is int and type(y) is int and min(x,y)>0, "endpoint price")
    return (P*a*y)//(b*x) - P - c


def pair_winners(group, i, raw):
    returns = {}
    for sym in group:
        left = raw[sym][i-1]["open0"]
        right = raw[sym][i]["before"]
        if left is not None and right is not None:
            returns[sym] = Q(right,left)
    if len(returns) != len(group):
        return None, []
    top = max(returns.values())
    matched = sorted(s for s in returns if returns[s]==top)
    return matched[0], matched if len(matched)>1 else []


def schedule(raw, names):
    """Separate rank eligibility, cooldown history and retrospective prices."""
    ledger = []
    winners = {}
    for i in range(1,77):
        groups = [pair_winners(g,i,raw) for g in (names[:3],names[3:])]
        rank_errors = [f"{s}@{j}.{kind}" for s in names
                       for j,kind in ((i-1,"open0"),(i,"before"))
                       if raw[s][j][kind] is None]
        prior_invalid = [j for j in (i-2,i-1) if j>=1 and winners[j] is None]
        leaders = None if rank_errors else tuple(g[0] for g in groups)
        winners[i] = leaders
        r = {"i":i, "boundary":CALENDAR[i].isoformat(),
             "entry_time":(CALENDAR[i]+timedelta(hours=1)).isoformat(),
             "exit_time":(CALENDAR[i+1]+timedelta(hours=1)).isoformat(),
             "half":0 if i<3 else 1 if i<=39 else 2,
             "rank_errors":" ".join(rank_errors),
             "prior_invalid":" ".join(map(str,prior_invalid)), "price_errors":"",
             "A_ties":" ".join(groups[0][1]), "B_ties":" ".join(groups[1][1])}
        if leaders:
            missing = []
            for j,(slot,sym) in enumerate(zip("AB",leaders)):
                r[slot] = sym
                r[slot+"_rank_open"] = raw[sym][i-1]["open0"]
                r[slot+"_rank_close"] = raw[sym][i]["before"]
                if i>=3 and not prior_invalid:
                    r[slot+"_repeat"] = int(any(winners[t][j]==sym for t in (i-1,i-2)))
                if i>=3:
                    x,y = (raw[sym][t]["open1"] for t in (i,i+1))
                    r[slot+"_entry"] = x
                    r[slot+"_exit"] = y
                    for t,u in ((i,x),(i+1,y)):
                        if u is None:
                            missing.append(f"{sym}@{t}.open1")
            r["price_errors"] = " ".join(missing)
        r["status"] = ("warmup" if i<3 else "invalid_rank" if rank_errors else
                       "invalid_history" if prior_invalid else "unpriced" if r["price_errors"]
                       else "scored")
        if r["status"]=="scored":
            r["m"] = r["A_repeat"] + r["B_repeat"]
            for mode in MODES:
                a,b = (gain(r[s+"_entry"],r[s+"_exit"],mode) for s in "AB")
                r[mode+"_A"] = a
                r[mode+"_B"] = b
                r[mode+"_D"] = a-b
                imp2 = -a*r["A_repeat"] - b*r["B_repeat"]
                r[mode+"_original_x2"] = a+b
                r[mode+"_effect_x2"] = imp2
                r[mode+"_skip_x2"] = a+b+imp2
                r[mode+"_uniform_effect_x4"] = -r["m"]*(a+b)
        ledger.append(r)
    return ledger


def support(ledger):
    return {
        "by_status": {s: [r["i"] for r in ledger if r["status"]==s]
                      for s in ("warmup","invalid_rank","invalid_history","unpriced","scored")},
        "applicable_failures_allow_overlap": {
            s: [r["i"] for r in ledger if r[s] and r["half"]>0]
            for s in ("rank_errors","prior_invalid","price_errors")},
        "ties": [r["i"] for r in ledger if r["A_ties"] or r["B_ties"]],
    }


def cellname(r,ctrl):
    if ctrl in ("global","uniform"):
        return "mixed_starts"
    return r["A"]+"/"+r["B"] + ("/H"+str(r["half"]) if ctrl=="pair_half" else "")


def seats(rows,mode,muted=None):
    return [(r,0 if r["A"]==muted else r[mode+"_A"],0 if r["B"]==muted else r[mode+"_B"])
            for r in rows]


def stratified(slots,ctrl,details=False):
    """Expected skip effect, residual and variance in micro units."""
    N = len(slots)
    bins = defaultdict(list)
    fixed = 0
    for r,a,b in slots:
        if r["m"]==1:
            bins[cellname(r,ctrl)].append((r,a,b))
        elif r["m"]==2:
            fixed -= a+b
    numerator, centered, var = Q(fixed), Q(0), Q(0)
    schedules = 1
    cells = {}
    overlap_cells = overlap_rows = minority = variable_rows = 0
    for key,block in sorted(bins.items()):
        n = len(block)
        k = sum(r["A_repeat"] for r,a,b in block)
        s = sum(a-b for r,a,b in block)
        q = sum((a-b)**2 for r,a,b in block)
        u = sum((a-b)*r["A_repeat"] for r,a,b in block)
        p = Q(1,2) if ctrl=="uniform" else Q(k,n)
        count = 2**n if ctrl=="uniform" else comb(n,k)
        mean_num = -sum(p*a+(1-p)*b for r,a,b in block)
        residual_num = p*s-u
        if ctrl=="uniform":
            v = Q(q,16*N*N)
        else:
            v = Q(k*(n-k)*(n*q-s*s),4*N*N*n*n*(n-1)) if n>1 else Q(0)
            if 0<k<n:
                by_means = Q(k*(n-k),n)*(Q(s-u,n-k)-Q(u,k))
                require(by_means==residual_num, "side-mean identity")
        numerator += mean_num
        centered += residual_num
        var += v
        schedules *= count
        overlap_cells += int(0<k<n)
        overlap_rows += n if 0<k<n else 0
        minority += min(k,n-k)
        variable_rows += n if v>0 else 0
        if details:
            cells[key] = {
                "indices": [r["i"] for r,a,b in block],
                "n":n, "k_A":k, "k_B":n-k, "p":p, "schedules":count,
                "sum_D":s, "sum_D_squared":q, "sum_ID":u,
                "effect_mean_contribution":mean_num/(2*N),
                "residual_contribution":residual_num/(2*N), "variance_contribution":v}
    out = {"control_effect":numerator/(2*N),"residual":centered/(2*N),"variance":var,
           "schedules":schedules, "cells":len(bins), "overlap_cells":overlap_cells,
           "overlap_rows":overlap_rows, "minority":minority,
           "rows_in_positive_variance_cells":variable_rows}
    if details:
        out["strata"] = cells
        out["deterministic_both_effect"] = Q(fixed,2*N)
    return out


def compare(rows,mode,muted=None,details=False):
    if not rows: return {"N":0}
    N=len(rows)
    data=seats(rows,mode,muted)
    h=Q(sum(a+b for r,a,b in data),2*N)
    cash=Q(sum((1-r["A_repeat"])*a+(1-r["B_repeat"])*b for r,a,b in data),2*N)
    gains=[-r["A_repeat"]*a-r["B_repeat"]*b for r,a,b in data]
    imp=Q(sum(gains),2*N)
    require(h+imp==cash,"skip accounting")

    controls = {name:stratified(data,name,details) for name in CONTROL}
    for val in controls.values():
        val["cash_skip_mean"] = val["control_effect"]+h
        require(val["control_effect"]+val["residual"]==imp,"control reconciliation")
    uniform = Q(-sum(r["m"]*(a+b) for r,a,b in data),4*N)
    require(controls["uniform"]["control_effect"]==uniform, "uniform")
    levels = [controls[c]["control_effect"] for c in CONTROL]
    parts = {"global_minus_uniform":levels[1]-levels[0],
             "pair_minus_global":levels[2]-levels[1],
             "pair_half_minus_pair":levels[3]-levels[2],
             "within_pair_half":imp-levels[3]}
    require(sum(parts.values())==imp-uniform, "composition")
    for c,d in zip(CONTROL,CONTROL[1:]):
        require(controls[c]["schedules"]>=controls[d]["schedules"], "nested counts")

    return {
        "N":N,"counts_by_m":[sum(r["m"]==j for r in rows) for j in (0,1,2)],
        "skips_A_B":[sum(r[s+"_repeat"] for r in rows) for s in "AB"],
        "positive_zero_negative":[sum((x>0)-(x<0)==j for x in gains) for j in (1,0,-1)],
        "original":h,"cash_skip":cash,"effect":imp,
        "controls":controls,"components_of_uniform_excess":parts}


def compact(stats):
    if not stats["N"]:
        return {"N":0}
    ans = {k:stats[k] for k in ("N","original","cash_skip","effect")}
    for c in CONTROL:
        ans[c+"_effect"] = stats["controls"][c]["control_effect"]
        ans[c+"_residual"] = stats["controls"][c]["residual"]
    return ans

def sensitivity(rows,names,mode,base):
    if not rows:
        return None
    payoff = {r["i"]:r[mode+"_effect_x2"] for r in rows}
    largest = max(payoff.values())
    dropped = {}
    for i,x in payoff.items():
        if x!=largest:
            continue
        dropped[str(i)] = compare([r for r in rows if r["i"]!=i],mode)
    muted, summation = {},Counter()
    target = compact(base)
    for sym in names:
        alternate = compact(compare(rows,mode,sym))
        repeats = sum(r[g]==sym and r[g+"_repeat"] for r in rows for g in "AB")
        slots = sum(r[g]==sym for r in rows for g in "AB")
        contribution = {k:target[k]-alternate[k] for k in target if k!="N"}
        muted[sym] = {"seats":slots,"repeated":repeats,"unrepeated":slots-repeats,
                      "muted":alternate,"contribution":contribution}
        summation.update(contribution)
    require(all(summation[k]==v for k,v in target.items() if k!="N"), "linear attribution")
    return {"best_effect":Q(largest,2),"remove_each_tied_best":dropped,"name_attribution":muted}


def hold(raw,names,i=3,j=77):
    prices = {s:(raw[s][i]["open1"],raw[s][j]["open1"]) for s in names}
    out = {"entry_index":i,"exit_index":j,"seats":prices}
    if any(x is None or y is None for x,y in prices.values()):
        return dict(out,priced=False)
    res = {}
    for mode in MODES:
        pnl = {sym:gain(x,y,mode) for sym,(x,y) in prices.items()}
        mean = Q(sum(pnl.values()),len(names))
        res[mode] = {"micro_by_name":pnl,"micro_mean":mean,"return_pp":100*mean/P}
    full_precision = sum(Q(y,x)-1 for x,y in prices.values())*100/len(names)
    return dict(out,priced=True,unfloored_raw_pp=full_precision,roundtrip=res)


def panel_result(panel,raw):
    names = PANELS[panel]
    ledger = schedule(raw,names)
    valid = [r for r in ledger if r["status"]=="scored"]
    scopes = {"all":valid, "H1":[r for r in valid if r["half"]==1],
              "H2":[r for r in valid if r["half"]==2]}
    results = {}
    for scope,rows in scopes.items():
        results[scope] = {}
        for mode in MODES:
            baseline = compare(rows,mode,details=True)
            results[scope][mode] = {
                "summary":baseline,"sensitivity":sensitivity(rows,names,mode,baseline)}
    for mode in MODES:
        all_stats,h1,h2 = [results[k][mode]["summary"] for k in scopes]
        if all_stats["N"]:
            N = all_stats["N"]
            halves = [h for h in (h1,h2) if h["N"]]
            total = all_stats["controls"]["pair_half"]
            for k in ("control_effect","residual","variance"):
                value = sum(Q(h["N"],N)**(2 if k=="variance" else 1)
                            *h["controls"]["pair"][k] for h in halves)
                require(value==total[k], "half weighting")
            require(prod(h["controls"]["pair"]["schedules"] for h in halves)
                    ==total["schedules"], "schedule count by half")
    return ledger, {"support":support(ledger),"names":names,"cash":0,
                    "hold":hold(raw,names),"statistics":results}

def examples(spec):
    rows = []
    for i,(pair,a,b,omitted,half) in enumerate(spec,3):
        ra,rb = int("A" in omitted),int("B" in omitted)
        rows.append({"i":i,"A":pair[0],"B":pair[1],"half":half,
                     "A_repeat":ra,"B_repeat":rb,"m":ra+rb,
                     "raw_A":a,"raw_B":b,"raw_effect_x2":-ra*a-rb*b})
    return rows


def direct(rows,policy):
    """Independent tiny-case enumeration of actual surviving payout sums."""
    N=len(rows)
    mixed=[r for r in rows if r["m"]==1]
    fixed=sum(r["raw_A"]+r["raw_B"] for r in rows if r["m"]==0)
    require(0<N and len(mixed)<=10, "exhaustive test scope")
    values=[]
    for mask in product((0,1),repeat=len(mixed)):
        if policy!="uniform":
            discrepancy=Counter()
            for r,k in zip(mixed,mask):
                key=() if policy=="global" else (r["A"],r["B"])
                if policy=="pair_half":
                    key=key+(r["half"],)
                discrepancy[key]+=k-r["A_repeat"]
            if any(discrepancy.values()):
                continue
        gross=fixed+sum(r["raw_B"] if k else r["raw_A"] for r,k in zip(mixed,mask))
        values.append(Q(gross,2*N))
    avg=sum(values)/len(values)
    return len(values),avg,sum((v-avg)**2 for v in values)/len(values)


def synthetic():
    checks = []
    def test(ok,label):
        require(ok,label)
        checks.append(label)
    test([gain(1,1,m) for m in MODES]==[0,-1448,-9021,-13348],"four flat modes")
    for m,(a,b,c) in MODES.items():
        x=2*P*a
        outcomes=[gain(x,2*b*(P+c)+k,m) for k in (-1,0,1,2*b)]
        test(outcomes==[-1,0,0,1],m+" terminal floor edge")
    raw = {s:[{"open0":x},{"before":y}] for s,x,y in (
        ("A",9999999999,10000000000),("B",9999999998,9999999999),("C",2,1))}
    test(pair_winners("ABC",1,raw)==("B",[]),"near tie exact")
    raw["B"]=raw["A"]
    test(pair_winners("BAC",1,raw)==("A",["A","B"]),"exact tie")
    names=tuple("ABCXYZ")
    raw={n:[{"before":1,"open0":1,"open1":1} for i in range(78)] for n in names}
    for i,z in enumerate(("AX","BY","AZ","AX","CX","AY","BZ","CY","AX"),1):
        for sym in z:
            raw[sym][i]["before"]=2
    raw["X"][5]["open1"]=None
    raw["C"][6]["before"]=None
    got=schedule(raw,names)
    test([r["status"] for r in got[:9]]==["warmup","warmup","scored","unpriced",
         "unpriced","invalid_rank","invalid_history","invalid_history","scored"],"rank and endpoint masks")
    test([got[i-1]["half"] for i in (3,39,40,76)]==[1,1,2,2],"fixed halves")
    test(got[-1]["exit_time"]=="2026-07-25T01:00:00+00:00","common exit")
    test((got[2]["A_repeat"],got[2]["B_repeat"],got[8]["m"])==(1,0,0),"scheduled lookback")
    six=examples([("XY",-48,24,"A",1),("XY",12,36,"A",1),("XY",36,24,"B",1),
                  ("PQ",-12,96,"A",2),("MN",-24,-12,"AB",2),("UV",12,24,"",2)])
    four=examples([("XY",-8,4,"A",1),("XY",4,2,"B",2),("PQ",-4,2,"A",2),("PQ",8,2,"A",2)])
    legal=examples([("AB",-4,-1,"A",1),("CB",4,0,"B",1),("ED",0,0,"",2),("AB",0,2,"B",2)])
    constant=examples([("XY",2,0,z,1) for z in "ABB"]+[("XY",2,0,"A",2)]
                      +[("PQ",-1,0,z,h) for h in (1,2) for z in "AB"]
                      +[("XY",2,0,"",1),("PQ",-1,0,"AB",2)])
    perturbed=[dict(r) for r in constant]
    perturbed[3]["raw_A"]=6
    for j,rows in enumerate([six,six[1:],four,four[1:],legal,constant,perturbed,six[-2:],six[:1]]):
        obs=compare(rows,"raw")
        for policy in CONTROL:
            v=obs["controls"][policy]
            test(direct(rows,policy)==(v["schedules"],v["cash_skip_mean"],v["variance"]),
                 f"direct enumeration {j} {policy}")
    c=compare(six,"raw")
    test((c["original"],c["cash_skip"],c["effect"])==(14,19,5),"observed payout")
    test([c["controls"][k]["variance"] for k in CONTROL]==[Q(61,2),Q(29,2),Q(74,9),Q(74,9)],
         "variance check")
    test(compare(legal,"raw")["controls"]["pair"]["residual"]==Q(1,16),"legal path")
    test(compare(legal,"raw","A")["controls"]["pair"]["residual"]==Q(-3,16),"muted A")
    test(compare(four[1:],"raw")["controls"]["global"]["residual"]==Q(2,9),"refit after deletion")
    test(compare([],"raw")=={"N":0},"empty denominator")
    tie=[dict(r) for r in six]
    tie[3].update(raw_A=-48,raw_effect_x2=48)
    after=sensitivity(tie,tuple("XYPQMNUV"),"raw",compare(tie,"raw"))["remove_each_tied_best"]
    test(set(after)=={"3","6"} and sorted(s["controls"]["pair"]["residual"] for s in after.values())
         ==[Q(9,5),4],"tied removal envelope")
    return checks


def main():
    checks=synthetic()
    print("synthetic checks",len(checks))
    if "--synthetic" in sys.argv:
        return
    raw,metadata=inputs()
    out={"scope":"Historical price examples only","nominal_principal":P,
         "atom_scale":SCALE, "cost_factor_numerator_denominator_and_charge":MODES,
         "inputs":metadata,"synthetic_checks":checks,"panels":{}}
    ledgers={}
    for panel in PANELS:
        ledger,report=panel_result(panel,raw[panel])
        ledgers[panel]=ledger
        out["panels"][panel]=report
        print(panel,"support",json.dumps(report["support"]))
        for scope,modes in report["statistics"].items():
            for mode,result in modes.items():
                summary=result["summary"]
                print(panel,scope,mode,json.dumps(compact(summary),default=qjson))
                if scope=="all" and mode=="primary" and summary["N"]:
                    print("masks",summary["counts_by_m"],"skips",summary["skips_A_B"])
                    for name,v in summary["controls"].items():
                        print(name,"counts",v["cells"],v["overlap_cells"],v["overlap_rows"],
                              v["minority"],v["schedules"],"variance",str(v["variance"]))
                    print("drop", {i:str(v.get("effect")) for i,v in
                                   result["sensitivity"]["remove_each_tied_best"].items()})
                    print("mute", {sym:str(v["muted"]["effect"])
                                   for sym,v in result["sensitivity"]["name_attribution"].items()})
        if report["hold"]["priced"]:
            print(panel,"hold", {k:str(v["micro_mean"]) for k,v in report["hold"]["roundtrip"].items()})
    if "--release" in sys.argv:
        stamp=json.dumps(out,ensure_ascii=True,separators=(",",":"),default=qjson)+"\n"
        directory=BASE/"evidence"
        directory.mkdir(exist_ok=False)
        for panel,ledger in ledgers.items():
            columns=list(dict.fromkeys(col for row in ledger for col in row))
            with (directory/(panel+".csv")).open("x",encoding="utf-8",newline="") as f:
                writer=csv.DictWriter(f,columns,lineterminator="\n")
                writer.writeheader()
                writer.writerows(ledger)
        with (directory/"comparisons.json").open("x",encoding="utf-8",newline="") as f:
            f.write(stamp)
        print("JSON sha256",sha256(stamp.encode("utf-8")).hexdigest())


if __name__=="__main__":
    main()
