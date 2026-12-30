"""PIP-379. Verify the archived market review and progress with Python 3.12 -B -I -S."""
from hashlib import sha256
from importlib.util import spec_from_file_location, module_from_spec
from io import StringIO
import json
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0,str(HERE))
ROLES = [
    ("evidence50","progress","Link the diagnostic counts, blockers and next evidence to the single retained roadmap."),
    ("calculator","audit","Reproduce the frozen anonymous review and reconcile all clock differences."),
    ("controls","audit","Require the full market match and original ballots independent of price inspection."),
    ("fees","audit","Check recovery and profit against the original fee and the same prices without it."),
    ("months","audit","Measure which repeat visits a first-market shortcut would conceal."),
    ("outliers","audit","Separate distinct markets, market-size combinations and repeats within each stage."),
    ("progress_bars","audit","Bind current checklist, rehearsal and fresh trade counts to their separate evidence."),
    ("regimes","audit","Exclude profitable historical cases and overlapping sales from fresh trade credit."),
    ("status","audit","Check each amount independently and conserve every review across the five groups."),
    ("critic","audit","Challenge false credit, repeated counts, changed fees and unsupported claims."),
]


def raw(obj):
    return (json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()


def load(path, name):
    old = sys.path[:]
    try:
        spec = spec_from_file_location(name, HERE/path)
        mod = module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path[:] = old


def verify(name, expected):
    path = (BASE/name).resolve()
    if Path(name).is_absolute() or not path.is_relative_to(BASE) or sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("Check the prior version before proceeding " + name)


def run_tests(script, who):
    suite = unittest.defaultTestLoader.loadTestsFromModule(load(script, "_tests_" + who))
    log = StringIO()
    result = unittest.TextTestRunner(stream=log, failfast=True).run(suite)
    if not result.wasSuccessful() or not result.testsRun or result.skipped or result.expectedFailures:
        raise AssertionError(log.getvalue())
    return result.testsRun


def artifacts():
    if not (sys.version_info[:2] == (3,12) and __debug__ and sys.flags.no_site and
            sys.flags.isolated and sys.flags.dont_write_bytecode and len(sys.argv) == 1):
        raise SystemExit("Use Python 3.12 -B -I -S with no supplied records")
    mods, people, pins = {}, [], {}
    for who, name, work in ROLES:
        folder = "" if who == "evidence50" else who + "/"
        test = folder + "test_" + name + ".py"
        path = test if who == "critic" else folder + name + ".py"
        if who != "critic":
            mod = mods[who] = load(path, "_study_" + who)
            for key, digest in getattr(mod, "SOURCES", {}).items():
                verify(key,digest)
                assert pins.setdefault(key,digest) == digest
        count = run_tests(test,who)
        people.append(dict(id=who,team="evidence",contribution=work,file=path,check=test,methods=count))
    assert len({p["id"] for p in people}) == len(people) == 10
    g=mods["evidence50"]
    report=g.report()
    assert sha256(raw(report)).hexdigest()=="197dcb9044fbe551e03942ff6159611358827aa02ce4e695bbc2c3bbef0b3b69"
    assert g.verify(json.loads((HERE/"Progress.json").read_bytes()))
    facts={k:mod.proof() for k,mod in mods.items() if hasattr(mod,"proof")}
    reader,market,fees,visits,pools,bars,histogram,distribution=(
        facts[k] for k in ("calculator","controls","fees","months","outliers","progress_bars","regimes","status"))
    assert reader["replay_exact"] and reader["nonclock_exact"] and reader["coverage_ok"]
    assert report["all"]==distribution["totals"] and report["exact50"]==distribution["sizes"]["500000"]
    assert report["all"]==[sum(account) for account in zip(*distribution["sizes"].values(),strict=True)]
    assert report["approved_markets"]==bars["window"]["qualifying"]==market["qualifying"]==0
    assert report["all"]==[market["observations"],market["verified_market"],market["preliminary"],
                           fees["measured"],market["qualifying"]]
    assert reader["rows"]==market["vetoes"]==visits["observations"]==fees["rows"]==179
    assert not market["macro_yes"] and not market["both_risk_yes"] and market["first"] is None
    for group in ("all","exact50"):
        for i,key in enumerate(report["stages"]):
            record=pools[group][key]
            assert record["rows"]==report[group][i]==record["variants"]+record["repeats"]
            assert record["repeats"]==report["repeats"][group][i] and record["pools"]==report["pools"][group][i]
    assert visits["first_market_size"]["count"]==pools["all"]["all"]["variants"]
    assert visits["all_screened"]["count"]==report["all"][2]
    assert visits["all_screened"]["at_50"]==report["exact50"][2]
    assert visits["all_screened"]["usable_i"]==[fees["row_index"]]
    example=report["fee_test"]
    assert fees["principal"]==example["principal"] and fees["back"]==example["minimum"]
    assert fees["recorded"]["required_back"]==example["required"]
    assert fees["zero_fee"]["required_back"]==example["zero_fee_required"]
    assert fees["zero_fee"]["net_change"]==example["zero_fee_gain"]<0
    assert fees["zero_fee"]["meets_recovery"] and not fees["recorded"]["meets_recovery"]
    assert not fees["verified_trades"] and not report["live_authority"] and histogram["excluded"]
    assert report["paper"]==dict(done=histogram["fresh_trades"],total=histogram["fresh_target"])==dict(done=0,total=100)
    assert report["market"]==dict(done=bars["market"]["gone"],total=bars["market"]["n"])==dict(done=1,total=4)
    assert bars["fresh"]==dict(gone=0,n=100) and bars["rehearsal"]==dict(gone=2,n=4)
    assert not any((bars["accepted_pairs"],bars["verified_trades"],bars["live_authority"]))
    for key,digest in pins.items():
        verify(key,digest)
    methods=sum(p["methods"] for p in people)
    outputs={"Progress.json":report,"Evidence.json":facts,"Contributions.json":people}
    sources={f.relative_to(HERE).as_posix():sha256(f.read_bytes()).hexdigest()
             for f in sorted(HERE.rglob("*.py")) if f.resolve()==f}
    outputs["Tests.json"]=dict(task="PIP-379",methods=methods,passed=methods,failed=0,
        retained_inputs=dict(sorted(pins.items())),sources=sources,
        results={name:sha256(raw(obj)).hexdigest() for name,obj in outputs.items()},
        roadmap_credit=0,fresh_trades=0,live_authority=False)
    return {name:raw(payload) for name,payload in outputs.items()}


if __name__=="__main__":
    for name,payload in artifacts().items():
        path=HERE/name
        if path.resolve()!=path or path.read_bytes()!=payload:
            raise ValueError("Withhold the result. Archived output differs: "+name)
        print(name,sha256(payload).hexdigest())
    print("179 saved reviews confirmed. One reference indication, zero qualifying markets and zero trades.")
