"""PIP-220. Isolated Python 3.12 only. Write-once freeze and deterministic read-back."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import unittest
import test_model
from collections import defaultdict
from dataclasses import asdict
from itertools import product
from measure import *
from book import *
from source import *


METHOD=("Plan.md","Exchange.md","book.py","source.py","measure.py","test_model.py","study.py")
INPUT=("../income_retest/Plan.md","../income_retest/ledger/AccountsUSD.csv",
       "../spot_fit_213/kucoin_rules.json","../spot_fit_213/kucoin_quotes.json","../../venue_public/Manifest.json")
SEAL=HERE/"Seal.json"
OUT=HERE/"ledger"


def encoded(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=True,allow_nan=False,indent=2)+"\n").encode("ascii")


def save(place,payload,check=False):
    need(HERE in place.parents and place==place.resolve(),"unsafe output")
    if not check:
        with place.open("xb") as out:
            out.write(payload)
    need(read(place)==payload,place.name)
    return digest(payload)


def inputs():
    return {p:digest(read((HERE/p).resolve())) for p in METHOD+INPUT}


def synthetic():
    stream=io.StringIO()
    suite=unittest.defaultTestLoader.loadTestsFromModule(test_model)
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    need(result.wasSuccessful(),stream.getvalue())
    return {"names":stream.getvalue().splitlines()[:result.testsRun],"count":result.testsRun}


def freeze():
    need(not OUT.exists() and not SEAL.exists(),"already sealed")
    pins=inputs()
    test=synthetic()
    need(pins==inputs(),"code drift")
    doc=dict(time=datetime.now(UTC).isoformat(),files=pins,tests=test,python=sys.version.split()[0])
    print("seal",save(SEAL,encoded(doc)),"tests",test["count"])


def validate(pin):
    data=json.loads(read(SEAL,pin))
    need(inputs()==data["files"] and synthetic()==data["tests"],"pin drift")


def earlier():
    raw=read(REPORT/"AccountsUSD.csv")
    baseline={}
    for item in csv.DictReader(io.StringIO(raw.decode("ascii"))):
        if item["mode"]!="retain" or int(item["adverse_bp"]) not in (10,40) or item["period"]=="all":
            continue
        key=int(item["slots"]),int(item["adverse_bp"]),item["period"]
        need(key not in baseline,"duplicate")
        baseline[key]=dict(net=Z(item["net"]),over=int(item["exit_over"]),count=int(item["sales"]))
    need(len(baseline)==16,"prior")
    return baseline


def csvfile(rows):
    dest=io.StringIO()
    head=list(rows[0])
    writer=csv.DictWriter(dest,head,lineterminator="\n")
    writer.writeheader()
    for rec in rows:
        need(list(rec)==head,"schema")
        writer.writerow(rec)
    return dest.getvalue().encode("ascii")


def compare_to_immediate(cases):
    """Decompose P&L changes by D,symbol net on matched orders vs additional or missing buys."""
    for slots,bp in product((1,3),(10,40)):
        patient=cases[slots,bp,"patient"]
        earlier=cases[slots,bp,"immediate"]
        for label,a,b,_ in TIMES:
            frames=[]
            for r in (patient,earlier):
                values=defaultdict(lambda:ZERO)
                for x in r.buys:
                    if a<=x.E<b:
                        values[x.D,x.symbol]+=ZERO
                for f in r.fills:
                    if a<=f.t<b and f.qty:
                        values[f.D,f.symbol]+=f.net
                frames.append(values)
            p,u=frames
            common=p.keys() & u.keys()
            diff=sum((p[k]-u[k] for k in common),ZERO)
            extra=sum((p[k] for k in p.keys()-u.keys()),ZERO)
            skipped=sum((u[k] for k in u.keys()-p.keys()),ZERO)
            need(diff+extra-skipped==sum(p.values(),ZERO)-sum(u.values(),ZERO),"matched bridge")
            yield dict(slots=slots,bp=bp,period=label,matched=len(common),matched_delta=diff,
                       patient_only=len(p.keys()-u.keys()),patient_only_net=extra,
                       immediate_only=len(u.keys()-p.keys()),immediate_only_net=skipped,
                       net_difference=diff+extra-skipped)


def main(pin,check):
    validate(pin)
    if not check:
        OUT.mkdir()
    bars=market()
    terms=lot_rules()
    baseline=earlier()
    signals={t:choose(bars,t) for t in range(START,END,6*H)}
    data=defaultdict(list)
    data["Signals"]=[dict(D=t,name=name) for t,name in signals.items()]
    cases={}
    for slots,bp,method in product((1,3),(10,40),("patient","immediate")):
        case=Scenario(slots,bp,method)
        tags=case.labels()
        replay=play(case,bars,terms,signals)
        cases[slots,bp,method]=replay
        monthly_rows=monthly(replay)
        buys=cycles(replay)
        refs={}
        for end in DATES:
            ref,parts=passive(case,bars,terms,end)
            refs[end]=ref
            data["Hold"].append({**tags,"until":end,**ref._asdict()})
            data["HoldSales"].extend({**tags,"until":end,**p._asdict()} for p in parts)
        data["Check"].extend(compare_rows(replay,monthly_rows,refs))
        for name,rows in (("Orders",replay.buys),("Sales",replay.fills),("Reviews",replay.scans),
                          ("Open",replay.held)):
            data[name].extend({**tags,**x._asdict()} for x in rows)
        data["Positions"].extend({**tags,**x} for x in buys)
        data["Months"].extend({**tags,**m} for m in monthly_rows)
        for window in TIMES:
            summary=evaluate(replay,monthly_rows,buys,refs,baseline,window)
            data["Accounts"].append({**tags,**summary})
        for end,category in product((CHECK,PRIOR),("trade","name","month")):
            value=omit(replay,bars,terms,end,category)
            data["Without"].append({**tags,**value})
        print("complete",slots,bp,method,len(replay.buys),len(replay.fills),flush=True)
    data["Bridge"]=list(compare_to_immediate(cases))
    files={}
    for name,rows in data.items():
        place=OUT/(name+".csv")
        files[place.name]=dict(rows=len(rows),sha256=save(place,csvfile(rows),check))
    validate(pin)
    reference=save(OUT/"Receipt.json",encoded(dict(pin=pin,files=files)),check)
    need({x.name for x in OUT.iterdir()}==set(files)|{"Receipt.json"},"unexpected outputs")
    print("checked" if check else "scored",reference)


if __name__=="__main__":
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
         sys.dont_write_bytecode and __debug__,"Python 3.12 -B -I -S")
    args=sys.argv[1:]
    if args==["seal"]:
        freeze()
    elif len(args)==2 and args[0] in ("score","check"):
        main(args[1],args[0]=="check")
    else:
        raise ValueError("Expected seal, score PIN, or check PIN")
