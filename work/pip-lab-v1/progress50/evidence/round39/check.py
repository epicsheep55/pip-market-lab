"""PIP-367. Recreate the six-study comparison of settled historical balances with Python 3.12 -B -I -S."""
from hashlib import sha256
from importlib.util import spec_from_file_location, module_from_spec
from io import StringIO
import json
from pathlib import Path
import sys
import unittest


HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
ROLES = [
    ("evidence50","comparison","Match the two fees, feeds, periods and baselines. Reconcile six independent review checks."),
    ("calculator","audit","Verify the rolling weekly debit limit in round 25."),
    ("controls","audit","Verify two-feed nomination agreement in round 27."),
    ("outliers","audit","Verify the weekly strength filter in round 29."),
    ("regimes","audit","Verify past simulated profit filtering in round 31."),
    ("progress_bars","audit","Verify the six-hour loss exit in round 35."),
    ("status","audit","Verify ranking by relative six-hour weakness in round 37."),
    ("months","audit","Reconcile calendar boundaries and overlap across the six reviewed plans."),
    ("fees","audit","Validate charge units, matched controls, gross and net accounting and display precision."),
    ("critic","audit","Independently recalculate from fractions and test row order, malformed cases and near ties."),
]
ROUNDS = {"calculator":25,"controls":27,"outliers":29,"regimes":31,"progress_bars":35,"status":37}
PIN = "3f029535e3c3e99138835f498c26ff2620c9cc02b6dbf2d31ed9cfcbeeb4f770"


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
    if Path(name).is_absolute() or not path.is_relative_to(BASE/"ideas") or sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("Check the prior version before proceeding " + name)


def run_tests(script, who):
    suite = unittest.defaultTestLoader.loadTestsFromModule(load(script, "_tests_" + who))
    log = StringIO()
    result = unittest.TextTestRunner(stream=log).run(suite)
    if not result.wasSuccessful() or not result.testsRun or result.skipped or result.expectedFailures:
        raise AssertionError(log.getvalue())
    return result.testsRun


def save(name, payload):
    dest = HERE/name
    if dest.resolve() != dest or not dest.is_relative_to(HERE):
        raise ValueError("Unexpected output path")
    buf = (json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2)+"\n").encode("utf8")
    if not dest.exists() or dest.read_bytes() != buf:
        dest.write_bytes(buf)
    check = dest.read_bytes()
    assert check == buf and json.loads(check) == payload
    print(name,sha256(check).hexdigest())
    return sha256(check).hexdigest()


def main():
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
    g = mods["evidence50"]
    comparison,benchmarks = g.assess()
    studies = {}
    for who,n in ROUNDS.items():
        review = mods[who].proof()
        assert review["round"] == n and review["review"].strip()
        for window in g.WINDOWS:
            expected = comparison[str(n)][window]
            assert all(type(k) is int for k in review[window].values())
            assert review[window] == expected, (n,window,"disagreement")
        studies[str(n)] = dict(reviewer=who, note=review["review"],
           accounts=f"ideas/round{n}/Accounts.csv", review=f"ideas/round{n}/Agreement.json",
           release=f"ideas/round{n}/Release.json", plan=f"ideas/round{n}/Plan.md")
    periods = mods["months"].proof()
    costs = mods["fees"].proof()
    assert periods["full"]["days"]==487 and periods["restart"]["days"]==periods["shared_days"]==122
    assert periods["new_days"]==0 and costs["settled"]==48 and costs["matched_control_pairs"]==len(benchmarks)==8
    denominator = {k:2 if k=="extra" else 4 for k in g.KEYS}
    fee_keys = dict(cash="above_start",passive="above_passive",control="above_daily",
                   no_best="no_best_above_start",no_asset="no_asset_above_start",sales="at_least_100")
    for w in g.WINDOWS:
        total = {k:sum(case[w][k] for case in comparison.values()) for k in g.KEYS}
        assert all(total[k]==costs["by_window"][w][field] for k,field in fee_keys.items())
        assert total["extra"] == (9 if w=="full" else 0)
    assert g.assess()==(comparison,benchmarks)
    for key,digest in pins.items():
        verify(key,digest)
    methods = sum(p["methods"] for p in people)
    facts = dict(task="PIP-367",scope="Historical comparisons only. Each denominator is per trial and window.",
        denominators=denominator,periods=periods,unit="modeled US dollars",benchmarks=benchmarks,
        tests=dict(cash="cash > 8",passive="cash > matching passive SOL", control="cash > matching daily rule",
                   no_best="no_best > 8",no_asset="no_asset > 8",sales="sales >= 100",
                   extra="cash > 8 only for the two cases with 0.0002 extra per side"),
        restart_note="The 100-sale and two removal checks are additional diagnostics on restarts.",
        studies=studies,costs=costs,roadmap_credit=0,fresh_trades=0,live_authority=False)
    fingerprints = {f.relative_to(HERE).as_posix():sha256(f.read_bytes()).hexdigest()
                    for f in sorted(HERE.rglob("*.py")) if f.resolve() == f}
    buf=(json.dumps(comparison,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()
    assert sha256(buf).hexdigest()==PIN
    if (HERE/"Comparison.json").exists():
        assert (HERE/"Comparison.json").read_bytes()==buf, "Frozen comparison changed"
    tally = save("Comparison.json",comparison)
    team = save("Contributions.json",people)
    evidence = save("Evidence.json",facts)
    save("Tests.json",dict(task="PIP-367",methods=methods,passed=methods,failed=0,
        retained_inputs=dict(sorted(pins.items())),sources=fingerprints,contributions=team,
        comparison=tally,evidence=evidence,roadmap_credit=0,fresh_trades=0,live_authority=False))
    print(len(people),"contributors.",methods,"methods passed.",len(pins),"pinned sources.")
    print("48 settled historical cases. No new evidence credit.")


if __name__ == "__main__":
    main()
