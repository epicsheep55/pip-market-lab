"""Pin public report evidence before calculating the separate 62-cent bounds."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import io
import json
import time
import gzip

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
A = "outputs/Pip-Leap/"
B = "work/pip-lab-v1/teams/onchain/quotes/sources/"
KEYS = [A+k for k in ("Sizing/Both/Size.json","Sizing/Both/Size-kit.zip","Costs/Notes.md","Costs.json",
                        "Holding/Study.md","Paths/Plan.md","Desk/Reference-sizing.zip")]
KEYS += [B+k for k in ("Freeze.json","comparison-01.json")]


def require(b,msg):
    if not b:
        raise ValueError(msg)


def sha(data):
    return sha256(data).hexdigest()


def read(k):
    x = ROOT/k
    require(k in KEYS and x==x.resolve() and x.is_file() and x.stat().st_size<2_000_000,k)
    return x.read_bytes()


def extract():
    pins={k:sha(read(k)) for k in KEYS}
    data=read(A+"Sizing/Both/Size.json")
    fit=json.loads(data)["profiles"]
    with ZipFile(io.BytesIO(read(A+"Sizing/Both/Size-kit.zip"))) as z:
        require(z.read("Size.json")==data,"size publication")
        for i,b in enumerate((165,170)):
            raw=json.loads(z.read(f"reading-{b}.json"))
            require(raw["status"]=="ok" and raw["result"]["result"]==fit["rents"][i],"storage")
    quote=json.loads(read(B+"comparison-01.json"))
    terms=read(B+"Freeze.json")
    require(sha(terms)==quote["pin"] and len(quote["rows"])==1,"RAY quote release")
    q=quote["rows"][0]
    reduced={k:q[k] for k in ("asset","paired","lot","first","first_end","last","last_end",
                               "later_stated","same_labels","initial_stated")}
    reduced["principal"]=json.loads(terms)["terms"]["principal"]
    return dict(reports=pins,grid=fit,ray=reduced,original=json.loads(read(A+"Costs.json"))["cases"]["both_new"])


def encode(x):
    return (json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


if __name__=="__main__":
    data=encode(extract())
    info=dict(at=time.time(),spec=sha((HERE/"Plan.md").read_bytes()),code=sha((HERE/"evidence.py").read_bytes()),
              projection=sha(data))
    with (HERE/"evidence.gz").open("xb") as out:
        out.write(gzip.compress(data,mtime=0))
    with (HERE/"frozen.json").open("xb") as out:
        out.write(encode(info))
    print(sha(encode(info)))
