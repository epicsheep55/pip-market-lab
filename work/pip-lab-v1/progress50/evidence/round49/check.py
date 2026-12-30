"""PIP-398. Read-only synthetic verification. No observation or external source paths."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest


HERE = Path(__file__).resolve().parent
OWNERS = {
    "evidence50": "Integrate both views, design the fictional interleaving and compare 1,296 sequences.",
    "controls": "Validate exact anonymous identities, original ordinals and prior references.",
    "months": "Check chronological order, exact ages and uninterrupted review intervals.",
    "status": "Check closed label sets, risk decisions and unverifiable evidence.",
    "outliers": "Compare each nonmonetary field and freshness separately.",
    "fees": "Validate monetary units, amounts, ceilings and price changes.",
    "regimes": "Decode the strict JSON wire format and reject ambiguous numbers or members.",
    "calculator": "Independently reconstruct both partitions and verify original change links.",
    "progress_bars": "Test display counts and write the keyboard and source-detail contract.",
    "critic": "Challenge the public interface with independent invented cases.",
}
EXAMPLE = "4316261dcc2e328ca7e556179f9c3cabaa753e692e18916134d3438d752ae43a"


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False,
                      separators=(",",":")).encode("utf8")


def pretty(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def fixed(name):
    path = HERE/name
    if not path.is_relative_to(HERE) or path.resolve()!=path or not path.is_file():
        raise ValueError("A local verification file is unavailable")
    return path.read_bytes()


def run_suite(owner, scope):
    file = "test_feed.py" if owner == "evidence50" else owner + "/test_audit.py"
    spec = spec_from_file_location("r49_"+owner, HERE/file)
    m = module_from_spec(spec)
    spec.loader.exec_module(m)
    suite = unittest.defaultTestLoader.loadTestsFromModule(m)
    log = StringIO()
    outcome = unittest.TextTestRunner(stream=log,failfast=True).run(suite)
    if not outcome.wasSuccessful() or not outcome.testsRun or outcome.skipped or outcome.expectedFailures:
        raise AssertionError(log.getvalue())
    return dict(id=owner, team="evidence", tests=file, methods=outcome.testsRun, contribution=scope)


def summary(groups):
    fields = ("approved", "usable", "unknown", "changed", "veto", "review")
    states = {k:sum(g["state"] == k for g in groups) for k in fields}
    size = sum(g["count"] for g in groups)
    return dict(rows=size, groups=len(groups), joined=size-len(groups), states=states)


def checked():
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site and len(sys.argv)==1):
        raise SystemExit("Use Python 3.12 -B -I -S with no inputs.")
    contributors = [run_suite(who, task) for who, task in OWNERS.items()]
    assert len({c["id"] for c in contributors}) == 10
    source = fixed("syntheticExample.json")
    assert digest(source) == EXAMPLE
    obj = json.loads(source)
    assert set(obj) == {"fictional", "model"} and obj["fictional"] is True
    assert canonical(run_path(str(HERE/"fiction.py"))["example"]()) == source
    model = obj["model"]
    built = run_path(str(HERE/"feed.py"))["from_bytes"](canonical(model["rows"]))
    assert canonical(model) == canonical(built)
    run_path(str(HERE/"calculator/audit.py"))["validate"](model)
    run_path(str(HERE/"progress_bars/audit.py"))["check"](model)
    global_counts = summary(model["groups"])
    selected = [dict(asset=t["asset"],pool=t["pool"],principal=t["principal"],**summary(t["groups"]))
                for t in model["tracks"]]
    assert sum(t["rows"] for t in selected) == global_counts["rows"] == 30
    assert global_counts["groups"] == 26 and sum(t["groups"] for t in selected) == 21
    singleton = {g["first"] for g in model["groups"] if g["count"] == 1}
    assert all(i in singleton for i in (6,7,9,12,13,14,15,16,17,18,24,25,26,27))
    n = sum(c["methods"] for c in contributors)
    findings = dict(task="PIP-398",fictional=True, methods=n,passed=n,failed=0,
                    enumerated_sequences=1296,global_view=global_counts,tracks=selected,
                    observations_read=0,display_only=True,changes_schedule=False,credit=0,live_authority=False)
    products = {"Contributions.json":pretty(contributors),"Results.json":pretty(findings)}
    paths = ["check.py","feed.py","fiction.py","test_feed.py","progress_bars/Contract.md",
             "syntheticExample.json"]
    for owner in OWNERS:
        if owner!="evidence50":
            paths.append(owner+"/test_audit.py")
            if owner!="critic":
                paths.append(owner+"/audit.py")
    pins = {name:digest(fixed(name)) for name in paths}
    pins.update({key:digest(value) for key,value in products.items()})
    products["Pin.json"] = pretty(pins)
    return products


if __name__ == "__main__":
    for name, raw in checked().items():
        if fixed(name) != raw:
            raise ValueError("Verification changed for " + name)
        print(name, digest(raw))
    print("Both fictional views preserve every original review. No scheduling or trading action.")
