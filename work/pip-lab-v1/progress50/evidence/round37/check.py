"""PIP-361. Recreate the calendar and registration rehearsal with Python 3.12 -B -I -S."""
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
    ("evidence50","admission","Reconcile the combined blocklist and exercise retained one-use reservations."),
    ("calculator","calendar","Recover the prior outcome and warmup dates, including the July 2025 gap."),
    ("controls","cross","Distinguish two price feeds, four source combinations and two overlapping starts."),
    ("fees","replay","Check four charge settings and identical original results before and after a correction."),
    ("months","intervals","Merge half-open date ranges and challenge exact overlap boundaries."),
    ("outliers","restart","Reconcile duplicate events, repeated starts and changed exit times."),
    ("progress_bars","watch","Separate three examined reference-only samples from verified prospective trades."),
    ("regimes","exits","Trace the order of later rule changes and dates already studied."),
    ("status","registration","Check the shape of a prespecified research period and strict UTC order."),
    ("critic","critic","Challenge replay, relabeling, period boundaries and persistence across processes."),
]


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
    if Path(name).is_absolute() or not path.is_relative_to(BASE.parent) or sha256(path.read_bytes()).hexdigest() != expected:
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
    record = g.status()
    catalog = g.blocklist()
    facts = {k:mod.proof() for k,mod in mods.items() if hasattr(mod,"proof")}
    calc, ctrl, retry, sales, watch, changes = (facts[k] for k in
        ("calculator","controls","fees","outliers","progress_bars","regimes"))
    assert not any(record[k] for k in ("eligible","retained_slots","fresh_trades","live_authority"))
    assert catalog["records"] == calc["windows"] and catalog["reference"] == watch["observed"]
    assert catalog["outcome_days"] == changes["distinct_study_days"] + calc["transfer_gap_days"]
    assert calc["shared_days"] == ctrl["unique_scored_days"] == catalog["shared_days"] == 487
    assert calc["restart_days"] == retry["calendar"]["restart_dates"] == changes["restart_days_inside_later"]
    assert calc["full_days"] == retry["calendar"]["distinct_dates"] == 514
    assert sales["source_study"]["repeated_restart_slots"] == ctrl["shared_restart_days"]*4
    assert sales["kucoin_daily_base"]["restart_only"] == retry["calendar"]["fee_added_dates"] == 0
    assert sales["source_study"]["fresh_closures"] == 0 and changes["new_decision_dates"] == 0
    assert mods["months"].coalesce(ctrl["windows"]) == [["2025-07-25","2026-12-01"]]
    assert mods["months"].coalesce([r for r in ctrl["windows"] if r["role"] == "used"]) == [
        ["2025-08-01","2026-12-01"]]
    for window in ctrl["windows"]:
        assert any(all(row[key]==window[key] for key in ("role","source"))
                   and row["start"]<=window["start"]<window["end"]<=row["end"]
                   for row in calc["windows"])
    assert not any(p.name.startswith("trial_") for p in HERE.iterdir())
    for key,digest in pins.items():
        verify(key,digest)
    assert g.status() == record
    methods = sum(p["methods"] for p in people)
    fingerprints = {f.relative_to(HERE).as_posix():sha256(f.read_bytes()).hexdigest()
                    for f in sorted(HERE.rglob("*.py")) if f.resolve() == f}
    team = save("Contributions.json", people)
    status = save("Status.json",record)
    blocklist = save("Blocklist.json",catalog)
    evidence = save("Evidence.json",facts)
    save("Tests.json",dict(task="PIP-361",methods=methods,passed=methods,failed=0,
        retained_inputs=dict(sorted(pins.items())),sources=fingerprints,contributions=team,
        status=status,blocklist=blocklist,evidence=evidence,fresh_trades=0,live_authority=False))
    print(len(people),"contributors.",methods,"methods passed.",len(pins),"pinned sources.")
    print("903 distinct historic outcome dates. No independently registered fresh case.")


if __name__ == "__main__":
    main()
