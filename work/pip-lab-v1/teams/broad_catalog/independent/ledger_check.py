"""Compare synthetic summaries and ragged histories to the lead arithmetic offline."""
from pathlib import Path
import sys
import hashlib
import json
from copy import deepcopy
from random import Random
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE.parent))

def offline(name,args):
    if name.startswith(("http.client.","socket.")):
        raise RuntimeError("unexpected service")
sys.addaudithook(offline)
from independent import ledger, rules
from challenge import record
import outcome

def check(cond):
    if not cond:
        raise ValueError("synthetic mismatch")

def visit(rows, usable=True):
    return {"status":"complete" if usable else "unknown","rows":rows,"screen": rules.screen(rows, usable),
            "begin":0,"finish":1,"attempted":0,"pages":[],"halted":None}

def calc(seq,cut):
    slots=[str(i).zfill(4) for i in range(len(seq))]
    h=dict(visits=seq,slots=slots,head="synthetic",schedule="synthetic",halted=None)
    pairs={}
    periods={}
    for ix,(x,y) in enumerate(zip(seq[:cut],seq[1:cut])):
        a,b=slots[ix:ix+2]
        periods[a+"-"+b]=outcome.model.compare(x,y)
        pairs[(a,b)]=tuple(outcome.model.inspect(r["rows"])[0] if r else {} for r in (x,y))
    summary,diffs=outcome.recap(periods,pairs)
    check(ledger.crosscheck(h,cut,summary,diffs))
    return h, summary, diffs

def run():
    first=visit([record(1),record(2),record(101, w="55",d="10",h="1")])
    later=visit([record(1,price="11"),record(2,price="11"),record(101,price="9", w="55",d="10",h="1")])
    third=visit([record(1,price="13"),record(2,price="13"),record(101,price="6",w="55",d="10",h="1")])
    h,summary,diffs=calc([first,later,third],3)
    check(summary["broad"]["complete_sequence"]["gross"] is not None)
    check([r["id"] for r in summary["broad"]["contributors"]]==["1","2"])
    check(summary["broad"]["detractors"][0]["id"]=="101")
    check(summary["broad"]["contributors"][0]["matched"]==2)
    check(diffs["broad_minus_core"]["pairs"]==2)
    check(diffs["broad_minus_core"]["more_after_20"]==0)
    check(diffs["broad_minus_core"]["difference"]["gross"]=="-268.666667")
    unavailable=visit([record(1),record(2)],False)
    absent=visit([record(1),record(2)])
    idle=visit([record(1,volume="0"),record(2,volume="0")])
    examples=[
        [first,later,third],[first,None,third],[first,unavailable,third],[first,absent,later],
        [idle,idle,idle],[None,None],[first,idle,third],[later,first,first],
        [first,first,first,first],[absent,first,later,None,third,absent],[later,third,absent],
    ]
    top=calc([first,absent,later],3)
    check(top[1]["broad"]["complete_sequence"]["gross"] is None)
    check(top[1]["broad"]["matched_only"]["gross"] is not None)
    check(top[2]["broad_minus_core"]["pairs"]==1)
    check(top[2]["broad_minus_core"]["excluded"]==1)
    invisible=calc([first,None,third],3)[1]
    check(invisible["broad"]["matched_only"]["gross"] is None)
    check(invisible["broad"]["states"]=={"unknown":2})
    combined=calc([idle,idle,idle],3)[1]
    check(combined["broad"]["complete_sequence"]["net20"]=="0.000000")
    check(combined["broad"]["matched_only"]["net20"] is None)
    check(calc([first],1)[1]["broad"]["complete_sequence"]["net20"] is None)
    rng=Random(236)
    for _ in range(12):
        seq=[]
        for _ in range(7):
            if rng.randrange(9)==0:
                seq.append(None)
                continue
            rs=[record(i,price=str(rng.randrange(4,170)),volume=str(10_000_000+rng.randrange(12)),
                       d=str(rng.randrange(1,22)),w=str(rng.randrange(8)),rank=i if rng.randrange(19) else None)
                for i in (1,7,10,20,100,101,104,106,300)]
            seq.append(visit(rs,rng.randrange(9)>0))
        examples.append(seq)
    matched=0
    for seq in examples:
        for cut in range(1,len(seq)+1):
            calc(seq,cut)
            matched+=1
    bad=0
    for a in ("matched","complete_sequence","contributors","detractors","matched_without_best_id"):
        m=deepcopy(summary)
        m["broad"][a]=None
        try:
            ledger.crosscheck(h,3,m,diffs)
        except ValueError:
            bad+=1
    for a in ("pairs","excluded","more_after_20","more_after_50","difference"):
        m=deepcopy(diffs)
        m["broad_minus_core"][a]=None
        try:
            ledger.crosscheck(h,3,summary,m)
        except ValueError:
            bad+=1
    check(bad==10)
    return {"prefix_comparisons":matched,"invented_histories":len(examples),"changes_detected":bad,
            "synthetic_only":True,"network_calls":0}

def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()
if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise ValueError("isolated Python 3.12")
    result=run()
    result["hashes"]={f:digest(HERE/f) for f in ("ledger.py","ledger_check.py","rules.py","sequence.py","Chronology.json","../model.py")}
    import inspect
    result["primary_recap_total"]=hashlib.sha256((inspect.getsource(outcome.recap)+inspect.getsource(outcome.total)).encode()).hexdigest()
    b=(json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
    dest=HERE/"Attribution.json"
    if sys.argv[1:]==["seal"]:
        with dest.open("xb") as h:h.write(b)
    elif sys.argv[1:]!=["check"]:
        raise ValueError("seal or check")
    check(b==dest.read_bytes())
    print(result["prefix_comparisons"],result["invented_histories"],result["changes_detected"],digest(dest))
