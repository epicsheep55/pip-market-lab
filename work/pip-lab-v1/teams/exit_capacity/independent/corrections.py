"""Verify the author's two corrected views against the pinned independent model."""
from collections import Counter, defaultdict
import json

from archive import N, HERE, START, END, H, read, ensure, fingerprint
from calculate import Signals, Replay, budget, proposed
from reconcile import files, rows, name
from replicate import evidence

VIEW = HERE.parent / "checked"
RECEIPT = "4772eb84f236ed70d10fb7b68123fb10d58e5c7405f2f49689bebac4633c8308"


def diagnose(run, t):
    a = run.history[t]
    b = run.history[t+H]
    s = run.signal(t)
    nominal = budget(a.settled)
    full = len(a.open_units) >= run.slots
    late = t + 25*H >= END
    if full or late:
        return s, nominal, "full" if full else "late", "late" if late else "full"
    if not s:
        state = "no_signal"
    elif s in a.open_units:
        state = "held"
    else:
        bars = run.data[s]
        rule = run.constraints[s]
        previous = bars[t-H]
        at_d = proposed(rule, previous.close, nominal, previous.turnover, run.bp)
        at_e = proposed(rule, bars[t+H].open, min(nominal,budget(b.settled)),
                        bars[t].turnover, run.bp)
        if isinstance(at_d, str):
            state = "close_"+at_d
        elif isinstance(at_e, str):
            state = "open_"+at_e
        else:
            state = "accepted"
    return s, nominal, state, state


def main():
    ensure(evidence()==files(HERE/"Seal.json")["files"], "input dependency drift")
    ensure(fingerprint(VIEW/"Receipt.json")==RECEIPT, "corrected seal")
    for file, expected in files(VIEW/"Receipt.json")["files"].items():
        ensure(fingerprint(VIEW/file)==expected, file)
    for file, expected in files(HERE/"Receipt.json")["sha256"].items():
        ensure(fingerprint(HERE/file)==expected, file)
    independent = files(HERE/"Independent.json")["paths"]
    bars, _, rules = read()
    select = Signals(bars)
    by_path = defaultdict(dict)
    for row in rows(VIEW/"Reviews.csv"):
        d = int(row["D"])
        label = name(row)
        ensure(d not in by_path[label], ("repeat",d))
        by_path[label][d] = row
    ensure(set(by_path)==set(independent), "path roster")
    counts = Counter()
    overlapping=[]
    for label, reviews in by_path.items():
        slots,bp,method=label.split("-")
        run=Replay(bars,rules,select,int(slots),int(bp),method).replay()
        ensure(set(reviews)==set(range(START,END,6*H)), ("missing decision",label))
        accepted={event.D for event in run.events if event.kind=="buy"}
        for t, row in reviews.items():
            s, nominal, first, alternate = diagnose(run,t)
            fields = {"symbol":s or "", "budget":nominal, "occupied":len(run.history[t].open_units),
                      "original_cash":run.history[t].cash, "state":first,
                      "clock_first":alternate}
            for k,expected in fields.items():
                actual=row[k] if isinstance(expected,str) else N(row[k])
                ensure(actual==expected, (label,t,k,actual,expected))
            ensure((first=="accepted")== (t in accepted), ("admission",label,t))
            if first!=alternate:
                overlapping.append((label,t,first,alternate))
            counts["review_rows"]+=1
            counts["review_fields"]+=len(fields)
            counts["admissions"]+=int(first=="accepted")
    seen=set()
    old={(name(r),r["months"],r["by"]):r for r in rows(HERE.parent/"ledger/Without.csv")}
    for row in rows(VIEW/"Without.csv"):
        key=(name(row),row["months"],row["by"])
        ensure(key not in seen,key)
        seen.add(key)
        horizon="year" if row["months"]=="12" else "all16"
        field={"month":"month","trade":"trade","name":"asset"}[row["by"]]
        path=independent[key[0]]
        answer=path["omissions"][horizon][field]
        expected={
            "choice":str(answer["key"]),"gain":N(answer["contribution"]),
            "omitted":len(answer["removed"]),"accepted":answer["accepted"],
            "available":answer["accepted"]+len(answer["newly_failed"]),
            "rejected":len(answer["newly_failed"]),"closed":answer["closed"],
            "open_cost":N(answer["settled"])-N(answer["free"]),
            "queued":len(answer["queued"]),"net":N(answer["net"]),
            "original":N(path["intervals"][horizon]["net"]),
            "reached":str(N(answer["net"])>=int(row["months"])*4000)}
        for k,value in expected.items():
            got=row[k] if isinstance(value,str) else N(row[k])
            ensure(value==got, (key,k,value,got))
        ensure(N(row["net"])==N(old[key]["net"]), ("changed net",key))
        counts["changed_rows"]+=int(row!=old[key])
        counts["omission_fields"]+=len(expected)
        counts["omission_rows"]+=1
    ensure(len(seen)==48 and len(overlapping)==4 and counts["changed_rows"]==6, "coverage")
    result=dict(corrected_receipt=RECEIPT,checker=fingerprint(HERE/"corrections.py"),
                independent_receipt=fingerprint(HERE/"Receipt.json"),
                counts=counts,reason_order=overlapping,differences_remaining=[])
    output=HERE/"FinalComparison.json"
    if output.exists():
        ensure(files(output)==json.loads(json.dumps(result)), "changed review")
    else:
        with output.open("x",encoding="utf-8",newline="\n") as f:
            json.dump(result,f,indent=2,sort_keys=True)
            f.write("\n")
    print(counts, fingerprint(output))


if __name__=="__main__":
    main()
