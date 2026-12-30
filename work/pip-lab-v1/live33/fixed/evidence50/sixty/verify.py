"""Run only offline demonstrations by default. Never opens study observations."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
FILES=("second.py","receipt.py","controls/ledger.py","controls/cuts.py","critic/check.py","examples.py",
       "inert.py","SyntheticV2.json","trial.py","SyntheticV3.json","Owners.json","Review.md","verify.py")


def sources():
    return {name:sha256((HERE/name).read_bytes()).hexdigest() for name in FILES}


def proof():
    plan=(HERE.parents[1]/"operator/sixty/Plan.md").read_bytes()
    rule=run_path(str(HERE/"second.py"))
    if sha256(plan).hexdigest()!=rule["PLAN"]:
        raise ValueError("plan changed")
    parts={name:run_path(str(HERE/file))["proof"]() for name,file in (
        ("controls","controls/ledger.py"),("cuts","controls/cuts.py"),
        ("critic","critic/check.py"),("evidence50","examples.py"))}
    return dict(plan=rule["PLAN"],files=sources(),synthetic_checks=parts,artificial=True,
                credit=0,observed_markets=0,qualifying_sales=0,live_authority=False)


def pack(x):
    return (json.dumps(x,sort_keys=True,allow_nan=False,ensure_ascii=True,indent=2)+"\n").encode("ascii")


if __name__=="__main__":
    raw=(HERE/"Reader.json").read_bytes()
    if json.loads(raw)["files"]!=sources() or pack(proof())!=raw:
        raise ValueError("sealed independent reader changed")
    print("PASS synthetic checks only",sha256(raw).hexdigest())
