"""Compare every published field to an independent reconstruction and reconcile fixed controls."""
from collections import Counter
import csv
from hashlib import sha256
import json
from independent import (EDGES, FEES, HERE, LAB, TEST, all_runs, bytestring, compressed,
                         digest, need, save, verified, windows)

KEY = ("group","window","rule","scenario","omitted")


def read(name, folder=TEST):
    with (folder / (name + ".csv")).open(encoding="utf-8",newline="") as f:
        yield from csv.DictReader(f)


def tag(row):
    return "|".join(row[x] for x in KEY)


def unpack(k):
    return dict(zip(KEY, k.split("|")))


def strings(row):
    return {k: "" if x is None else str(x) for k, x in row.items()}


def check(row, expected, key):
    other = strings(expected)
    if row != other:
        bad = [(k,row.get(k),other.get(k)) for k in sorted(row.keys()|other.keys())
               if row.get(k) != other.get(k)]
        raise ValueError((key,bad[:12]))


def keyed(name, identity):
    by_key = {}
    for record in read(name):
        k = identity(record)
        need(k not in by_key, ("duplicate",k))
        by_key[k] = record
    return by_key


def ledger_digest(name, folder=TEST, fixed_only=False):
    count = 0
    by_key = {}
    for row in read(name, folder):
        if fixed_only and row["rule"] != "fixed":
            continue
        k = tag(row)
        if k not in by_key:
            by_key[k] = sha256()
        by_key[k].update(bytestring(row))
        count += 1
    return count, {k:v.hexdigest() for k,v in by_key.items()}


def rows_digest(rows):
    result = sha256()
    for row in rows:
        result.update(bytestring(strings(row)))
    return result.hexdigest()


def trade_rows(k, r, earlier=False):
    for raw in r["sales"]:
        e = raw.copy()
        e["duration"] = e.pop("held")
        e["extensions"] = e.pop("renewals")
        if earlier:
            for field in ("duration","extensions","original_net","extension_delta"):
                del e[field]
        yield {**unpack(k), **e}


def review_rows(k, r):
    by_open = {e["entry"]:e for e in r["sales"]}
    for item in r["records"]:
        event = by_open.get(item["entry"])
        if event is None:
            need(r["missing"]["open_entry"] == item["entry"])
            cash, ticket = r["cash"],r["missing"]["open_stake"]
        else:
            cash, ticket = event["cash"]-event["received"],event["stake"]
        why = "same"
        if item["available"]<4:
            why="quorum"
        elif item["leader"] is None:
            why="none"
        elif not item["same"]:
            why="changed"
        elif not item["room"]:
            why="boundary"
        disposition = dict(carried="continued",gap_decision="missing_review_hour",
                           gap_due="missing_due",stop_before_due="stop_before_due",exit="sold")[item["result"]]
        if item["applied"] and event and event["exit"] == item["due"] and event["reason"]=="stop":
            disposition = "stop_at_due"
        row = dict(**unpack(k), entry=item["entry"],symbol=item["symbol"],stake=ticket,
                   decision=item["decision"], latest_bar=item["decision"]-3600, due=item["due"],
                   leader=item["leader"],observed=item["available"],reason=why,
                   approved=int(item["approved"]),effective=int(item["applied"]),
                   disposition=disposition,cash=cash)
        yield row


def expected_case(k, r):
    key = unpack(k)
    left, right = windows(key["group"])[key["window"]]
    missing = r["missing"] or {}
    c = Counter(r["counts"])
    fields = ("reviews","missing_histories","no_quorum","no_pick","busy","too_late","too_small",
              "missed_entry","stops","worse_gaps","sales","wins","disjoint","draw","paid",
              "received","raw","friction")
    net = r["net"]
    extended = [e for e in r["sales"] if e["renewals"]]
    out = dict(**key,start=left,end=right,**{f:c[f] for f in fields},symbols=r["symbols"],
               net=net,closed_net=r["closed_net"],cash=r["cash"],
               unpriced_at=missing.get("unpriced_at"), open_entry=missing.get("open_entry"),
               open_symbol=missing.get("open_symbol"), open_stake=missing.get("open_stake"),
               open_extensions=missing.get("renewals"),renewal_reviews=c["checks"],
               approvals=c["requests"],extensions=c["applied"],extended_sales=r["continued"],
               extended_wins=sum(e["net"]>0 for e in extended),
               extended_better=sum(e["extension_delta"]>0 for e in extended),
               extension_delta=r["first_difference"] if not missing else None,
               max_extensions=max((e["renewals"] for e in extended),default=0),
               closed_hours=r["duration"],max_hours=r["max_duration"],
               close_100=r["sale100"],renewals_to_100=r["extended100"])
    for label, stats in r["concentration"].items():
        best, pool = stats["amount"], stats["positive"]
        for f in ("amount","positive","name"):
            out[label+"_"+f] = stats[f]
        out["without_"+label] = stats["without"]
        out[label+"_share_positive"] = round(best/pool,9) if pool else None
        out[label+"_share_net"] = round(best/net,9) if net and net>0 else None
    return out


