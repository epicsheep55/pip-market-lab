"""Freeze published source hashes and project the records needed for offline replay."""
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import time
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
PUB=HERE.parents[3]/"outputs/Pip-Leap"
PREV=HERE.parent/"onchain/quotes/sources"
PLAN="814546ee584f4608656fb3a692b77b7bab879408c61233eed83efad616adc1c2"
KEYS=("Costs/Notes.md","Costs.json","Costs/Validation.zip","Sizing/Both/Size-kit.zip",
      "Sizing/Both/Size.json","Holding/Study.md","Paths/Plan.md","Paths/Paths.json",
      "Desk/Reference-sizing.zip","Desk/Price-checks.json","prior/Freeze.json","prior/comparison-01.json")


def need(ok,note):
    if not ok:
        raise ValueError(note)


def sha(data):
    return sha256(data).hexdigest()


def blob(obj):
    return (json.dumps(obj,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode()


def inputs():
    collected, members, hashes = {}, {}, {}
    for key in KEYS:
        p=PREV/key[6:] if key.startswith("prior/") else PUB/key
        need(p==p.resolve() and p.is_file() and p.stat().st_size<2_000_000,key)
        raw=p.read_bytes()
        hashes[key]=sha(raw)
        if key.endswith(".json"):
            collected[key]=json.loads(raw)
        if key.endswith(".zip"):
            names={"Size-kit.zip":["Fit.md","fit.py","boundary.py","Plan.md"],
                   "Validation.zip":["validate.py"],"Reference-sizing.zip":["Notes.md","grid.txt"]}
            with ZipFile(BytesIO(raw)) as z:
                for name in names[p.name]:
                    members[key+"/"+name]=sha(z.read(name))
    path=collected["Paths/Paths.json"]
    sizing=collected["Sizing/Both/Size.json"]
    price=collected["prior/comparison-01.json"]
    terms=collected["prior/Freeze.json"]["terms"]
    need(price["pin"]==hashes["prior/Freeze.json"] and len(price["rows"])==1,"quote")
    q=price["rows"][0]
    compact=dict(versions=sizing["code"],sizing=sizing["profiles"],costs=collected["Costs.json"]["cases"],
        prices=collected["Desk/Price-checks.json"]["disjoint"],members=members,
        path_clock=path["series"],account=path["storage"],
        paths=[r for r in path["comparisons"] if r["plan"]==620000],
        quote={k:q[k] for k in ("asset","paired","lot","first","last","initial_stated","later_stated",
                                 "open","later","same_labels","first_end","last_end","gap_seconds")},
        principal=terms["principal"])
    return hashes,blob(compact)


def validate(lock,originals=False):
    seal=(HERE/"Frozen.json").read_bytes()
    need(sha(seal)==lock,"freeze")
    obj=json.loads(seal)
    need(set(obj["inputs"])==set(KEYS) and obj["method"]==PLAN==sha((HERE/"Plan.md").read_bytes()),"spec")
    need(sha((HERE/"freeze.py").read_bytes())==obj["projector"],"projector")
    data=gzip.decompress((HERE/"evidence.json.gz").read_bytes())
    need(sha(data)==obj["evidence"],"bundle")
    if originals:
        need(inputs()==(obj["inputs"],data),"public evidence")
    return json.loads(data)


if __name__=="__main__":
    need(sys.argv[1:]==["freeze"] and not (HERE/"Frozen.json").exists(),"already frozen")
    hashes,data=inputs()
    need(sha((HERE/"Plan.md").read_bytes())==PLAN,"plan")
    spec=blob(dict(when=time.time(),method=PLAN,inputs=hashes,projector=sha((HERE/"freeze.py").read_bytes()),
                   evidence=sha(data)))
    with (HERE/"evidence.json.gz").open("xb") as f:
        f.write(gzip.compress(data,mtime=0))
    with (HERE/"Frozen.json").open("xb") as f:
        f.write(spec)
    print("Frozen method",sha(spec))
