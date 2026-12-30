"""Check the reviewed prototype's rescue rows against the independent field reader."""
import ast
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as Box

HERE=Path(__file__).resolve().parent
PIN="6ab506d2386fa611c10dbdf27144067b1bca92f2f1d2f778208572325fbf12ee"


def proof(text):
    assert sha256(text.encode()).hexdigest()==PIN
    study=next(x for x in ast.parse(text).body if isinstance(x,ast.ClassDef) and x.name=="Study")
    method=next(x for x in study.body if isinstance(x,ast.FunctionDef) and x.name=="rescue")
    ctx=dict(__builtins__={},min=min,list=list,dict=dict,us=lambda:45_000_000)
    exec(compile(ast.Module([method],[]),"<rescue-only>","exec"),ctx)
    field=HERE.parent/"field"
    run_path(str(field/"verify.py"))["check_pins"]()
    read=run_path(str(field/"second.py"))["report"]

    def case(end,review):
        pending={i:dict(slot=i,coin=i,pool=i+3,amount=500000,selected=True,
                        started=False,preflight=True,attempt=None) for i in range(1,4)}
        cycle=dict(position=1,screen_us=1_000_000,review_us=review,rows=[])
        failed=dict(method="order",bps=74,amount=500000,event="entry_refused",reason="entry_split_refused")
        saved=Box(current=cycle,pending=pending,enrolled={1:Box(failed=failed,issued=1)},details=[],f=Box(until_us=end))
        rescue=ctx["rescue"](saved,1)
        cycles=[rescue]+[dict(position=i,screen_us=None,review_us=None,rows=None) for i in range(2,13)]
        return dict(start_us=1_000_000,until_us=end,cycles=cycles)

    normal=read(case(60_000_000,None))
    row=normal["rounds"][0]["groups"][0]
    assert normal["assigned"]==3 and row["counts"]==dict(success=0,failure=1,missing=2,late=0)
    assert row["availability"]==[0,3] and row["decisions"][0]["first_code"]=="entry_split_refused"
    assert normal["unresolved_positions"]==list(range(2,13))
    # An overrun can occur if interruption or clock discontinuity exceeds the
    # one-second margin. A reader cannot see the operator's real clock.
    late=case(40_000_000,None)
    overwritten=late["cycles"][0]["review_us"]
    assert overwritten==39_999_999 and read(late)["assigned"]==3
    try:
        read(case(40_000_000,45_000_000))
    except ValueError:
        pass
    else:
        raise AssertionError("Late review accepted")
    return dict(synthetic=True,known_assignments=3,first_refusal=row["decisions"][0]["first_code"],
                availability=row["availability"],missing=2,simulated_us=45_000_000,cutoff_us=40_000_000,
                rescued_us=overwritten,attempted_score_with_actual_late_clock="rejected")
