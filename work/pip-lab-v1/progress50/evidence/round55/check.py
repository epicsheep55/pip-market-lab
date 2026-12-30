"""Independent, read-only verification. Exercise synthetic cases before any archived input."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLAN = "7862fe07ecac48cf9b293ebdaa1246dcfa9af7a9a1a1d32a278c8d2aead11d78"
SEALS = {
    "steps/grouping/Example.json":"00352e8891a800f895a74374bbe4417658bff5f74e7e0ef1edeb50f734ecb320",
    "evidence/round52/Result.json":"547ce831736126281967742755f5b46c5c731b2da230993513baee5708243781",
    "evidence/round52/Verification.json":"5cc5f5a62b28fd093b96a2bbbb2ab58855775f0d4b5a0d069c523c8c05f2d108",
}
OLD = "afbe5d7d3d06678738986080186bbccaa8033b84c5ce481552cd0163327d57f0"
OWNERS = {
    "evidence50":"Define the single protocol and integrate the optional index with exact source checks.",
    "controls":"Require the complete unaltered model, including both views, all labels and totals.",
    "outliers":"Locate earlier markets and amounts independently and preserve the size distinction.",
    "months":"Compare exact evidence and review times, elapsed time and missed cycles.",
    "status":"Distinguish verified timestamp refreshes, unverified repeats and substantive changes.",
    "fees":"Identify overlapping freshness, approval, sizing, route and safety topics.",
    "regimes":"Link the previous original change separately from the previous substantive change.",
    "progress_bars":"Create navigation targets for original IDs with explicit counts and keyboard access.",
    "calculator":"Reconstruct all labels, deltas, timestamps, prior links and jump lists independently.",
    "critic":"Challenge omissions, grouping, status changes, missing evidence and trust assertions.",
}


def digest(data):
    return sha256(data).hexdigest()


def read(path, pin=None):
    assert path.resolve()==path and path.is_relative_to(ROOT) and path.is_file()
    data=path.read_bytes()
    if pin is not None and digest(data)!=pin:
        raise ValueError("Changed sealed input " + path.name)
    return data


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":")).encode()


def pretty(obj):
    return (json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2)+"\n").encode()


def suite(owner, description):
    source = HERE/"test_overlay.py" if owner=="evidence50" else HERE/owner/"test_audit.py"
    spec = spec_from_file_location("synthetic55_"+owner,source)
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    log=StringIO()
    tests=unittest.defaultTestLoader.loadTestsFromModule(module)
    result=unittest.TextTestRunner(stream=log,failfast=True).run(tests)
    if not result.wasSuccessful() or not result.testsRun or result.skipped or result.expectedFailures:
        raise AssertionError(log.getvalue())
    return dict(id=owner,team="evidence",contribution=description,
                tests=source.relative_to(HERE).as_posix(),methods=result.testsRun)


def synthetic():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit("Run in Python 3.12 -B -I -S without arguments.")
    read(HERE/"Plan.md", PLAN)
    old=HERE.parent/"round49"
    code=json.loads(read(old/"Pin.json",OLD))
    for name in ("fiction.py","feed.py","controls/audit.py","fees/audit.py","months/audit.py",
                 "outliers/audit.py","status/audit.py","regimes/audit.py"):
        read(old/name,code[name])
    files=sorted(HERE.rglob("*.py"))+[HERE/"progress_bars/Display.md",HERE/"calculator/first-test-failure.txt"]
    pins={path.relative_to(HERE).as_posix():digest(read(path)) for path in files}
    people=[suite(name,scope) for name,scope in OWNERS.items()]
    assert len({x["id"] for x in people})==10
    assert pins=={path.relative_to(HERE).as_posix():digest(read(path)) for path in files}
    n=sum(row["methods"] for row in people)
    tests=dict(task="PIP-412",protocol=PLAN,old_feed_pin=OLD,synthetic_only=True,methods=n,
               passed=n,failed=0,sources=pins,contributors=digest(pretty(people)))
    return {"Contributions.json":pretty(people),"Before.json":pretty(tests)}


def scored(before):
    # Refuse all records until the synthetic suite and its exact source bundle are on disk.
    for file,raw in before.items():
        assert read(HERE/file)==raw
    assert set(before)=={"Contributions.json","Before.json"}
    observed, independent, receipt = (json.loads(read(ROOT/name,h)) for name,h in SEALS.items())
    assert observed["fictional"] is False and receipt["model"]["agree"] is True
    assert receipt["comparison_files"]["Example.json"]==SEALS["steps/grouping/Example.json"]
    assert receipt["result"]==SEALS["evidence/round52/Result.json"]
    saved=encode(observed["model"])
    assert saved==encode(independent["model"])
    assert digest(saved)==receipt["model"]["model_sha256"]
    tool=run_path(str(HERE/"overlay.py"))
    overlay=tool["build"](observed["model"])
    assert saved==encode(observed["model"]) and digest(saved)==overlay["source_sha256"]
    assert tool["verify"](independent["model"],overlay)
    assert saved==encode(independent["model"])
    records=observed["model"]["rows"]
    prior=independent["readings"]
    items=overlay["items"]
    assert len(items)==len(records)==len(prior)
    for i,(r,old,item) in enumerate(zip(records,prior,items,strict=True)):
        assert i==r["i"]==item["i"]==old["i"]
        assert all(encode(old[name])==encode(item[name])
                   for name in ("i","prior","changed","state","approved","usable"))
        assert item["age"]==old["freshness"] and item["unknown"]==old["unresolved"]
        assert all(encode(item[name])==encode(r[name]) for name in ("at","migration_at"))
    assert overlay["jumps"]["all"]==list(range(len(records)))
    assert not any(independent["qualification"][k] for k in ("live_authority","verified_trades","official_credit"))
    assert receipt["lost_rows"]==0 and not receipt["schedule_changed"]
    original=dict()
    for name in ("global_view","selected_total"):
        view=independent["views"][name]
        original[name]={k:view[k] for k in ("rows","groups","multirow_groups","singletons","joined")}
    raw_clock=[item["i"] for item in items if item["changed"]==["migration_at"]]
    other=[item["i"] for item in items if set(item["changed"])-{"migration_at"}]
    no_delta=[item["i"] for item in items if item["prior"] is not None and not item["changed"]]
    assert len(raw_clock)==receipt["changes"]["later_source_time_only"]
    assert other==receipt["changes"]["later_source_plus_other"]
    assert no_delta==receipt["changes"]["unchanged_unverified"]
    assert len(raw_clock)+len(other)+len(no_delta)==overlay["counts"]["repeat"]
    raw_index=encode(overlay)
    summary=dict(task="PIP-412",protocol=PLAN,synthetic_receipt=digest(before["Before.json"]),
                 sealed_inputs=SEALS,model_sha256=digest(saved),index_sha256=digest(raw_index),
                 original=original,counts=overlay["counts"],raw_repeat_types=dict(
                     timestamp_only=len(raw_clock),other_changes=other,no_field_change=no_delta),
                 direct_jumps={key:overlay["jumps"][key] for key in
                               ("material","unverified","size_switch","approval","sizing","route","safety")},
                 both_views_verified=True,source_unchanged=True,lost_rows=0,
                 no_new_observations=True,schedule_changed=False,verified_trades=0,official_credit=0,
                 live_authority=False)
    return {"Index.json":raw_index,"Summary.json":pretty(summary)}


if __name__=="__main__":
    before=synthetic()
    discovery=scored(before)
    for name,raw in {**before,**discovery}.items():
        if read(HERE/name)!=raw:
            raise ValueError("Retained file changed " + name)
        print(name,digest(raw))
    print("Original feed intact. All jumps and individual annotations independently reproduced.")
