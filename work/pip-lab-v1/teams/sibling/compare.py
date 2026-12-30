"""PIP-16 retrospective signal comparison and synchronized paper accounts."""
from collections import Counter, defaultdict
import json
import sys

import model as m
from inputs import D, COINS, need, check, sha, read
from bars import native, alternative, N

VERSION_INPUTS = ("Plan.md", "inputs.py", "frozen.json", "bars.py", "model.py", "compare.py")
SEAL = D/"model-lock.json"


def code():
    return {k:sha(read(D/k)) for k in VERSION_INPUTS}


def seal():
    need(not SEAL.exists() and not (D/"choices.csv.gz").exists(), "already scored")
    import time
    lock = dict(at=time.time(), code=code(), rules=m.PINS)
    m.save(SEAL.name,(json.dumps(lock,indent=2,sort_keys=True)+"\n").encode())
    print(sha(read(SEAL)))


def cts():
    return dict(histories=Counter(), decisions=Counter(), timing=defaultdict(Counter))


def record(obj, rows, i, hi, masks, picks, native_book, arm):
    c, t = masks
    j, k, shared = picks
    diff = m.category(j,k)
    h = m.rules.HOLD[arm-1]
    native_missing = k is not None and not c & (1<<k)
    chosen = k if k is not None else j
    result = m.scheduled(native_book,chosen,i,h,hi) if chosen is not None else ("",None,None,None)
    rows.append([m.utc(i),obj[0],arm,m.name(j),m.name(k),m.name(shared),diff,
                 int(native_missing),*result])
    for item in obj[1:]:
        q = item["decisions"]
        q[diff] += 1
        q["ticks"] += 1
        q["usdc"] += j is not None
        q["usdt"] += k is not None
        if k is not None:
            m.describe(item["timing"]["usdt"],result)
            m.describe(item["timing"][diff],result)
            if native_missing:
                m.describe(item["timing"]["native_history_missing"],result)
        if j is not None:
            original = result if j == chosen else m.scheduled(native_book,j,i,h,hi)
            m.describe(item["timing"]["usdc"],original)
        if diff == "added":
            q["added_needs_expansion"] += shared is None
            q["added_same_on_shared"] += shared == k
            q["added_other_on_shared"] += shared is not None and shared != k
        if diff == "replaced":
            q["replaced_changed_on_shared"] += shared != k


def analyze(book,alt):
    tally = defaultdict(cts)
    signals = defaultdict(list)
    cov = defaultdict(Counter)
    choices = [["t","phase","arm","usdc","usdt","usdt_shared","category","usdc_history_missing",
                "scheduled_status","entry","sale","intervening_continuous"]]
    masks_table = [["t","phase","usdc_mask","usdt_mask"]]
    for phase, i, hi, masks, picks in m.decision_series(book,alt):
        masks_table.append([m.utc(i),phase,*masks])
        c,t=masks
        for tag in ("all",phase):
            counters=cov[tag]
            counters["ticks"]+=1
            counters["tokens_recovered"] += (t & ~c).bit_count()
            counters["tokens_lost"] += (c & ~t).bit_count()
            for feed, bits in zip(m.FEEDS,masks):
                counters[feed+"_ready"] += bits.bit_count() >= 4
                counters[feed+"_seven"] += bits==127
                counters[feed+"_histories"] += bits.bit_count()
                for j, token in enumerate(COINS):
                    counters[feed+"_"+token] += (bits>>j)&1
        for arm, selected in enumerate(picks,1):
            obj = (phase, tally["all",0], tally[phase,0], tally["all",arm], tally[phase,arm])
            record(obj,choices,i,hi,masks,selected,book,arm)
            for j,feed in enumerate(m.FEEDS):
                signals[phase,arm,feed].append((i,selected[j]))
    for (phase,arm), result in tally.items():
        q = result["decisions"]
        need(q["ticks"] == sum(q[d] for d in m.DIFFS) == cov[phase]["ticks"]*(1 if arm else 12), "decision partition")
        need(q["usdc"] == q["same"]+q["lost"]+q["replaced"], "USDC totals")
        need(q["usdt"] == q["same"]+q["added"]+q["replaced"], "USDT totals")
        need(q["added"] == sum(q["added_"+k] for k in ("needs_expansion","other_on_shared","same_on_shared")), "bridge")
        for key in ("usdc","usdt","same","replaced","added","native_history_missing"):
            tr = result["timing"][key]
            m.check_timing(tr)
            if key != "native_history_missing":
                need(tr["count"] == q[key], "nomination count")
    need(len(choices)-1 == cov["all"]["ticks"]*12, "choice count")
    sha1=m.save("choices.csv.gz",m.csvdata(choices,True))
    sha2=m.save("history.csv.gz",m.csvdata(masks_table,True))
    return cov,tally,signals,{"choices.csv.gz":sha1,"history.csv.gz":sha2}


