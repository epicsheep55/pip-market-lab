"""Post-score challenge of the saved event stream using exact rational amounts.

Does not import either simulator or choose investments. Independently bound sale
lots and check that stop and time sales respect the recorded chronology.
"""
from collections import defaultdict
import csv
from datetime import UTC, datetime
from decimal import Decimal, getcontext
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
import json
from pathlib import Path

getcontext().prec = 60
ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
H = 3600
START = int(datetime(2025,8,1,tzinfo=UTC).timestamp())
LIMIT = int(datetime(2026,12,1,tzinfo=UTC).timestamp())


def stamp(path):
    return sha256(path.read_bytes()).hexdigest()


def money(x):
    return str(Decimal(x.numerator) / Decimal(x.denominator))


def must(value, label):
    if not value:
        raise ValueError(label)


def scrutinize(tape, spec, paths, label, events):
    slots,bp,method=label.split("-")
    slots,bp=int(slots),int(bp)
    buys={int(r["D"]): r for r in events if r["kind"]=="buy"}
    fills=defaultdict(list)
    capital=F(40000)
    cash=F(40000)
    occupied={}
    checks=0
    seen=set()
    for r in events:
        t,s=int(r["t"]),r["symbol"]
        if r["kind"]=="end":
            must((F(r["qty"]),F(r["px"]),F(r["value"]))==(len(occupied),cash,capital),
                 ("checkpoint", label, t))
            checks+=1
            continue
        if r["kind"]=="passive":
            continue
        must((t,s) not in seen, ("duplicated symbol allowance",t,s))
        seen.add((t,s))
        d=int(r["D"])
        q,p,v,left=map(F,(r["qty"],r["px"],r["value"],r["left"]))
        if r["kind"]=="buy":
            must(d+H==t and d%(6*H)==0 and s not in occupied and len(occupied)<slots,
                 ("invalid buy",d))
            occupied[s]=q
            cash-=v
            must(v==q*p*F(1001,1000) and cash>=0, ("invalid debit",d))
        else:
            must(occupied[s]==left+q and v==p*q*F(999,1000), ("bad credit",t,s))
            cash+=v
            capital+=v-q*F(buys[d]["px"])*F(1001,1000)
            if left:
                occupied[s]=left
            else:
                del occupied[s]
            fills[d].append(r)
    must(not occupied and cash==capital and checks==17, "closing balances")
    count=stops=late=attempts=bad_stops=delayed_stops=max_lag=0
    worst=F(0)
    worst_decision=None
    lengthiest=None
    for d,b in buys.items():
        s=b["symbol"]
        candles=tape[s]
        r=spec[s]
        tick,unit,min_base,max_base,min_quote,max_quote,min_funds=map(F,(
            r["priceIncrement"],r["baseIncrement"],r["baseMinSize"],r["baseMaxSize"],
            r["quoteMinSize"],r["quoteMaxSize"],r["minFunds"]))
        t=int(b["t"])
        entry=F(b["px"])
        original=F(b["qty"])
        must(entry==tick*ceil(F(candles[t]["open"])*(10000+bp)/(10000*tick)), d)
        must(original*entry*100<=F(candles[t-H]["turnover"]), ("buy turnover",d))
        due=t+24*H
        tag="time"
        for k in range(t,due,H):
            if 100*F(candles[k]["low"])<=85*entry:
                due=k+H
                tag="stop"
                break
        remaining=original
        total=F(0)
        for i,row in enumerate(fills[d]):
            sale=int(row["t"])
            must(sale==due+i*H and row["reason"]==tag, ("sell chronology",d,sale))
            px=tick*floor(F(candles[sale]["open"])*(10000-bp)/(10000*tick))
            must(px==F(row["px"]) and px>0, ("sell ticks",d,sale))
            capacity=F(candles[sale-H]["turnover"])/100 if method=="patient" else max_quote
            low=max(min_base,min_quote/px,min_funds/px)
            high=min(remaining,max_base,max_quote/px,capacity/px)
            # Either clear everything, or use the largest whole amount below
            # the residual threshold, including the zero-order possibility.
            if low<=remaining<=high:
                best=remaining
            else:
                best=unit*floor(min(high,remaining-low)/unit)
                if best<low:
                    best=F(0)
            must(best==F(row["qty"]), ("wrong lot count",d,sale))
            remaining-=best
            total+=F(row["value"])
        must(remaining==0, ("unclosed",d))
        if int(fills[d][-1]["t"]) >= LIMIT:
            continue
        count+=1
        attempts+=len(fills[d])
        delay=len(fills[d])-1
        late+=delay>0
        if delay>max_lag:
            max_lag=delay
            lengthiest=dict(symbol=s,review=d,due=due,reason=tag,hours=delay)
        if tag=="stop":
            stops+=1
            delayed_stops+=delay>0
            loss=1-total/F(b["value"])
            bad_stops+=loss>F(15,100)
            if loss>worst:
                worst=loss
                worst_decision=dict(symbol=s,review=d,due=due)
    expected=paths[label]["intervals"]["all16"]
    must((count,stops,attempts,late,max_lag)==(expected["closed"],expected["stops"],
        expected["filled"]+expected["no_fill"],expected["deferred_count"],
        expected["max_delay_hours"]), ("summary counts",label))
    return dict(through="2026-12-01 00:00 UTC exclusive", completed=count, stops=stops,
        sell_attempts=attempts,delayed=late,delayed_stops=delayed_stops,
        stops_exceeding_15pct_loss=bad_stops, worst_stop_net_loss_pct=money(100*worst),
        worst_stop=worst_decision, longest_delay=lengthiest, all_checkpoint_checks=checks)


