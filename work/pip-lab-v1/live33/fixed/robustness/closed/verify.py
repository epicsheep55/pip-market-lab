"""Read-only closed-packet verifier. Python 3.12 -B -I -S."""
import hashlib
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))


def guard(event,args):
    if event.startswith(("socket.","subprocess.","os.system")):
        raise AssertionError(event)


def build():
    import case
    assert Path(case.__file__).resolve() == HERE/"case.py"
    result=case.challenge()
    peer=run_path(str(HERE/"peer_drop/module.py"))["run"]()
    critic=run_path(str(HERE/"critic/module.py"))["run"]()
    _,o,d=case.load()
    req=d["requests"]
    gaps=peer["intervals"]
    assert len(gaps)==8
    for a,b,g in zip(req[:-1],req[1:],gaps,strict=True):
        assert b["us"]-a["us"]==g["wall_us"] and b["ns"]-a["ns"]==g["mono_ns"]
        assert g["wall_us"]-2125000==g["wall_margin_us"]
        assert g["mono_ns"]-2125000000==g["mono_margin_ns"]
    assert peer["mono_equalities"]==result["stress"]["mono_floor_equalities"]==2
    assert peer["min_wall_margin_us"]==3869 and peer["min_mono_margin_ns"]==0
    assert (peer["order"],peer["build"],peer["reverse"],peer["missing_assignments"])==(4,1,0,0)
    assert peer["prices"]==[c["position"] for c in result["cycles"] if c["price_us"] is not None]
    attempts=result["attempts"]
    assert critic["http_200"]==sum(result["statuses"].values())==102
    assert critic["entry_200"]==result["statuses"]["entry_200"]==5
    assert critic["refusals"]==case.Counter(q["reason"] for q in attempts)
    for key,source in (("stage_to_send_ms","phase_to_dispatch_ns"),
                        ("send_to_finish_ms","dispatch_to_end_ns"),
                        ("finish_to_review_ms","end_to_review_ns")):
        assert [v*1_000_000 for v in critic[key]]==[a[source] for a in attempts]
    assert critic["compatible_rankings"]==2 and set(critic["compatible_waits_ms"])=={0,548}
    # Threshold sensitivity only, holding the two recorded component lists fixed.
    phase=[q["phase_to_end_ns"] for q in attempts]
    screen=[c["review_us"] for c in result["cycles"]]
    for series,cap,margin in ((phase,case.CAP,17_203_000_000),(screen,case.CYCLE,24_215_863)):
        assert max(series)+margin==cap
        assert all(t+margin-1<cap for t in series)
        assert sum(t+margin>=cap for t in series)==1
    assert sum(g["mono_ns"]-1<case.GAP for g in gaps)==2
    assert all(g["wall_us"]-1>=2125000 for g in gaps)
    assert (min(result["spacing_us"]),max(result["spacing_us"]))==(29995859,30016101)
    assert result["elapsed_to_last_review_us"]==330575545
    assert result["study_unused_at_last_review_us"]==1469424455
    result.update(dispatch=peer,latency_challenge=critic)
    return result


def verify():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("run with -B -I -S and assertions")
    for name,pin in json.loads((HERE/"Pins.json").read_bytes()).items():
        assert hashlib.sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert {o["id"] for o in owners}=={"robustness","peer_drop","critic"}
    assert all((HERE/path).is_file() for o in owners for path in [o["file"],*o["support"]])
    actual=build()
    assert actual==json.loads((HERE/"Result.json").read_bytes())
    print("Verified six sealed inputs, three linked rounds, 36 slots, eight gaps, five refusals,",
          "102 HTTP statuses, two latency counterexamples and six negative integrity controls.")


if __name__=="__main__":
    sys.addaudithook(guard)
    verify()