def passes(books, convention, arm, feed):
    blockers=[]
    for phase in ("validation","later"):
        main, stress=(books[phase,arm,feed,convention,case] for case in ("standard","stress"))
        reasons = []
        if main["n"]<100:
            reasons.append("sample")
        if main["gap"]:
            reasons.append("unresolved")
        else:
            if main["net"]<=0:
                reasons.append("cash")
            if main["hold"] is None or main["net"]<=main["hold"]:
                reasons.append("hold")
            if main["no_best"] is None or main["no_best"]<=0:
                reasons.append("best")
        if stress["gap"] or stress["net"]<=0:
            reasons.append("stress")
        blockers.extend(f"{phase}_{reason}" for reason in reasons)
    return blockers


def accounts(book, signals):
    books={}
    trades=[["phase","arm","feed","timing","cost","decision","market","entry","exit","reason","principal_micro",
             "gross_ratio","net_micro","cash_micro"]]
    tally=[["phase","arm","name","feed","timing","cost","closed","wins","draw_micro","closed_net_micro",
            "net_micro","end_micro","hold_micro","without_best_micro","unresolved_at","gap_market","gap_reason",
            "picks_before_halt","skipped_busy","skipped_boundary","skipped_size","no_entry","late_entry"]]
    for phase,lo,hi in zip(m.PHASES,m.BOUNDS[:-1],m.BOUNDS[1:],strict=True):
        for arm in m.IDS:
            for feed in m.FEEDS:
                for clock in m.CLOCKS:
                    for case in m.CASES:
                        key=(phase,arm,feed,clock,case[0])
                        report, log = m.account(book,arm,signals[phase,arm,feed],lo,hi,case,clock)
                        books[key]=report
                        trades.extend([*key,*row] for row in log)
                        gap=report["gap"]
                        q=report["counts"]
                        tally.append([phase,arm,m.rules.LABELS[arm-1],feed,clock,case[0],
                            *(report[k] for k in ("n","wins","draw","closed_net","net","end","hold","no_best")),
                            gap[3] if gap else "",gap[1] if gap else "",gap[4] if gap else "",
                            *(q.get(k,0) for k in ("picks","busy","boundary","small","no_entry","late_entry"))])
    need(len(books)==432,"portfolio cases")
    a1=m.save("trades.csv.gz",m.csvdata(trades,True))
    a2=m.save("wallets.csv",m.csvdata(tally))
    decision={}
    for clock in m.CLOCKS:
        for feed in m.FEEDS:
            blocker={arm:passes(books,clock,arm,feed) for arm in m.IDS}
            decision[clock+"_"+feed]=dict(passed=[a for a,v in blocker.items() if not v],blockers=blocker,
                later_standard_unresolved=sum(bool(books["later",a,feed,clock,"standard"]["gap"]) for a in m.IDS),
                later_standard_positive=sum((books["later",a,feed,clock,"standard"]["net"] or 0)>0 for a in m.IDS))
    return decision,{"trades.csv.gz":a1,"wallets.csv":a2}


def main(pin):
    seal=read(SEAL)
    need(sha(seal)==pin and json.loads(seal)["code"]==code(),"frozen implementation")
    spec=check(m.PIN)
    book=native()
    other=alternative(spec["sources"])
    cov,tally,signals,sources=analyze(book,other)
    decision,results=accounts(book,signals)
    keys=["usdc","usdt","same","both_blank","lost","replaced","added","added_needs_expansion"]
    timing=["count","eligible","all_ontime","timely_and_continuous","both_present","no_entry","late_entry","no_exit","late_exit"]
    table=[["phase","arm","name",*keys,*["added_"+x for x in timing],
            *["replaced_"+x for x in timing],*["native_missing_"+x for x in timing]]]
    by={}
    for phase in ("all",*m.PHASES):
        for arm in range(13):
            result=tally[phase,arm]
            label=m.rules.LABELS[arm-1] if arm else "All rules"
            table.append([phase,arm,label,*(result["decisions"][k] for k in keys),
                 *(result["timing"][kind][k] for kind in ("added","replaced","native_history_missing") for k in timing)])
            if not arm:
                by[phase]=dict(decisions=result["decisions"],timing=result["timing"])
    h=m.save("comparison.csv",m.csvdata(table))
    out=dict(pin=pin, raw_input=m.PIN, hours=N, USDC=book.details, USDT=other.details,coverage=cov,
             aggregate=by, decision=decision, files=sources|results|{"comparison.csv":h})
    m.save("report.json",(json.dumps(out,sort_keys=True,indent=2,allow_nan=False)+"\n").encode())
    print("Verified",len(spec["sources"]),"USDT months and 7 USDC markets")
    print(dict(cov["all"]))
    print(dict(by["all"]["decisions"]))
    print("Added",dict(by["all"]["timing"]["added"]))
    print("Candidates",{k:r["passed"] for k,r in decision.items()})


if __name__=="__main__":
    if sys.argv[1:]==["freeze"]:
        seal()
    elif len(sys.argv)==2:
        main(sys.argv[1])
    else:
        raise SystemExit("Supply the published implementation SHA-256")
