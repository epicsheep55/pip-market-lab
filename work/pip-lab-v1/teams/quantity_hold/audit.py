"""Check serialized evidence, resolved balances and accounting independently of score.py."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

import csv
from collections import defaultdict,Counter
from datetime import datetime
from decimal import Decimal as D, getcontext, ROUND_FLOOR, ROUND_CEILING
import io
import json
from record import HERE, read, hash_of, check, require_version, output, encode

getcontext().prec = 60
EPS = D("1e-38")


def eq(a,b):
    check(abs(D(a)-D(b)) < EPS, f"Amount mismatch {a} {b}")


def groups(label):
    data = defaultdict(list)
    for row in csv.DictReader(io.StringIO(read(HERE/label).decode("ascii"))):
        data[row["case"]].append(row)
    return data


def load_json(name):
    return json.loads(read(HERE/name))


def utc(t):
    return int(datetime.fromisoformat(t).timestamp())


def check_account(key,a,meta,ledger,reviews,months,assets,rules):
    window, adverse, kind = key.split("/")
    bp = D(adverse)/10_000
    check(int(meta["sales"])==len(a["sales"])==len(ledger),"Sales count")
    check(len(reviews)==a["reviews"] and sum(x["disposition"]=="sale" for x in reviews) == len(ledger),
          "Review coverage")
    check(len(assets)==7 and sum(int(x["sales"]) for x in assets)==len(ledger),"Asset totals")
    check(sum(int(x["sales"]) for x in months)==len(ledger),"Sale months")
    eq(sum(D(x["closed_net"]) for x in months),a["closed_net"])
    eq(sum(D(x["closed_net"]) for x in assets),a["closed_net"])
    eq(sum(D(x["closed_fees"]) for x in months),a["money"]["fees"])
    start = peak = D(8)
    draw = D(0)
    prev = -1
    stops = 0
    for t,x in zip(a["sales"],ledger,strict=True):
        d,s,e,xhour,why,q,p,out,paid,received,net,cash = t
        check(d==utc(x["decision_utc"]) and e==utc(x["entry_utc"]) and xhour==utc(x["exit_utc"]),
              "UTC timestamps")
        check(d > prev and d % 21600 == 0 and e == d+3600 and xhour >= e, "Sale overlap")
        if kind != "sol":
            check((why=="stop" and xhour<e+86400) or (why=="time" and xhour==e+86400),
                  "Hold time")
        check(s==x["symbol"] and why==x["reason"],"Position identity")
        for field,value in zip(("units","buy","sale","debit","credit","net","settled"),t[5:],strict=True):
            eq(x[field],value)
        q,p,out,paid,received,net,cash = map(D,t[5:])
        cap = min(D(".62"),D(".82"),start/D(10))
        eq(x["cap"],cap)
        check(paid<=cap and q*p+EPS>=D(".42"), "Budget")
        r = {k:D(v) for k,v in rules[s].items()}
        eq(p, (D(x["raw_open"])*(1+bp)/r["tick"]).to_integral_value(rounding=ROUND_CEILING)*r["tick"])
        eq(out, (D(x["raw_exit"])*(1-bp)/r["tick"]).to_integral_value(rounding=ROUND_FLOOR)*r["tick"])
        stress = (p*D(".85")*(1-bp)/r["tick"]).to_integral_value(rounding=ROUND_FLOOR)*r["tick"]
        eq(stress,x["stress_sale_price"])
        if kind != "frac":
            check(r["minimum"] <= q <= r["maximum"] and q % r["step"] == 0, "Base constraint")
            check((q+r["step"])*p*D("1.001") > cap, "Nonmaximal purchase")
            for check_px in (p,out,stress):
                check(check_px % r["tick"] == 0 and max(r["quote_min"],r["min_funds"]) <=
                      q*check_px <= r["quote_max"], "Tick or quote constraint")
        else:
            eq(cap,paid)
        eq(p*q,x["principal"])
        eq(p*q*D("1.001"),paid)
        eq(out*q*D(".999"),received)
        eq(received-paid,net)
        eq(start+net,cash)
        eq(q*(p+out)*D(".001"),x["fees"])
        eq(q*(D(x["raw_exit"])-D(x["raw_open"])),x["gross"])
        eq(D(x["gross"])-D(x["fees"])-D(x["adverse_and_ticks"]),net)
        start = cash
        peak = max(peak,cash)
        draw = max(draw,peak-cash)
        prev = xhour
        stops += int(why=="stop")
    eq(draw,a["settled_dd"])
    eq(start-D(8),a["closed_net"])
    eq(peak,a["peak"])
    check(D(a["marked_dd"])+EPS>=draw and a["stops"]==stops, "Risk")
    if a["unresolved"] is None:
        eq(start,a["cash"])
        eq(start,meta["cash"])
        eq(start,months[-1]["cash_remaining"])
        eq(max(D(0),start-D(8)),meta["transfer_room"])
    else:
        check(a["cash"] is None and a["net"] is None and not meta["cash"] and
              not meta["net"],"Improper terminal")
    return len(ledger)


def audit():
    report = load_json("Receipt.json")
    for k,pin in report["outputs"].items():
        check(hash_of(read(HERE/k))==pin,k)
    diag = load_json("DiagnosticReceipt.json")
    for k,pin in diag["outputs"].items():
        check(hash_of(read(HERE/k))==pin,k)
    cases = load_json("Accounts.json")
    rules = load_json("Rules.json")
    coverage = load_json("Coverage.json")
    source = load_json("Source.json")
    check(all(source["missing"][s]==len(meta["missing"])
              for s,meta in coverage["series"].items()),"Missing hours")
    meta = {r["window"]+"/"+r["adverse_bp"]+"/"+r["kind"]:r
            for r in csv.DictReader(io.StringIO(read(HERE/"Accounts.csv").decode("ascii")))}
    sales,reviews,months,assets = [groups(k+".csv") for k in ("Sales","Reviews","Monthly","Assets")]
    check(set(cases)==set(meta)==set(reviews)==set(assets) and len(cases)==54,"Expected cases")
    rows = sum(check_account(k,a,meta[k],sales[k],reviews[k],months[k],assets[k],rules)
               for k,a in cases.items())
    check(rows == coverage["rows"], "Row count")
    return dict(primary=hash_of(read(HERE/"Receipt.json")),diagnostic=hash_of(read(HERE/"DiagnosticReceipt.json")),
                source=hash_of(read(HERE/"Source.json")),audit=hash_of(read(HERE/"audit.py")),
                cases=len(cases),sales=rows,reviews=sum(map(len,reviews.values())),
                months=sum(map(len,months.values())),assets=sum(map(len,assets.values())),
                total_unresolved=sum(a["unresolved"] is not None for a in cases.values()))


if __name__ == "__main__":
    require_version()
    action, = sys.argv[1:]
    check(action in ("issue","repeat"),"Use explicit action")
    report = audit()
    print("Audit.json",output("Audit.json",encode(report),action=="issue"),report)