def expected_benchmarks(k, r):
    group, window, _, case, _ = k.split("|")
    for kind, item in r.get("passive",{}).items():
        need(item["endpoint_net"] is not None, "expected priced endpoints")
        yield dict(group=group,window=window,scenario=case,reference=kind,symbol=item["symbol"],
                   entry=item["start"],exit=item["end"],stake=item["stake"],missing_hours=item["gaps"],
                   first_gap=item["first_gap"],net=item["net"],endpoint_net=item["endpoint_net"])


def ref_key(row):
    return tuple(row[v] for v in ("group","window","scenario","reference"))


def comparisons(runs):
    out = {}
    def strict(a,b=0):
        return None if a is None or b is None else a>b
    for g in EDGES:
        for w in windows(g):
            def path(rule="renew",case="standard"):
                return runs[f"{g}|{w}|{rule}|{case}|"]
            x, y = path(), path("fixed")
            c, d = Counter(x["counts"]), Counter(y["counts"])
            n, f = x["net"], y["net"]
            complete = None not in (n,f)
            stress = path(case="stress")["net"]
            adverse = path(case="sale15")["net"]
            sol, first = (x["passive"][ref]["net"] for ref in ("sol","first"))
            omitted = [r["net"] for k,r in runs.items() if k.startswith(f"{g}|{w}|renew|standard|") and not k.endswith("|")]
            need(len(omitted)==7)
            worst = min(omitted) if None not in omitted else None
            checks = {"any_extension": c["applied"]>=1, "at_least_100": c["sales"]>=100,
                      "fewer_sales": c["sales"]<d["sales"] if complete else None,
                      "lower_friction": c["friction"]<d["friction"] if complete else None,
                      "beat_cash":strict(n), "beat_fixed":strict(n,f), "beat_sol":strict(n,sol),
                      "beat_first":strict(n,first), "stress_positive":strict(stress),
                      "sale15_positive":strict(adverse)}
            for criterion in ("sale","month","asset"):
                checks["drop_best_"+criterion]=strict(x["concentration"][criterion]["without"])
            checks["exclusions_positive"]=strict(worst)
            original = (all(checks[k] for k in ("at_least_100","beat_cash","beat_sol","stress_positive","drop_best_sale"))
                        if w in ("validation","later") else None)
            delta = x["first_difference"] if n is not None else None
            out[g,w] = dict(group=g,window=w,net=n,sales=c["sales"],extensions=c["applied"],
                            extended_sales=x["continued"],fixed_net=f,fixed_sales=d["sales"],hold_sol=sol,
                            first_hold=first,stress_net=stress,sale15_net=adverse,net_difference=n-f if complete else None,
                            gross_change=c["raw"]-d["raw"] if complete else None,
                            friction_saved=d["friction"]-c["friction"] if complete else None,
                            extension_delta=delta,remainder=n-f-delta if complete else None,
                            worst_exclusion=worst,positive_exclusions=sum(strict(z) is True for z in omitted),
                            unpriced_exclusions=omitted.count(None),**checks,
                            failures="|".join(s for s,v in checks.items() if v is False),
                            undefined="|".join(s for s,v in checks.items() if v is None),
                            passes=all(checks.values()),original_gate=original)
    return out


