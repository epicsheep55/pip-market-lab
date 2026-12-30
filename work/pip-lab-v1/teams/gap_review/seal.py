"""PIP-51 source identity and immutable local precommit."""
from pathlib import Path
from datetime import datetime,UTC
import csv
import hashlib
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
WORK=LAB.parent
A=LAB/"fresh2"
B=LAB/"teams"/"legacy"/"results"
OLD=LAB/"teams"/"fresh_review"/"data"/"prepared"
H=LAB/"teams"/"extension_history"/"results"
OUT=HERE/"results"
ROOT_PINS={
    HERE/"Protocol.md":"66a9d725fb1b23c584eaf9b18bb76b525b6368ca9f92a4096705527fedaa13f3",
    A/"Archives.json":"b1d2d4f43a7b940d67ae5b959111a124f6b049199acd387e089683b0a54b7de1",
    A/"Protocol.json":"e9ddcbc69cd0a8af02986b067e57aa9521b57e959bd7cfb06538ed44522073ff",
    OLD/"receipt.json":"59f49f2d511ae1a164eeec5435d5fc88804b5ceedbe206c986d46ebe809b491e",
    B/"receipt.json":"1bfb3e73f0a3da9be047c3f19d763fb592a5d00576694519afe0d1163b04d298",
    H/"Receipt.json":"185ec6266b995da4db04cdbf397831c7c925772f03ae6421a9c203fffead6355",
}

def check(test,*what):
    if not test:raise ValueError(what)

def digest(p):
    check(p==p.resolve() and p.is_file() and not p.is_symlink(),"unsafe path",p.name)
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def read(p):return json.loads(p.read_bytes())

def rows(p):
    with p.open("r",encoding="ascii",newline="") as f:
        yield from csv.DictReader(f)

def stamp():return datetime.now(UTC).isoformat()

def canon(obj):return (json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")

def lock(path,obj,create):
    if create:
        with path.open("xb") as f:f.write(canon({"utc":stamp(),"sealed":obj}))
    check(canon(read(path)["sealed"])==canon(obj),"seal",path.name)
    return digest(path)


def inputs():
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"Python 3.12 -B required")
    pins=ROOT_PINS.copy()
    for p,h in pins.items():check(digest(p)==h,p.name)
    for name in ("Read-note.md","Study.md"):pins[A/name]=read(A/"Protocol.json")["design"]["files"][name]
    for name in ("inventory.csv","omitted_records.csv","unavailable.csv"):
        pins[OLD/name]=read(OLD/"receipt.json")["outputs"][name]
    for name in ("sources.csv","outages.csv"):pins[B/name]=read(B/"receipt.json")["outputs"][name]
    for name in ("cases","gaps","trades","passive"):pins[H/(name+".csv")]=read(H/"Receipt.json")["sealed"]["files"][name]["sha256"]
    pins[HERE/"seal.py"]=digest(HERE/"seal.py")
    for p,h in pins.items():check(digest(p)==h,p.name)
    return {p.relative_to(WORK).as_posix():h for p,h in pins.items()}


def verify(stage="verify"):
    check(stage in ("design","code","verify"),"seal step")
    d=lock(HERE/"Design.json",dict(sha256=inputs()),stage=="design")
    if stage=="design":return d
    local={n:digest(HERE/n) for n in ("hours.py","impact.py","run.py","test_clocks.py")}
    return lock(HERE/"Code.json",dict(design=d,code=local),stage=="code")

if __name__=="__main__":print(verify(*sys.argv[1:]))
