"""Read-only checks for the estimate and counterexample evidence."""
import ast
import hashlib
import json
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
sys.path.insert(0, str(HERE))


def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "os.system")):
        raise AssertionError(event)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build():
    import probe
    assert Path(probe.rate.__file__).resolve()==FIXED/"operator/trial03/data/reference_rate.py"
    for fn, earlier in (("market_checks",1),("reference_rate",1),("select_preview",1),("reference_deadline",2)):
        trial = FIXED/"operator"
        assert digest(trial/f"trial0{earlier}/data/{fn}.py")==digest(trial/f"trial03/data/{fn}.py")
    guard_defs=[]
    for trial in ("trial01","trial03"):
        tree=ast.parse((FIXED/f"operator/{trial}/data/entry_quotes.py").read_bytes())
        node,=[stmt for stmt in tree.body if getattr(stmt,"name","")=="_reference_check"]
        guard_defs.append(ast.dump(node))
    assert guard_defs[0]==guard_defs[1]
    peer = runpy.run_path(str(HERE/"peer_drop/module.py"))
    outcome=peer["run"]()
    reader={k:v for k,v in outcome.items() if k!="cases"}
    assert reader==dict(checked=44,admitted=28,captured=18)
    edge=peer["edge"]()
    assert [edge[key]["admitted"] for key in ("inside","exact","outside")]==[True,True,False]
    assert not any(row["captured"] for row in edge.values())
    critic=runpy.run_path(str(HERE/"critic/module.py"))["run"]()
    assert (critic["negative_rejected"],critic["controls"],critic["no_guard_refusals"])==(128,48,2)
    data = probe.run()
    assert data["aligned"]["0.125"]==dict(positions=12,full_marks=12,future_price=0,future_mint=0,usable_rows=36)
    assert data["aligned"]["0.875"]==dict(positions=12,full_marks=12,future_price=12,future_mint=0,usable_rows=0)
    return dict(synthetic_only=True,reader=reader,upper_edge=edge,critic=critic,
                phase_lags_s=[0,.125,.25,.5,1],**data)


def verify():
    if not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode:
        raise RuntimeError("use -B -I -S with assertions")
    pinned = json.loads((HERE/"Pins.json").read_text(encoding="utf-8"))
    for name,h in pinned.items():
        assert digest(FIXED/name)==h, name
    owners = json.loads((HERE/"Owners.json").read_text(encoding="utf-8"))
    assert {o["id"] for o in owners}=={"robustness","critic","peer_drop"}
    assert all((HERE/file).is_file() for o in owners for file in (o["file"],*o["support"]))
    evidence=build()
    assert evidence==json.loads((HERE/"Result.json").read_text(encoding="utf-8"))
    print("Verified 44 response controls, 128 negative and 48 valid guard cases,",
          "36 paired offsets, 480 phase checks and two synthetic 12-position schedules.")


if __name__=="__main__":
    sys.addaudithook(guard)
    verify()
