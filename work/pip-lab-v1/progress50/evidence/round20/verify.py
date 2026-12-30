"""Independent check of prior-close eligibility and recorded holdings. No vote formulas rerun."""
import csv
import hashlib
import importlib.util
import json
import sys
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from decimal import Decimal as D
from itertools import product
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
C=HERE/"calculator"
E=HERE.parent
ORIG=E/"round7/calculator"
LONG=E/"round16/calculator"
LOT=E/"round17/verify.py"
TAPES=E/"round5/calculator"
PINS={
    BASE/"feasible/Plan.md":"912ed765e2b4a07c15f7e25af526bbe956c7cd52c13f269781ba3200beee181d",
    BASE/"support/Earlier.csv":"1d497cfd201e83c4acdea9233f106a984717a86ff7e6e65e4026689610f33cae",
    BASE/"Nominations.csv":"3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
    ORIG/"Choices.csv":"2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200",
    ORIG/"Accounts.csv":"a9fcbe58488217157624d3057717534b9ae455defd27beb7358318ca3badcf4c",
    ORIG/"Sales.csv":"ef86d0ac39c5fa4a1c58319a71e71eed22a3c998077926cf3c309c9ec3151735",
    LONG/"Accounts.csv":"09143d0c1fcf91d5979f896ab3b047deccad28da3e018da00bb52d53703dd32c",
    LONG/"Sales.csv":"e88463aedbfe1cf8a29404b6b6f512a6a81f45eb30970d0f24073ff5f21d3a73",
    LOT:"062421a90cbdd4c1d36ae1aea316abc8551fdd13807f8c5d70c84697a384825f",
    TAPES/"replay.py":"0ba543957918903dc316937c9ed66da9c8c4888a21cd5322abf40ecf7b07f063",
    C/"choose.py":"72d9d4f6a07ba9cdab468ef8aa53a97f312b2f4820a919f33e4c9e3fbb851a55",
    C/"Frozen.json":"730a49a169a76e8ef3430330b3774deefc4954b5048a39de673d3974eb82af69",
}
PERIODS=("early","later","recent")
MODES=("daily","continuation")
FEES=("0","200")
CASES=set(product(PERIODS,MODES,FEES))
H=timedelta(hours=1)
SYMBOLS=set("BNB BTC ETH SOL TAO XRP ZEC".split())


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def load(file):
    with file.open(encoding="utf-8-sig",newline="") as fp:
        yield from csv.DictReader(fp,strict=True)


def reader():
    for file,pin in PINS.items():
        assert sha(file)==pin,file
    spec=importlib.util.spec_from_file_location("prior_lot_audit",LOT)
    lot=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lot)
    lot.boundaries()
    sys.path.insert(0,str(TAPES))
    import replay
    specs,archive=replay.get_inputs()
    return replay,lot,specs,archive


def raw_votes():
    panel=defaultdict(dict)
    for file in ("support/Earlier.csv","Nominations.csv"):
        for r in load(BASE/file):
            rule=r["rule"]
            if rule=="robustness/omit_jump" or rule.startswith("ideas/"):
                slot=panel[r["decision_utc"]]
                assert rule not in slot and r["symbol"] in SYMBOLS|{""}
                slot[rule]=r["symbol"]
    assert len(panel)==3584 and all(len(a)==9 for a in panel.values())
    return {t:Counter(s for s in slot.values() if s) for t,slot in panel.items()}


def winner(counts):
    qualified={s:v for s,v in counts.items() if v>=2}
    best=max(qualified.values(),default=0)
    names=[s for s,v in qualified.items() if v==best]
    return names[0] if len(names)==1 else ""


def screen(votes,closes,lot,rules,cap,fixed):
    # This function receives only the close immediately preceding the decision.
    keep={s:n for s,n in votes.items() if lot.lot(rules[s],closes[s],cap,fixed) is not None}
    pick=winner(keep)
    return pick, "|".join(sorted(votes.keys()-keep.keys())), sum(keep.values()), keep.get(pick,0)


def fields(r):
    return r["symbol"],r["removed"],int(r["remaining_votes"]),int(r["winner_votes"])