def main():
    source = verified()
    need(source=="62431d25c51ff5c9e5cad4b6f4fa55073ef0b1a889ffd6b91f0fbf8af1795003")
    need(digest(HERE/"independent.json")=="a281134c470c0e7cc799d84cfda9f41cc5ae6cc33b0e83ea32ac52b1ca820a25")
    sealed = json.loads((HERE/"independent.json").read_bytes())
    need(sealed["source"]==source and sealed["code"]==digest(HERE/"independent.py"))
    data = sealed["runs"]
    info = json.loads((TEST/"receipt.json").read_bytes())["sealed"]
    need(info["source_seal"]==source)
    for name, row in info["files"].items():
        need(digest(TEST/name)==row["sha256"])
    cases = keyed("cases",tag)
    controls = {tag(row):row for row in read("cases",LAB/"teams"/"low_turnover") if row["rule"]=="fixed"}
    n_previous, old = ledger_digest("trades",LAB/"teams"/"low_turnover",True)
    original = {}
    for group,b in json.loads((LAB/"run01"/"arm-10.json").read_bytes())["books"].items():
        for item in b["outcomes"]:
            original["|".join((group,item["phase"],"fixed",item["scenario"],""))] = item
    n_early = sum(q["n"] for q in original.values())
    receipt_controls = dict(fixed_paths=len(old),fixed_rows=n_previous,round1_paths=len(original),round1_rows=n_early)
    need(info["controls"]==receipt_controls)
    passive = keyed("passive",ref_key)
    tests = keyed("comparisons",lambda x:(x["group"],x["window"]))
    n_sales, ledgers = ledger_digest("trades")
    n_votes, votes = ledger_digest("renewals")
    counts = {"trades.csv":n_sales, "renewals.csv":n_votes,"cases.csv":len(cases),
              "passive.csv":len(passive),"comparisons.csv":len(tests)}
    need(counts=={name:obj["rows"] for name,obj in info["files"].items()})
    for gwin, expected in comparisons(data).items():
        check(tests.pop(gwin),expected,gwin)
    status = Counter()
    unpriced = Counter()
    missing_extended = 0
    gaps = Counter()
    for k, r in all_runs():
        need(compressed(r)==data[k],("replayed output changed",k))
        if r["missing"]:
            event = r["missing"]
            unpriced[event["open_symbol"]+"|"+str(event["unpriced_at"])]+=1
            missing_extended += int(event["renewals"]>0)
        current = expected_case(k,r)
        check(cases.pop(k), current, k)
        if r["sales"]:
            need(rows_digest(trade_rows(k,r)) == ledgers.pop(k),("trade fields",k))
        if r["records"]:
            decisions = list(review_rows(k,r))
            status.update(row["disposition"] for row in decisions)
            need(rows_digest(decisions) == votes.pop(k),("decision fields",k))
        if current["rule"]=="fixed":
            need(rows_digest(trade_rows(k,r,True)) == old.pop(k),("prior fixed sales",k))
            earlier = controls.pop(k)
            check({s:earlier[s] for s in earlier.keys()&current.keys()},
                  {s:current[s] for s in earlier.keys()&current.keys()},k)
        if k in original:
            archived = original.pop(k)
            fields = ("decision","symbol","entry","exit","reason","stake","ratio","net","cash")
            need([[s[f] for f in fields] for s in r["sales"]]==archived["trades"],k)
            need(archived["net"]==r["net"] and archived["draw"]==current["draw"])
        for baseline in expected_benchmarks(k,r):
            check(passive.pop(ref_key(baseline)),baseline,k)
            if baseline["first_gap"] is not None:
                gaps[baseline["symbol"]+"|"+str(baseline["first_gap"])]+=1
    need(not any((ledgers,votes,cases,old,original,controls,tests,passive)))
    evidence={s:digest(HERE/s) for s in ("edges.json","edges.py","independent.json","independent.py","compare.py")}
    report=dict(source=source,primary=digest(TEST/"receipt.json"),evidence=evidence,verified_fields=counts,
                prior=receipt_controls,dispositions=status,unpriced=unpriced,unpriced_extended=missing_extended,
                passive_missing=gaps)
    save("receipt.json",(json.dumps(report,indent=2,sort_keys=True)+"\n").encode())
    print("Checked all fields",counts,status,unpriced,missing_extended,gaps)


if __name__=="__main__":
    main()
