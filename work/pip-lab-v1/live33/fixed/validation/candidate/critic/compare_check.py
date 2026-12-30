"""Offline timing proof for the common-sample revision. No app imports or transport."""
from __future__ import annotations
import ast
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
H=dict(__name__="isolated_timing",__file__=str(HERE/"verify.py"))
exec(compile((HERE/"verify.py").read_bytes(),"isolated timing fixtures","exec"),H)
at,check=H["at"],H["check"]
SOURCE=H["FIXED"]/"operator/study/compare.py"
PIN="2c96a1730d6f31cc045b671af98d969df0f8154140783ade3d3722bed3aa6ec4"


def setup():
    e=H["setup"](True)
    raw=SOURCE.read_bytes()
    check(sha256(raw).hexdigest()==PIN,"comparison source changed")
    tree=ast.parse(raw)
    names={"need","elapsed","market","is_valid","amount","safe_age"}
    chosen=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    check(len(chosen)==len(names),"timing functions")
    cls,=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="Attempt"]
    methods={"__init__","guard","valid","safe","prepare","run","review","close"}
    cls.body=[n for n in cls.body if getattr(n,"name",None) in methods]
    check(len(cls.body)==len(methods),"timing methods")
    exec(compile(ast.Module(chosen+[cls],[]),"isolated comparison timing","exec"),e)
    study,=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="Study"]
    collect,=[n for n in study.body if getattr(n,"name",None)=="collect"]
    i,=[i for i,n in enumerate(collect.body) if isinstance(n,ast.Assign)
        and getattr(n.targets[0],"id",None)=="current"]
    proof=collect.body[i:i+4]
    check(isinstance(proof[-1],ast.For) and "fresh_now" in ast.unparse(proof[-1]),"proof block")
    e["final_loop"]=compile(ast.Module(proof,[]),"common cutoff","exec")
    return e


def final(e,guard,wall,reading,*,cap=None,clear=False):
    clock=e["time"]
    item=H["prepare"](e)
    H["finish"](e,item,at(998.25))
    if cap is not None:
        item.bound=replace(item.bound,budget=Fraction(str(cap))-item.bound.wall)
    clock.set(at(999.25))
    check(item.review(clock.stamp).quote_full,"review")
    row=item.close()
    check(row["checks_ok"] and row["fresh_now"],"eligible before final")
    if clear:
        row["fresh_now"]=False
    clock.queue=[guard,reading]
    env=dict(e,start={1:{"attempt":row}},tests={1:item},wall=lambda:wall)
    exec(e["final_loop"],env)
    check(env["t"]==reading and env["final_time"]==wall,"samples")
    return row["fresh_now"]


def verify():
    e=setup()
    timings=H["matrix"](e,True)
    batches={name:H["batch"](e,name)[0] for name in ("age","cycle","control")}
    check(batches==dict(age=[False,False],cycle=[False,False],control=[True,True]),"common sample")
    before=(999999999,999999999999)
    single=[H["crossing"](e,t) for t in (before,at(1000.),at(1000.125))]
    check(single==[True,False,False],"one row deadline")
    edge=[]
    for delta in (0,1):
        edge.append(final(e,at(999.375),(999.375,at(999.375)[1]),
                          (999375000,999500000000+delta),cap=999.5))
    check(edge==[True,False],"carried proof deadline")
    check(not final(e,at(999.375),(999.375,at(999.375)[1]),at(999.5),clear=True),"no revival")
    # UTC jumps ahead and rolls back between two explicit samples. Monotonic time only advances.
    # The last guard and t are ordered and in budget, so a fence comparing only those cannot see it.
    reversals=[]
    for guard,wall,reading in [
            (at(999.875),(1000.125,999900000000),at(999.9375)),
            ((999999998,999999998000),(1000.,999999998500),(999999999,999999999000))]:
        reversal=final(e,guard,wall,reading)
        # UTC microseconds are truncated, hence the following bin is an exclusive edge.
        chronological=(reading[1]>=wall[1] and Fraction(reading[0]+1,1_000_000)>Fraction(str(wall[0])))
        check(not chronological and reversal,"unsampled reversal counterexample")
        reversals.append([reversal,reversal and chronological])
    return dict(source=PIN,timings=timings,batches=batches,individual_cut=single,
                carried_mono_deadline=edge,revived=False,reversals_before_after=reversals)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