def verify_schedules(replay,lot,rules,tapes):
    frozen=json.loads((C/"Frozen.json").read_bytes())
    assert all(sha(C/name)==pin for name,pin in frozen["outputs"].items())
    assert not frozen["exact_catalog_matches"] and not frozen["neighboring_catalog_checks"]
    known=raw_votes()
    baseline={r["decision_utc"]:r["plurality"] for r in load(ORIG/"Choices.csv")}
    assert baseline.keys()==known.keys()
    assert all(winner(known[t])==baseline[t] for t in baseline)
    expected={}
    closes={}
    for period in ("early","later"):
        for h in range(*replay.PERIODS[period],6):
            t=replay.stamp(period,h)
            closes[t]={s:tapes[period][s][h-1].close for s in known[t]}
            for fee in FEES:
                expected[t,fee]=screen(known[t],closes[t],lot,rules,D(".62"),D(fee)/1000000)
    assert len(expected)==7168
    seen=set()
    grouped=defaultdict(list)
    for r in load(C/"Choices.csv"):
        t,fee=r["decision_utc"],r["micro"]
        assert (t,fee) not in seen and expected[t,fee]==fields(r),(t,fee)
        assert baseline[t]==r["original"]
        seen.add((t,fee))
        grouped[r["period"],fee].append((t,r["symbol"]))
    assert seen==set(expected)
    signed=set()
    for r in load(C/"Schedules.csv"):
        p,f=r["period"],r["micro"]
        series=grouped[p,f]
        assert [t for t,s in series]==[replay.stamp(p,h) for h in range(*replay.PERIODS[p],6)]
        assert hashlib.sha256(",".join(s for t,s in series).encode("ascii")).hexdigest()==r["sha256"]
        assert int(r["nominations"])==sum(bool(s) for t,s in series)
        assert int(r["changed"])==sum(s!=baseline[t] for t,s in series)
        assert (p,f) not in signed
        signed.add((p,f))
    assert signed==set(product(("early","later"),FEES))
    print("Verified 3,584 original picks and 7,168 prior-close choices under two charges")
    return known,closes,expected,baseline


def buckets(file):
    data=defaultdict(list)
    for r in load(C/file):
        data[r["period"],r["mode"],r["micro"]].append(r)
    assert set(data)==CASES
    return data


def baseline_records():
    accounts,ledger={},defaultdict(dict)
    for folder,mode in ((ORIG,"daily"),(LONG,"continuation")):
        for file in ("Accounts.csv","Sales.csv"):
            for r in load(folder/file):
                if r["micro"] not in FEES or r.get("strategy","plurality")!="plurality":
                    continue
                key=r["period"],mode,r["micro"]
                if file=="Accounts.csv":
                    assert key not in accounts
                    accounts[key]=r
                else:
                    index=r["decision"],r["symbol"]
                    assert index not in ledger[key]
                    ledger[key][index]=r
    assert set(accounts)==set(ledger)==CASES
    return accounts,ledger


