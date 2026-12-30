"""PIP-601. Local first-four reconciliation and synthetic boundary controls."""
from copy import deepcopy
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
MODEL=run_path(str(HERE/"attribution.py"))


def fixture(slot):
    hour,minute=MODEL["guard"]["CLOCK"][slot]
    prefix=f"2026-12-30T{hour:02d}:{minute:02d}:"
    rows,quotes=[],{}
    for symbol in MODEL["SYMBOLS"]:
        ap,bp=(D("3"),D("2.999")) if slot[1]=="1" else (D("4.001"),D("4"))
        stamp=prefix+"01.750000000Z"
        rows.append(dict(symbol=symbol,status="research price",bid=str(bp),ask=str(ap),
                         source_utc=stamp,age_ms=250))
        quotes[symbol]={"bp":bp,"ap":ap,"bs":1,"as":1,"t":stamp,"c":["R"],"z":"C"}
    return dict(slot=slot,started=prefix+"00Z",checked=prefix+"01Z",provider=prefix+"01Z",
                requested=prefix+"01Z",seen=prefix+"02Z",open=True,orders=0,research_only=True,
                feed="iex",currency="USD",protocol=MODEL["PROTOCOL"],
                screen=dict(open=True,rows=rows),quote_page=dict(quotes=quotes))


def exercise():
    evaluate=MODEL["evaluate"]
    data={slot:fixture(slot) for slot in MODEL["guard"]["CLOCK"]}
    full=evaluate(data)
    checked=[]
    def confirm(label, value):
        if not value:
            raise AssertionError(label)
        checked.append(label)
    report=full["fixed"]
    confirm("complete",report["priced"]==12 and report["all_required_usd"]==report["priced_subset_usd"])
    amounts=report["all_required_usd"]
    confirm("constant quantity",amounts["midpoint"]=="4.004000000" and
            amounts["closing_half"]==amounts["opening_half"]=="0.002000000")
    confirm("one spread",amounts["quoted_change"]=="4.000000000" and amounts["spread"]=="0.004000000")
    confirm("before rounding",amounts["per_side_bps"]["0"]["net"]=="4.000000000"
            and D("0.333333333")*12!=D("4.000000000"))
    confirm("different notionals",amounts["per_side_bps"]["5"]==dict(
        entry_charge="0.006000000",exit_charge="0.008000000",charges="0.014000000",
        net="3.986000000",positives=12,flats=0,negatives=0))
    confirm("upper fee",amounts["per_side_bps"]["20"]["net"]=="3.944000000")
    mutated=deepcopy(data)
    for doc in mutated.values():
        doc["selection"]={"news":"AAPL","control":"NVDA"}
        doc["news_page"]={"items":[{}]}
    confirm("news isolated",evaluate(mutated)==full)
    for key in data:
        changed={k:v for k,v in data.items() if k!=key}
        view=evaluate(changed)["fixed"]
        missing="missing_entry" if key.endswith("1") else "unpriced_exit"
        confirm("missing "+key,view["priced"]==8 and view[missing]==4 and view["all_required_usd"] is None)
    for field,value in (("c",None),("c",[]),("c",["Q"]),("z","B"),("bs",0),("ap",D(5))):
        altered=deepcopy(data)
        altered["c2"]["quote_page"]["quotes"]["NVDA"][field]=value
        part=evaluate(altered)["fixed"]
        confirm("bad exit "+field,part["priced"]==11 and part["unpriced_exit"]==1 and
                part["all_required_usd"] is None and part["open_entry_charges_usd"]["5"]=="0.000500000"
                and part["priced_subset_usd"]["per_side_bps"]["5"]["entry_charge"]=="0.005500000")
    mutated=deepcopy(data)
    del mutated["b1"]["quote_page"]["quotes"]["AMZN"]["c"]
    view=evaluate(mutated)["fixed"]
    confirm("absent opening condition",view["missing_entry"]==1 and
            view["failures"]=={"condition_unverified":1} and view["priced"]==11)
    mutated=deepcopy(data)
    mutated["b2"]["screen"]["rows"][1]["status"]="unverified"
    confirm("stored failure",evaluate(mutated)["fixed"]["unpriced_exit"]==1)
    mutated=deepcopy(data)
    stamp="2026-12-30T19:18:56.999999999Z"
    mutated["b2"]["quote_page"]["quotes"]["AMZN"]["t"]=stamp
    mutated["b2"]["screen"]["rows"][1]["source_utc"]=stamp
    confirm("stale nanosecond",evaluate(mutated)["fixed"]["failures"]=={"quote_age":1})
    mutated=deepcopy(data)
    mutated["c2"]["seen"]="2026-12-30T20:51:00Z"
    confirm("end exclusive",evaluate(mutated)["fixed"]["unpriced_exit"]==4)
    none=evaluate({})["fixed"]
    confirm("empty",none["priced_subset_usd"] is None and none["all_required_usd"] is None)
    return len(checked)