def main():
    receipt=json.loads((ROOT/"Receipt.json").read_bytes())
    for key,v in receipt["sha256"].items():
        must(stamp(ROOT/key)==v,key)
    for k,v in json.loads((ROOT/"Seal.json").read_bytes())["files"].items():
        must(stamp(LAB/k)==v,k)
    spec={item["baseCurrency"]:item for item in json.loads(
        (LAB/"teams/spot_fit_213/kucoin_rules.json").read_bytes())["items"]}
    tape={}
    for s in spec:
        with (LAB/f"venue_public/{s}.csv").open(encoding="ascii",newline="") as f:
            tape[s]={int(row["epoch"]):row for row in csv.DictReader(f)}
    results=json.loads((ROOT/"Independent.json").read_bytes())
    grouped=defaultdict(list)
    with (ROOT/"Check.csv").open(encoding="ascii",newline="") as f:
        for row in csv.DictReader(f):
            grouped["-".join([row["slots"],row["bp"],row["rule"]])].append(row)
    must(set(grouped)==set(results["paths"]), "coverage")
    findings={key:scrutinize(tape,spec,results["paths"],key,values) for key,values in grouped.items()}
    paired={}
    for k in grouped:
        if "patient" not in k:
            continue
        def accepted(key):
            return {(int(r["D"]),r["symbol"]) for r in grouped[key]
                    if r["kind"]=="buy" and int(r["t"])<LIMIT}
        direct=accepted(k.replace("patient","immediate"))
        patient=accepted(k)
        paired[k]=dict(both=len(direct&patient),only_immediate=sorted(direct-patient),
                       only_patient=sorted(patient-direct))
    content=dict(aftercheck_sha256=stamp(Path(__file__)),receipt_sha256=stamp(ROOT/"Receipt.json"),
                 scope="Post-score exact arithmetic on saved fills and clocks. No parameter changes.",
                 outcomes=findings,paired_decisions=paired)
    path=ROOT/"Aftercheck.json"
    if path.exists():
        must(json.loads(path.read_bytes())==json.loads(json.dumps(content)), "challenge changed")
    else:
        with path.open("x",encoding="utf-8",newline="\n") as f:
            json.dump(content,f,indent=2,sort_keys=True)
            f.write("\n")
    print(stamp(path))


if __name__=="__main__":
    main()
