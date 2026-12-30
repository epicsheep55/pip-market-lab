"""PIP-345. Local, sealed research evidence only. No operator actions."""
from collections import Counter
from hashlib import sha256
import importlib.util
from itertools import product
import io
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0,str(HERE))
sys.dont_write_bytecode = True
from compatibility import compare, _records
from test_join import reconcile
import profiles

ROLES = [
    ("evidence50","Keep each reporting claim within the reviewed source and its actual scope."),
    ("calculator","Count the same historical closures only once across a full run and restart."),
    ("controls","Distinguish preliminary market counts from both mandatory risk approvals."),
    ("fees","Separate estimated costs and unknown charges from distinct synthetic deposits."),
    ("months","Check the elapsed time between original and later practice indications."),
    ("outliers","Distinguish scan times and scheduled historical exits from sale receipt times."),
    ("progress_bars","Verify the existing score and absence of retained protected evidence."),
    ("regimes","Check requested versus recorded tolerances and limits of endpoint attribution."),
    ("status","Compare the raw practice quantities and recorded route objections."),
    ("critic","Challenge all ordered comparisons, unsupported caller assertions and mutation."),
]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(name, path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec)
    previous=sys.path[:]
    try:
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path[:]=previous


def tests(who,path):
    mod=load("_tests31_"+who,path)
    cases=unittest.defaultTestLoader.loadTestsFromModule(mod)
    log=io.StringIO()
    outcome=unittest.TextTestRunner(stream=log).run(cases)
    assert outcome.testsRun and outcome.wasSuccessful() and not outcome.skipped, log.getvalue()
    return outcome.testsRun


def verify(pins):
    for name,expected in pins.items():
        path=BASE/name
        assert not Path(name).is_absolute() and path.resolve()==path and path.is_relative_to(BASE)
        assert digest(path)==expected, "Retained source changed. Review " + name


def save(name,value):
    raw=(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode()
    dest=HERE/name
    if not dest.exists() or dest.read_bytes()!=raw:
        tmp=dest.with_suffix(".pending")
        tmp.write_bytes(raw)
        tmp.replace(dest)
    assert json.loads(dest.read_bytes())==value
    print(name, digest(dest))
    return digest(dest)


def main():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.flags.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit("Use Python 3.12 -B -I -S and no supplied records.")
    facts, pins, people = {}, {}, []
    verify(profiles.SOURCES)
    pins.update(profiles.SOURCES)
    facts["profiles"]=profiles.proof()
    for who,role in ROLES:
        if who=="evidence50":
            script, test = "compatibility.py","test_join.py"
        elif who=="critic":
            script=test="critic/test_critic.py"
        else:
            script,test=who+"/facts.py",who+"/test_facts.py"
            mod=load("_proof31_"+who,HERE/script)
            verify(mod.SOURCES)
            for name,seal in mod.SOURCES.items():
                assert pins.setdefault(name,seal)==seal
            facts[who]=mod.proof()
        count=tests(who,HERE/test)
        people.append(dict(id=who,team="evidence",contribution=role,file=script,check=test,methods=count))
    assert len({person["id"] for person in people}) == len(ROLES) == 10
    reconcile(facts)
    records=_records()
    results={(a,b):compare(a,b) for a,b in product(records,repeat=2)}
    assert all(compare(b,a)==row for (a,b),row in results.items())
    assert not any(v["wallet_performance"] or v["verified_trades"] or v["live_authority"]
                   for v in results.values())
    counts=Counter(v["relation"] for v in results.values())
    assert counts == dict(same_record=13,same_exercise=4,separate=152,unavailable=27)
    verify(pins)
    samples=[("watch_50","sim_8"), ("sim_8","sim_828"), ("practice_buy","practice_sale"),
             ("practice_sale","filtered_sale"), ("practice_sale","practice_later"),
             ("inferred","practice_sale"), ("watch_50","practice_buy"), ("sim_refund","practice_buy"),
             ("ohlc_full","ohlc_restart"), ("watch_50","protected")]
    facts["comparisons"]=[dict(left=a,right=b,**results[a,b]) for a,b in samples]
    checks=sum(p["methods"] for p in people)
    codes={p.relative_to(HERE).as_posix():digest(p) for p in sorted(HERE.rglob("*.py"))}
    contributors=save("Contributions.json",people)
    reference=save("Evidence.json",facts)
    save("Tests.json",dict(task="PIP-345",methods=checks,passed=checks,failed=0,comparisons=len(results),
          outcomes=dict(counts),wallet_performance=False,verified_trades=0,live_authority=False,
          retained_inputs=dict(sorted(pins.items())),sources=codes,contributions=contributors,evidence=reference))
    print(checks,"methods passed.",len(results),"comparisons.",len(pins),"retained source files.")


if __name__=="__main__":
    main()
