"""PIP-373. Recreate the eight archived daily controls with Python 3.12 -B -I -S."""
from decimal import Decimal as D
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
    ("evidence50","daily","Reconcile the eight control cases and attribute the 24 full-period differences."),
    ("calculator","audit","Verify original and independent account, review, sale and plan receipts."),
    ("controls","audit","Match every use of daily and passive balances in the six earlier trials."),
    ("fees","audit","Reconcile the debit, credit, realized net, gross, expenses and settled cash for each sale."),
    ("months","audit","Identify actual overlaps, prior gains and later losses at the reset boundary."),
    ("outliers","audit","Recover the best sale and strongest positive cumulative coin with exact arithmetic."),
    ("progress_bars","audit","Check SOL comparisons, fees and the original scope of the 100-sale test."),
    ("regimes","audit","Trace one-hour entry delay, sale sequence and possible unresolved positions."),
    ("status","audit","Check six-hour nomination schedule, missing decisions and chronology."),
    ("critic","audit","Rebuild account measures from exact fractions, challenge aliases and verify margin attribution."),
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
    counts,cases=g.assess()
    margin=g.breakdown()
    facts={k:mod.proof() for k,mod in mods.items() if hasattr(mod,"proof")}
    primary,links,expense,period,omission,bench,sequence,picks=(
        facts[k] for k in ("calculator","controls","fees","months","outliers","progress_bars","regimes","status"))
    assert primary["matched"] and primary["accounts"]==links["unique_controls"]==len(cases)==8
    assert links["cases"]==48 and links["uses_per_control"]==6 and links["repeated_uses"]==40
    assert len(margin["differences"])==24 and margin["daily_higher"]["net"]==24
    assert not links["wins_by_window"]["full"]["control"] and not any(margin["ties"].values())
    assert all(set(source)==set(cases) for source in (sequence,picks,expense["cases"],omission["cases"]))
    for key,r in cases.items():
        w,venue,fee=key.split("|")
        first=primary["cases"]["|".join((w,venue,venue,"daily",fee))]
        trade,clock=sequence[key],picks[key]
        assert first["sales"]==r["sales"]==trade["sales"]==clock["bought"]==trade["purchases"]
        assert first["reviews"]==trade["reviews"]==clock["unique"]==clock["reviews"]==(1948 if w=="full" else 488)
        assert clock["busy"]==trade["busy"] and clock["blank"]==trade["blank"]
        assert clock["open"]==trade["refused_open"] and clock["close"]==trade["refused_close"]
        assert trade["timed"]+trade["stops"]==r["sales"] and trade["stops"]==r["stops"]
        assert not any((clock["gaps"],trade["missing"],trade["unresolved"],trade["extensions"],
                        trade["duplicate_purchases"],r["missing"],r["unresolved"]))
        assert r["sales"]==expense["cases"][key]["sales"]
        assert all(D(r[k])==D(expense["cases"][key][k]) for k in ("cash","gross","cost"))
        assert all(D(r[k])==D(omission["cases"][key][k])
                   for k in ("no_asset","no_best","best_sale","best_coin"))
        assert r["top"]==omission["cases"][key]["top"]
    assert sum(a["reviews"] for a in picks.values())==primary["reviews"]==9744
    assert sum(a["sales"] for a in sequence.values())==primary["sales"]==949
    for pair in period["pairs"]:
        k=f"{pair['feed']}|{pair['micro']}"
        full,restart=cases["full|"+k],cases["restart|"+k]
        assert pair["economic_duplicates"]==restart["sales"]==35 and not pair["changes"]
        assert D(full["net"])==D(pair["prior_net"])+D(restart["net"])
        assert D(restart["net"])==D(pair["full_overlap_net"])<0
    for w in g.WINDOWS:
        assert counts[w]["cash"]==bench[w]["above_cash"]
        assert counts[w]["passive"]==bench[w]["above_passive"]
        assert counts[w]["sales"]==bench[w]["at_least_100"]
    assert g.assess()==(counts,cases)
    for key,digest in pins.items():
        verify(key,digest)
    methods=sum(p["methods"] for p in people)
    facts.update(scope="Three keys identify each daily case. Start, matched feed and extra microdollars per side.",
        windows_utc=dict(full=["2025-08-01","2026-12-01"], restart=["2026-08-01","2026-12-01"],
                         end_exclusive=True),
        denominators={k:2 if k=="extra" else 4 for k in g.COLUMNS},
        amounts="Modeled dollars. Cash, no_best and no_asset include $8. Net amounts subtract $8.",
        thresholds="Strictly above cash, matched SOL or $8 after each separate removal. At least 100 sales.",
        limits="Restart removal and sale thresholds are diagnostics. The same four full controls recur six times.",
        operating_credit=0,fresh_trades=0,live_authority=False)
    outputs={"Comparison.json":counts,"Cases.json":cases,"Margins.json":margin,
             "Evidence.json":facts,"Contributions.json":people}
    sources={f.relative_to(HERE).as_posix():sha256(f.read_bytes()).hexdigest()
             for f in sorted(HERE.rglob("*.py")) if f.resolve()==f}
    outputs["Tests.json"]=dict(task="PIP-373",methods=methods,passed=methods,failed=0,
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
    print("Eight controls matched. 9,744 review rows, 949 sales including 140 repeated restart rows.")