def independent(snapshots,report):
    # Independent decimal check for the first four. No prices are reported.
    with localcontext() as ctx:
        ctx.prec=65
        entries,exits=[],[]
        for letter in ("a","b"):
            for ticker in ("AAPL","AMZN","GOOGL","NVDA"):
                buy=snapshots[letter+"1"]["quote_page"]["quotes"][ticker]
                sell=snapshots[letter+"2"]["quote_page"]["quotes"][ticker]
                if (letter,ticker)==("b","AMZN"):
                    assert sell["c"] is None
                    continue
                assert buy["c"]==sell["c"]==["R"]
                entries.append(buy)
                exits.append(sell)
        assert len(entries)==len(exits)==7
        fmt=lambda v:format(v.quantize(D("0.000000001"),rounding=ROUND_HALF_EVEN),"f")
        values=report["fixed"]["priced_subset_usd"]
        buy_halves=sum((r["ap"]-r["bp"])/(2*r["ap"]) for r in entries)
        exit_halves=sum((s["ap"]-s["bp"])/(2*r["ap"]) for r,s in zip(entries,exits))
        sales=sum(s["bp"]/r["ap"] for r,s in zip(entries,exits))
        assert fmt(buy_halves)==values["opening_half"] and fmt(exit_halves)==values["closing_half"]
        assert fmt(sales-7+buy_halves+exit_halves)==values["midpoint"]
        for b in (0,5,20):
            rate=D(b)/10000
            row=values["per_side_bps"][str(b)]
            assert fmt(7*rate)==row["entry_charge"] and fmt(sales*rate)==row["exit_charge"]
            assert fmt(sales*(1-rate)-7*(1+rate))==row["net"]
        return len(entries)


def verify():
    if (sys.version_info[:2]!=(3,12) or not sys.dont_write_bytecode or not sys.flags.no_site or
            not sys.flags.isolated or sys.flags.optimize):
        raise ValueError("Use Python 3.12 -B -I -S")
    for path,digest in json.loads((HERE/"Release.json").read_bytes()).items():
        target=HERE/path
        assert target.resolve().is_relative_to(HERE)
        assert sha256(target.read_bytes()).hexdigest()==digest,path
    count=exercise()
    child=subprocess.run([sys.executable,"-B","-I","-S",str(HERE/"attribution.py"),"--first-four"],
                         check=True,capture_output=True,timeout=60)
    assert len(child.stdout.splitlines())==1 and not child.stderr
    report=json.loads(child.stdout)
    expected=json.loads((HERE/"FirstFour.json").read_bytes())
    assert json.dumps(report,sort_keys=True,allow_nan=False)==json.dumps(expected,sort_keys=True)
    docs,hashes=MODEL["load"](True)
    assert hashes==MODEL["FIRST"]==report["file_sha256"]
    assert report["news_pairs_included"]==report["orders"]==report["actual_fills"]==0
    assert report["fixed"]["all_required_usd"] is None and report["fixed"]["pending"]==4
    assert report["fixed"]["unpriced_exit"]==1
    assert report["fixed"]["failures"]=={"condition_unverified":1}
    count_matched=independent(docs,report)
    assert count_matched==report["fixed"]["priced"]
    return dict(verified=True,synthetic_controls=count,receipts=4,priced=count_matched,
                unpriced_exit=1,pending=4,all_required_usd=None,orders=0)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
