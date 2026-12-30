"""PIP-197 independent calculations. First seal, then test, then run."""
import json
import runpy
import sys
from datetime import datetime,UTC
from pathlib import Path

HERE=Path(__file__).resolve().parent
PIN="d96e621de2dc7bb612d8498fcd47e265ba8541eb947730fa28701370ca976aa0"
def load(name):
    return runpy.run_path(str(HERE/(name+".py")))

src=load("bars")
save,read,digest,require=(src[k] for k in ("save","read","digest","require"))


def seal(create=False):
    freeze=json.loads(read(HERE.parent/"Freeze.json",PIN))
    require(freeze["task"]=="PIP-197","study")
    for folder,group in ((HERE.parent,"design"),(src["LAB"],"lab")):
        for name,pin in freeze[group].items():
            read(folder/name,pin)
    src["verify_prior"]()
    filenames=("Design.md","bars.py","account.py","limits.py","check.py","../Freeze.json")
    pins={name:digest(read(HERE/name)) for name in filenames}
    path=HERE/"Seal.json"
    if create and not path.exists():
        save("Seal.json",dict(study="PIP-197",role="independent challenge",utc=datetime.now(UTC).isoformat(),
                              sha256=pins))
    require(json.loads(read(path))["sha256"]==pins,"code or design changed")
    return digest(read(path))


def evaluate():
    pin=seal()
    mechanics=load("account")
    critique=load("limits")
    matched=src["dates_and_prices"]()
    paths={}
    for w,z in matched["periods"].items():
        for account in src["CASES"]:
            for rate in src["RATES"]:
                key="|".join((w,account,rate))
                paths[key]=mechanics["path"](w,account,rate,z)
    verified=mechanics["prior_checks"](paths)
    differences=mechanics["scaling"](paths)
    tolerance,both=critique["compare"](matched["periods"],paths)
    require(len(paths)==24 and sum(len(v["monthly"]) for v in paths.values())==144 and
            len(tolerance)==72 and len(both)==36,"coverage")
    require(seal()==pin,"source changed")
    receipt={"Seal.json":pin}
    for name,obj in (("Synthetic",critique["fixtures"]()),("Depth",critique["liquidity"]()),
                     ("Bars",matched),("Paths",paths),("Scaling",differences),("Slippage",tolerance),
                     ("Both",both)):
        receipt[name+".json"]=save(name+".json",obj)
    return save("Independent.json",dict(sha256=receipt,prior_checks=verified,
                units="integer microdollars, UTC Unix seconds, hundredths of a basis point per leg"))


if __name__=="__main__":
    cmd,=sys.argv[1:]
    if cmd=="seal":
        print(seal(True))
    elif cmd=="test":
        seal()
        model=load("limits")
        print(save("Synthetic.json",model["fixtures"]()))
        print(save("Depth.json",model["liquidity"]()))
    elif cmd=="run":
        print(evaluate())
    else:
        raise ValueError("seal, test, or run")
