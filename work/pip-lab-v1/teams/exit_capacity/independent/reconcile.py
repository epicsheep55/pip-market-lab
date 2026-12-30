"""Compare sealed artifacts only. Does not read or import the lead's economics."""
import csv
from collections import Counter
from decimal import Decimal as N, getcontext
from hashlib import sha256
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
getcontext().prec = 60


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def files(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def name(row):
    return "-".join([row["slots"], row["bp"], row["rule"]])


def events(path):
    data = {}
    kinds = Counter()
    for r in rows(path):
        key = (name(r), r["kind"], r["t"], r["D"], r["symbol"])
        if key in data:
            raise ValueError(("duplicate", key))
        data[key] = (r["reason"],) + tuple(N(r[k]) if r[k] else None
                                          for k in ("qty","px","value","left"))
        kinds[r["kind"]] += 1
    return data, kinds


def main(sub, filename):
    lead = ROOT.parent / sub
    receipt = files(lead/"Receipt.json")
    for f, info in receipt["files"].items():
        if digest(lead/f) != info["sha256"]:
            raise ValueError(("lead pin", f))
    for f, pin in files(ROOT/"Receipt.json")["sha256"].items():
        if digest(ROOT/f) != pin:
            raise ValueError(("independent pin", f))
    issues, count = [], Counter()
    def field(group, key, a, b):
        if a != b:
            issues.append(dict(scope=group, key=key, lead=a, independent=b))
        else:
            count[group] += 1

    left, kinds = events(lead/"Check.csv")
    right, _ = events(ROOT/"Check.csv")
    for key in sorted(left.keys() | right.keys()):
        field("event", key, left.get(key), right.get(key))
    trial = files(ROOT/"Independent.json")["paths"]
    for row in rows(lead/"Accounts.csv"):
        path = name(row)
        period = dict(year="year", following="later", sixteen="all16", partial="partial")[row["period"]]
        own = trial[path]["intervals"][period]
        keys = dict(settled="settled", marked="marked", free="free", net="net", completed="closed",
                    unmatched_basis="unreturned_cost", buys="buy_count", executions="filled",
                    partial_fills="partial_orders", no_fill="no_fill", delayed="deferred_count",
                    max_delay="max_delay_hours", stops="stops")
        for a,b in keys.items():
            field("period", [path,period,a], N(row[a]), N(own[b]))
        costs = own["realized_costs"]
        for a,b in [("gross","open_move"),("charge","fees")]:
            field("costs", [path,period,a], N(row[a]), N(costs[b]))
        field("costs", [path,period,"friction"], N(row["adverse"])+N(row["rounding"]),
              N(costs["adverse_and_ticks"]))
        for series, metric in [("settled","settled_drawdown"),("mark","marked_drawdown")]:
            for suffix, attr in [("peak","peak"),("dd","max_dollars"),("dd_fraction","max_fraction")]:
                col=series+"_"+suffix
                field("drawdown", [path,period,col], N(row[col]), N(own[metric][attr]))
    for row in rows(lead/"Months.csv"):
        path=name(row)
        month=row["month"]
        own=trial[path]["monthly"][month]
        keys=dict(settled="settled",mark="marked",cash="free",net="net",basis="unreturned_cost",
                  closed="closed",purchases="buy_count",sale_orders="filled")
        for a,b in keys.items():
            field("month",[path,month,a],N(row[a]),N(own[b]))
        field("month",[path,month,"positions"],int(row["positions"]),len(own["remaining"]))
        field("month",[path,month,"queued"],int(row["queued"]),len(own["queued"]))
    for row in rows(lead/"Without.csv"):
        path = name(row)
        horizon = "year" if row["months"]=="12" else "all16"
        attr = "asset" if row["by"]=="name" else row["by"]
        own = trial[path]["omissions"][horizon][attr]
        values = dict(gain=N(own["contribution"]), omitted=len(own["removed"]),
                      accepted=own["accepted"],rejected=len(own["newly_failed"]),
                      closed=own["closed"],net=N(own["net"]),open_cost=N(own["settled"])-N(own["free"]),
                      queued=len(own["queued"]))
        for k,v in values.items():
            field("omission", [path,horizon,attr,k], N(row[k]), v)
        field("omission",[path,horizon,attr,"choice"],row["choice"],str(own["key"]))
    # Match review paths by their complete accepted (D,symbol) sets. Ambiguous
    # slots column in v1 is recorded separately from individual economic fields.
    raw = rows(lead/"Reviews.csv")
    if len(raw)!=16448:
        raise ValueError("unexpected number of review records")
    matched=set()
    for i in range(0,len(raw),2056):
        bundle=raw[i:i+2056]
        actual={(r["D"],r["symbol"]) for r in bundle if r["state"]=="accepted"}
        r=bundle[0]
        paths=[p for p in trial if p.endswith("-"+r["bp"]+"-"+r["rule"]) and
               {(k[3],k[4]) for k in right if k[0]==p and k[1]=="buy"}==actual]
        if len(paths)!=1 or paths[0] in matched:
            raise ValueError(("review identity",i))
        path=paths[0]
        matched.add(path)
        field("review_identity",path,sorted(set(x["slots"] for x in bundle)),[path.split("-")[0]])
        labels={"late":"too_late","close_turnover":"D_turnover","open_turnover":"E_turnover",
                "accepted":"bought"}
        totals=Counter(labels.get(x["state"],x["state"]) for x in bundle)
        expected=trial[path]["reviews"]
        for k in sorted(totals.keys()|expected.keys()):
            field("review_reasons",[path,k],totals[k],expected.get(k,0))
        field("review_eligibility",path,totals["too_late"]+totals["full"],
              expected.get("too_late",0)+expected.get("full",0))
    result=dict(lead=sub, lead_pin=receipt["pin"], lead_receipt=digest(lead/"Receipt.json"),
                independent_receipt=digest(ROOT/"Receipt.json"), checker=digest(Path(__file__)),
                counts=kinds, exact=count, exceptions=issues)
    out=ROOT/filename
    payload=json.dumps(result,indent=2,sort_keys=True,default=str)+"\n"
    if out.exists():
        if out.read_text(encoding="utf-8")!=payload:
            raise ValueError("reconciliation changed")
    else:
        with out.open("x",encoding="utf-8",newline="\n") as f:
            f.write(payload)
    print(count,Counter(x["scope"] for x in issues))
    print(digest(out))


if __name__=="__main__":
    main(*sys.argv[1:])
