"""Python 3.12 -B -I -S. Verify offline evidence without running application code or contacting any host."""
import hashlib
import json
import sys
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from final_patch import TARGET, PATCH, source, patch
from clock_model import run_case, source_text
from critic import module, challenge, final, follow
from peer_drop import spacing, early
from peer_drop.module import run as capacity
import selector_cases

STAGED="bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1"

def reference(name,loop):
    return {"reference_guard":lambda token,rate: token.mint==name and rate==1.0}

def timing(source,peer):
    baseline=source_text()
    late={}
    for ms in (79,80,81,100):
        original=run_case(baseline,3320,tail=ms)
        ordinary=run_case(source,3320,tail=ms)
        revised=run_case(source,3320,tail=ms,fixture=reference)
        assert ordinary==original and original["complete"]==3
        assert revised["dispatch"]==original["dispatch"]
        assert revised["complete"]==(3 if ms<80 else 2)
        late[str(19920+ms)]=[original["complete"],revised["complete"]]
    edge=[]
    for t in (99,100,101):
        a=run_case(baseline,3980,tail_at=5,tail=t)
        b=run_case(source,3980,tail_at=5,tail=t,fixture=reference)
        assert a["complete"]==b["complete"]==2
        assert a["dispatch"][-1][2]==19900+t
        assert len(b["dispatch"])==(6 if t<100 else 5)
        edge.append([a["dispatch"][-1][2],b["dispatch"][-1][2] if t<100 else None])
    cases={}
    for tag,duration,residue in (("fast",100,0),("slow",3000,0),("timeout",3500,0),("carry",3000,2050)):
        v=run_case(source,duration,residue=residue,fixture=reference)
        assert v["elapsed_ms"]==peer[tag]["gather_ms"]
        assert v["complete"]==peer[tag]["complete"]
        assert [r[2] for r in v["dispatch"]]==[ms for p in peer[tag]["pairs"] for ms in p["starts_ms"]]
        cases[tag]=v
    for refuse in (1,2,3,4,5,6):
        for cool in (True,False):
            a=run_case(baseline,100,refuse=refuse,cool=cool)
            b=run_case(source,100,refuse=refuse,cool=cool,fixture=reference)
            c=run_case(source,100,refuse=refuse,cool=cool)
            assert a==b==c and len(b["dispatch"])==(refuse if cool else 6-(refuse%2))
    return dict(final_completion_counts=late,last_leg_dispatch_ms=edge,capacity=cases,
                unchanged_unguarded_controls=16,refusal_controls=12)

def trace(source,case):
    """Replay integer schedules independently with the actual staged functions."""
    h=run_path(str(HERE/"clock_model.py"))
    scope=h["run_case"].__globals__
    original=scope["source_calls"]
    times=[]
    def intercept(text,env):
        transport=env["_request"]
        async def record(*args,**kwargs):
            times.append(round(env["time"].monotonic()*1_000_000))
            return await transport(*args,**kwargs)
        env["_request"]=record
        return original(text,env)
    scope["source_calls"]=intercept
    def options(name,loop):
        count=0
        def valid(token,rate):
            nonlocal count
            count+=1
            assert token.mint==name and rate==1
            if count in (2,4):
                index=2*("one","two","three").index(name)+int(count==4)
                # A zero-cost callback cannot move the clock back by one ULP.
                loop.elapsed=max(loop.time(),round(loop.time()+case["delays_us"][index]/1e6,9))
            return True
        return dict(reference_guard=valid)
    outcome=h["run_case"](source,case["service_us"]/1000,fixture=options,residue=case["prior_us"]/1000)
    assert outcome["complete"]==case["corrected"]["complete"]
    assert times==case["corrected"]["dispatch_us"]
    assert all(b-a>=2_100_000 for a,b in zip(times,times[1:]))
    return dict(dispatch_us=times,complete=outcome["complete"])

def run():
    if sys.version_info[:2]!=(3,12) or not __debug__:
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    data=TARGET.read_bytes()
    assert hashlib.sha256(data).hexdigest()==STAGED
    active=data.decode("utf-8")
    assert active==source() and patch()==PATCH.read_text(encoding="utf-8")
    compile(active,"<unapplied preview>","exec")
    assert len(json.loads((HERE/"Owners.json").read_bytes()))==3
    peer=capacity()
    queue=spacing.run()
    timings=timing(active,peer)
    scheduled={name:trace(active,values) for name,values in queue["cases"].items()}
    analysis=module.run()
    first=follow.run()
    defects=challenge.run()
    third=final.run()
    wakes=early.run()
    assert wakes["sha256"]==STAGED
    assert third["v3"]["gap_ms"]==2100 and third["v3"]["pair_ok"]==[True,True,False]
    assert analysis["end_ms"]==20020 and timings["final_completion_counts"]["20020"]==[3,2]
    integrations=selector_cases.run()
    return dict(sha256=STAGED,timing=timings,actual_spacing=scheduled,
                synthetic_spacing_grid=spacing.grid(),early_wakes=wakes,selector=integrations,
                critical=third,first_draft=defects["first"],end_only=first["exit_dispatch_ms"],
                untrusted_mark_callback=defects["mark"],
                migration_limits_ms=[peer[k]["max_migration_prior_at_gather_ms"] for k in ("fast","slow")])

if __name__=="__main__":
    output=run()
    if json.loads((HERE/"Result.json").read_bytes())!=output:
        raise AssertionError("Archived result changed")
    print("PASS",output["sha256"],"deadline",output["timing"]["final_completion_counts"]["20020"],
          "gap ms",output["critical"]["v3"]["gap_ms"],"selector",output["selector"]["mark_boundary_cases"])