def verify_case(case,summary,log,trades,reference,prior,ctx,votes):
    r,lot,rules,tapes=ctx
    original,closes,expected,old=votes
    period,mode,micro=case
    tape=tapes[period]
    fixed=D(micro)/1000000
    start,end=r.PERIODS[period]
    assert D(summary["control"])==D(reference["cash"])
    assert D(summary["passive"])==D(reference["passive"])
    assert int(summary["missing"])==int(summary["unresolved"])==0
    dates={tx["decision"]:tx for tx in trades}
    assert len(dates)==len(trades)==int(summary["sales"])
    assert list(dates)==sorted(dates)
    position_end=-1
    cash=peak=D(8)
    draw=D(0)
    profits=[]
    assets=Counter()
    counts=Counter()
    for h,review in zip(range(start,end,6),log,strict=True):
        t=r.stamp(period,h)
        assert review["decision"]==t and review["original"]==old[t]
        picked=expected[t,micro]
        status=review["status"]
        counts[status]+=1
        if h<=position_end or h+25>=end:
            assert status==("busy" if h<=position_end else "late"),(case,t,status)
            assert not review["available"] and not review["cap"] and t not in dates
            assert not review["units"] and not review["debit"]
            assert fields(review)==picked
            continue
        cap=min(D(".62"),cash/10)
        assert D(review["available"])==cash and D(review["cap"])==cap
        if cap<D(".62"):
            picked=screen(original[t],closes[t],lot,rules,cap,fixed)
            counts["reduced"]+=1
        assert fields(review)==picked,(case,t,fields(review),picked)
        symbol=picked[0]
        if not symbol:
            assert status=="blank" and t not in dates and not review["units"] and not review["debit"]
            continue
        # The opening is first consulted only after the entire vote, timestamp and balance match.
        rule=rules[symbol]
        order=lot.lot(rule,tape[symbol][h+1].opening,cap,fixed)
        if order is None:
            assert status=="open" and t not in dates and not review["units"] and not review["debit"]
            continue
        assert status=="bought"
        tx=dates.pop(t)
        assert tx["symbol"]==symbol and D(tx["cap"])==cap
        assert order==tuple(D(tx[x]) for x in ("units","buy","debit"))
        q,buy,debit=order
        assert q==D(review["units"]) and debit==D(review["debit"])
        stamp=datetime.fromisoformat(t)
        assert datetime.fromisoformat(tx["entry"])==stamp+H
        age=datetime.fromisoformat(tx["exit"])-stamp
        position_end=h+age//H
        assert age%H==timedelta(0) and h<position_end<end
        extensions=int(tx["extended"])
        assert int(tx["duration"])==position_end-h-1 and (mode=="continuation" or not extensions)
        deadline=h+25+24*extensions
        assert position_end<=deadline<end
        sale_bar=tape[symbol][position_end]
        raw_sale=sale_bar.opening
        if position_end<deadline:
            assert tx["reason"]=="stop" and sale_bar.low<=buy*D(".85")
            raw_sale=min(raw_sale,buy*D(".85"))
        else:
            assert tx["reason"]=="time"
        sell=lot.price(rule,raw_sale,"sell")
        assert D(tx["sell"])==sell and lot.valid(rule,q,sell)
        credit=q*sell*D(".999")-fixed
        assert credit==D(tx["credit"]) and credit-debit==D(tx["net"])
        assert D(tx["fees"])==q*(buy+sell)*D(".001")+2*fixed
        old_trade=prior.get((t,symbol))
        if old_trade and D(old_trade["units"])==q:
            assert tx["exit"]==old_trade["exit"] and tx["reason"]==old_trade["reason"]
            assert all(D(tx[f])==D(old_trade[f]) for f in ("buy","sell","debit","credit","net"))
            counts["identical_lot"]+=1
        cash+=credit-debit
        assert cash==D(tx["settled"])
        peak=max(peak,cash)
        draw=max(draw,peak-cash)
        assets[symbol]+=credit-debit
        profits.append(credit-debit)
    assert not dates and counts["bought"]==int(summary["sales"])
    assert cash==D(summary["cash"]) and draw==D(summary["drawdown"])
    assert cash-max([D(0),*profits])==D(summary["no_best"])
    assert cash-max([D(0),*assets.values()])==D(summary["no_asset"])
    assert sum(g>0 for g in profits)==int(summary["positive"])
    assert sum(t["reason"]=="stop" for t in trades)==int(summary["stops"])
    assert counts["open"]==int(summary["failed_open"]) and counts["reduced"]==int(summary["lower_cap"])
    assert len(log)==int(summary["reviews"])
    for status in ("blank","late","busy","blocked"):
        assert counts[status]==int(summary[status])
    retained={(t["decision"],t["symbol"]):D(t["net"]) for t in trades}
    shared=retained.keys() & prior.keys()
    added=retained.keys()-prior.keys()
    lost=prior.keys()-retained.keys()
    assert (len(added),len(lost),len(shared))==tuple(int(summary[f]) for f in ("new_entries","foregone","retained"))
    change=sum(retained[i] for i in added)
    dropped=sum(D(prior[i]["net"]) for i in lost)
    kept=sum(retained[i]-D(prior[i]["net"]) for i in shared)
    assert (change,dropped,kept)==tuple(D(summary[f]) for f in ("new_net","foregone_net","retained_delta"))
    assert change-dropped+kept==cash-D(reference["cash"])==D(summary["delta"])
    return counts


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    ctx=reader()
    votes=verify_schedules(*ctx)
    if sys.argv[1:]==["--choices"]:
        return
    assert sha(C/"Summary.json")=="bf3b1fc0232aff3f46f679c2ec06985bf82077a4e0f795a965aeb1f2f1782fd7"
    receipt=json.loads((C/"Summary.json").read_bytes())
    assert sha(C/"account.py")==receipt["source_sha256"]
    assert all(sha(C/f)==pin for f,pin in receipt["outputs"].items())
    assert all(sha(BASE/f)==pin for f,pin in receipt["inputs"].items())
    old,prior=baseline_records()
    summaries,trade,logs=map(buckets,("Accounts.csv","Sales.csv","Reviews.csv"))
    total=Counter()
    for case in sorted(CASES):
        report,=summaries[case]
        counts=verify_case(case,report,logs[case],trade[case],old[case],prior[case],ctx,votes)
        total.update(counts)
        print(case,report["sales"],report["cash"],report["control"],report["no_asset"],counts["open"])
    print("Checked",dict(total))
    for file in sorted(C.glob("*.csv")):
        print(file.name,sha(file))


if __name__=="__main__":
    main()
