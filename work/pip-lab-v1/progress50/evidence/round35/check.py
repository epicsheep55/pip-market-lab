"""PIP-353. Recreate the frozen evidence assessment with Python 3.12 -B -I -S."""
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
    ("evidence50","gate","Link prerequisites, separate price inspection from review credit and reconcile the retained outcome."),
    ("calculator","window","Verify market, migration, request and receipt clocks at the scan and independent review."),
    ("controls","dependencies","Check the dependency order and demonstrate the circular pricing prerequisite."),
    ("fees","cost_link","Check binding, coverage, expiry and exclusions for an independently adjudicated cost receipt."),
    ("months","archive","Reconcile three separate observation periods with retained independent summaries."),
    ("outliers","duplicates","Reject receipt reuse, observation duplicates and late substitutions."),
    ("progress_bars","prior","Reuse the retained discovery adjudicator and operator pair register."),
    ("regimes","profile","Verify the evidence boundary between reference, practice and profile-specific trials."),
    ("status","identity","Require matching market and quantity, exact 50-cent input and original requested tolerance."),
    ("critic","critic","Independently challenge changes to the score, circular requirements and supplied claims."),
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
    path = BASE/name
    if path != path.resolve() or not path.is_relative_to(BASE) or sha256(path.read_bytes()).hexdigest() != expected:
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
    assert (record["gone"],record["n"],record["verified_trades"]) == (1,4,0)
    assert record["accepted_index"] is None and record["accepted_pairs"] == 0
    assert not any(record[key] for key in ("synthetic","price_pair","costs_verified","funded_trial_ready","live_authority"))
    archive = mods["months"].proof()
    profile = mods["regimes"].proof()
    assert not any((archive["discovery"]["qualifying"],archive["diagnosis"]["usable"],
                    archive["impact"]["usable"],profile["transferable"],profile["verified_trades"]))
    blocked = g.withheld()
    assert list(map(len,blocked.values())) == [1,2,3]
    flow = mods["controls"].verify()
    controls = g.diagnosis()
    assert controls["can_inspect_before_macro"] and not controls["measurement_earns_credit"]
    assert not flow["credit_awarded"] and controls["cycle_if_blocked"] == flow["cycle_if_macro_required_before_pricing"]
    for key,digest in pins.items():
        verify(key,digest)
    assert record == g.status()
    methods = sum(p["methods"] for p in people)
    audit = dict(task="PIP-353",criterion="PIP-332",scope="Offline assessment of the fixed 50-cent exercise.",
                 requirements={str(i):list(g.required(i)) for i in (2,3,4)},
                 lost_proof={s:list(g.blocked_by(s)) for s in g.required(4)},
                 missing_independent_reviews=blocked,windows=archive,
                 dependency_review=flow,prior_negative_controls=controls,profile_boundary=profile)
    fingerprints = {f.relative_to(HERE).as_posix():sha256(f.read_bytes()).hexdigest()
                    for f in sorted(HERE.rglob("*.py")) if f.resolve() == f}
    team = save("Contributions.json", people)
    status = save("Status.json",record)
    evidence = save("Evidence.json",audit)
    save("Tests.json",dict(task="PIP-353",methods=methods,passed=methods,failed=0,
        retained_inputs=dict(sorted(pins.items())),sources=fingerprints,contributions=team,
        status=status,evidence=evidence,verified_trades=0,live_authority=False))
    print(len(people),"contributors.",methods,"methods passed.",len(pins),"pinned sources.")
    print("1/4. No independently accepted market or price pair. No verified trades or live permission.")


if __name__ == "__main__":
    main()
