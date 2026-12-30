"""Offline replay of timing evidence for the registered nominal 60-cent study."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
TESTS=("integration.py","overlap/verify.py","critic/verify.py")
OWN=TESTS+("Owners.json","adapter.py","FirstAdapter.txt","verify.py")
SOURCE=("operator/sixty/Plan.md","operator/study/release.py","dataset/field/collector.py",
        "routing/control/dispatcher.py","routing/control/prices.py","validation/eight/guard.py",
        "validation/eight/integrated.py","validation/eight/Result.json")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def pins():
    own={p:digest(HERE/p) for p in OWN}
    source={p:digest(FIX/p) for p in SOURCE}
    assert own["adapter.py"]=="55d61625b77771b67eb309311207d3ec64a98672645d647ef07590885e01b69e"
    assert source["validation/eight/Result.json"]=="f4fd162d4a8c5615988d30655c67103229efde31b2c7b44679b507d431dd1e78"
    previous=json.loads((HERE.parent/"eight/Result.json").read_bytes())["sha256"]
    for name in ("guard.py","integrated.py"):
        assert source["validation/eight/"+name]==previous["owned"][name]
    for name in ("routing/control/dispatcher.py","routing/control/prices.py","operator/study/release.py"):
        assert source[name]==previous["other"][name]
    for name,expected in previous["common_staged"].items():
        assert digest(FIX/"operator/trial03"/name)==expected
    return dict(own=own,source=source)


def compute():
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise ValueError("Python 3.12 with assertions required")
    hashes=pins()
    results={name:runpy.run_path(str(HERE/name))["verify"]() for name in TESTS}
    study,receipts,timing=results.values()
    assert len(study["preflight_and_send"])==10
    for step in ("review","publish"):
        assert study["batch"][step]["120000000"]["complete"]==[True,True]
        assert study["batch"][step]["250000000"]["complete"]==[False,True]
    assert receipts["wire"]["terminal_refusals"]==20
    assert receipts["original"]["assigned"]==3 and receipts["original"]["credit"]==0
    assert receipts["v1_v2"]["withdrawn_receipt_completed"]==[True,False]
    assert timing["current_sha256"]==hashes["own"]["adapter.py"]
    assert timing["current"]["cases"]==288 and not timing["current"]["failures"]
    assert len(timing["first"]["failures"])==8
    assert timing["release"]["accepted"]==[1000,999,1,0]
    assert hashes==pins()
    return json.loads(json.dumps(dict(sha256=hashes,tests=results),allow_nan=False))


def verify():
    saved=json.loads((HERE/"Result.json").read_bytes())
    if pins()!=saved["sha256"] or compute()!=saved:
        raise ValueError("Source or results changed")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [r["id"] for r in owners]==["validation","overlap","critic"]
    assert all(r["task"] and (HERE/r["file"]).is_file() for r in owners)
    return dict(offline=True,requests=0,preflight_and_send=10,shared=4,terminal_checks=20,
                timing_cases=288,interrupted_assignments=3,interrupted_credit=0)


if __name__=="__main__":
    print(verify())
