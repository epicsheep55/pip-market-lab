"""Process one sealed historical projection at a time, with derived-only output."""
from collections import Counter
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
TEAMS=HERE.parents[1]
EARLIER=TEAMS/"creative_pools"/"verify"
LATER=TEAMS/"pools_later"/"verify"
sys.path[:0]=[str(HERE),str(LATER)]
from selection import require,Selection
from pricing import TICKET,price_archive,describe,funding
from cash import original_check,run_basket,paired
from frozen import checked,public_reader,m,reverse


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive(name, value):
    data=(json.dumps(value,sort_keys=True,ensure_ascii=True,allow_nan=False,indent=2)+"\n").encode("ascii")
    path=HERE/name
    if not path.exists():
        with path.open("xb") as src:
            src.write(data)
    require(path.read_bytes()==data,"Archive differs")


def signatures():
    require(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated
            and sys.flags.dont_write_bytecode and __debug__,"Interpreter")
    signed=checked()
    receipt=LATER/"ReviewReceipt.json"
    for name,h in load(receipt)["evidence"].items():
        require(sha(LATER/name)==h,"Previous receipt changed")
    own={name:sha(HERE/name) for name in ("Scope.md","Checks.md","selection.py","pricing.py",
                                        "cash.py","reconstruct.py","test_controls.py")}
    return dict(previous=signed,prior_review=sha(receipt),original_review=sha(EARLIER/"ReviewReceipt.json"),
                lead_plan=sha(HERE.parent/"Plan.md"),own=own)


def freeze():
    hashes=signatures()
    path=HERE/"Freeze.json"
    if not path.exists():
        archive(path.name,dict(utc=datetime.now(UTC).isoformat(),python=sys.version.split()[0],inputs=hashes))
    require(load(path)["inputs"]==hashes,"Input changed")
    return sha(path)


def score(period,prior):
    period.prior_check(prior["counts"])
    p=period.prices
    provisional=funding(p[0])
    require(not provisional["tickets"]["400000"]["fits"],"Historical minimum unexpectedly accepted")
    passive=(TICKET*10**9//p[0])*p[-1]//10**9-TICKET
    require(passive==prior["passive_per_ticket"],"Passive comparison changed")
    outputs=dict(funding=provisional,screening=period.stats(),passive_per_ticket=passive,
                 moves={},reversals=[],portfolios=[],controls=[],dated=[],previous_compared=0)
    for cut in (75,150):
        paths=price_archive(period,cut,m,reverse)
        previous=[paths[pool.key] for pool in period.earlier]
        outputs["previous_compared"]+=original_check(prior, previous, cut, passive)
        outputs["moves"][str(cut)]=describe(period,paths)
        by_name={key:[paths[pool.key] for pool in top] for key,top in period.top.items()}
        for name,basket in by_name.items():
            require(len(basket)==3,"Insufficient eligible selections")
            for rank,path in enumerate(basket,1):
                outputs["reversals"].append(dict(ranking=name,rank=rank,cut=cut,checks=path.reverse,
                                      entry_reason=path.acquisition if isinstance(path.acquisition,str) else None))
            dated=run_basket(basket,"october",cut,"separate","strict",passive)
            outputs["dated"].append(dict(ranking=name,cut=cut,purchases=dated["purchases"],
                                         paid=dated["paid"],cash=dated["cash"]))
        for profile in ("reuse","new"):
            for coverage in ("strict","observed"):
                book={}
                for name,basket in by_name.items():
                    for policy in ("clock","separate"):
                        values=run_basket(basket,profile,cut,policy,coverage,passive)
                        book[name,policy]=values
                        outputs["portfolios"].append(dict(ranking=name,**values))
                tests={}
                for method in by_name:
                    tests[method+"_exit"]=paired(book[method,"separate"],book[method,"clock"])
                for policy in ("clock","separate"):
                    tests[policy+"_ranking"]=paired(book["pressure",policy],book["activity",policy])
                outputs["controls"].append(dict(setup=profile,cut=cut,coverage=coverage,comparisons=tests))
    return outputs


def run(window):
    require(window in ("opening","late"),"Sample name")
    require((HERE/"Freeze.json").is_file(),"Freeze first")
    before=freeze()
    historical={"original":load(EARLIER/(window+".json"))["data"],
                "shifted":load(LATER/(window+".json"))["data"]}
    marks,stream,counts=public_reader(window)
    clocks={"original":Selection(m,0,marks),"shifted":Selection(m,1380,marks)}
    audit=Counter()
    for tick,event,_,node in stream:
        audit[node["tag"]]+=1
        if tick<1265:
            clocks["original"].accept(tick,event,node)
        elif tick>=1380:
            clocks["shifted"].accept(tick,event,node)
    require(audit==historical["original"]["counts"]["tags"]==historical["shifted"]["full_tags"],
            "Classification total changed")
    require(counts==historical["original"]["filters"]==historical["shifted"]["filters"],
            "Canonical coverage changed")
    rows={key:score(c,historical[key]) for key,c in clocks.items()}
    require(before==freeze(),"Sources changed")
    archive(window+".json",dict(freeze=before,sample=window,currency="micro-USDC",periods=rows))


if __name__=="__main__":
    try:
        require(len(sys.argv)==2,"One argument required")
        if sys.argv[1]=="freeze":
            print("Frozen",freeze())
        else:
            run(sys.argv[1])
            print("Independent measurement complete",sys.argv[1])
    except Exception as exc:
        # Do not expose archive rows or local variable values through exception messages.
        print("Stopped",type(exc).__name__)
        tb=exc.__traceback__
        while tb:
            print(Path(tb.tb_frame.f_code.co_filename).name,tb.tb_lineno)
            tb=tb.tb_next
        raise SystemExit(1)
