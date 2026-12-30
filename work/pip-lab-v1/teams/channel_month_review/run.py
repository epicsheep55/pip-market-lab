"""Freeze PIP-116 independent checks, or score two explicitly supplied verified inputs."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys
import time

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
ROOT=LAB.parents[1]
PLANS={"channel_months/Plan.md":"59dd546b00b1a242fa376770f21434a0c8826b7f56a248e8280f2b4dafb17c9a",
       "channel_trial/Plan.md":"86f06c49e2f61f8dbb19050d3bdfcbd97158298e25ddf53cac31d6723d0873eb"}
CODE=("months.py","test.py","run.py")
STARTS="9ecf6b8f5cfe76c150f7ee15df91ec43e039626758f3e7d70b655d08a0d7698d"


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return sha256(data).hexdigest()


def pin(s):
    require(type(s) is str and re.fullmatch("[a-f0-9]{64}",s),"expected lowercase SHA-256")


def read(path,h=None):
    require(path.is_relative_to(LAB) and ".." not in path.parts and not path.is_symlink() and
            path.resolve()==path and path.is_file() and 0<path.stat().st_size<=35_000_000,"invalid lab file")
    data=path.read_bytes()
    if h is not None:
        pin(h)
        require(sha(data)==h,"digest changed "+path.name)
    return data


def exact(data):
    def distinct(items):
        result=dict(items)
        require(len(items)==len(result),"duplicate key")
        return result
    def invalid(_):
        raise ValueError("integer-ledger files required")
    return json.loads(data,object_pairs_hook=distinct,parse_constant=invalid,parse_float=invalid)


def encoded(obj):
    return (json.dumps(obj,separators=(",",":"),ensure_ascii=True,allow_nan=False)+"\n").encode("ascii")


def save(name,data):
    p=HERE/name
    require(p.parent==HERE and p.resolve()==p and not p.is_symlink(),"output location")
    if not p.exists():
        with p.open("xb") as file:
            file.write(data)
    require(read(p)==data,"conflicting receipt "+name)
    return sha(data)


def methods():
    for key,digest in PLANS.items():
        read(LAB/key,digest)
    return {f:sha(read(HERE/f)) for f in CODE}


def synthetic():
    result=run_path(str(HERE/"test.py"))["suite"]()
    require(result["synthetic_only"] is True and result["starts_sha256"]==STARTS,"synthetic controls")
    return encoded(result)


def freeze():
    files=methods()
    proof=save("Synthetic.json",synthetic())
    sealed=HERE/"Seal.json"
    stamp=exact(read(sealed))["at_ns"] if sealed.exists() else time.time_ns()
    require(isinstance(stamp,int) and stamp>0 and files==methods(),"source change")
    lock=dict(study="PIP-116",at_ns=stamp,plans=PLANS,files=files,synthetic=proof,starts_sha256=STARTS)
    print("Synthetic.json",proof)
    print("Seal.json",save("Seal.json",encoded(lock)))
    print("starts_sha256",STARTS)


def authenticate(h):
    pin(h)
    raw=read(HERE/"Seal.json",h)
    stamp=exact(raw)["at_ns"]
    check=read(HERE/"Synthetic.json")
    required=dict(study="PIP-116",at_ns=stamp,plans=PLANS,files=methods(),synthetic=sha(check),starts_sha256=STARTS)
    require(type(stamp) is int and 0<stamp<=time.time_ns() and encoded(required)==raw,"method change")
    return check


def input_path(arg):
    require(not arg.startswith(("//","\\\\")),"no remote path")
    path=Path(arg)
    if not path.is_absolute():
        path=(ROOT if path.parts[:2]==("work","pip-lab-v1") else LAB)/path
    require(path.is_relative_to(LAB) and ".." not in path.parts and path.suffix==".json" and
            not path.is_relative_to(HERE) and path.relative_to(LAB).parts[0] in ("channel_trial","teams"),
            "expected an explicitly named PIP-115 JSON")
    return path


def score(seal,a,first,b,second):
    for h in (seal,first,second):
        pin(h)
    left,right=input_path(a),input_path(b)
    require(left!=right,"two independently supplied paths required")
    require(authenticate(seal)==synthetic(),"synthetic rerun")
    raw_a,raw_b=read(left,first),read(right,second)
    require(not left.samefile(right),"same source file")
    method=run_path(str(HERE/"months.py"))
    result=method["comparison"](exact(raw_a),exact(raw_b))
    require(result["starts_sha256"]==STARTS,"stream change")
    authenticate(seal)
    require(read(left,first)==raw_a and read(right,second)==raw_b,"inputs changed")
    digest=save("Comparison.json",encoded(result))
    idle={k:{policy:case[policy+"_count"].count(0) for policy in ("channel","hold")}
          for k,case in result["cases"].items()}
    receipt=dict(seal=seal,inputs={p.relative_to(LAB).as_posix():h for p,h in ((left,first),(right,second))},
                 equal_paths=120,full_no_omission_paths=10,comparison=digest,zero_sale_months=idle)
    print("Comparison.json",digest)
    print("Receipt.json",save("Receipt.json",encoded(receipt)))


if __name__=="__main__":
    try:
        require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
                sys.dont_write_bytecode and __debug__,"Python 3.12 -I -B -S required")
        args=sys.argv[1:]
        if args==["freeze"]:
            freeze()
        else:
            require(len(args)==6 and args[0]=="score","use freeze or score SEAL_SHA A_PATH A_SHA B_PATH B_SHA")
            score(*args[1:])
    except (ValueError,TypeError,RuntimeError,IndexError,KeyError,OSError,OverflowError,AssertionError) as err:
        raise SystemExit("FAILED: "+str(err))

