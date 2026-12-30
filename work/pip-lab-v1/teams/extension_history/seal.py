"""PIP-47. Read-only source pins and a write-once design and code seal."""
from datetime import UTC,datetime
from pathlib import Path
import hashlib
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
WORK=LAB.parent
HOLD=LAB/"teams"/"hold_extension"
LEGACY=LAB/"teams"/"legacy"
FRESH=LAB/"fresh2"
ORIGIN=WORK/"pip-leap"/"architecture"/"origins"
OUT=HERE/"results"
PINS={
    HERE/"Protocol.md":"f69b46e105651abf4aa499e2569072bc46a1fc636595450816b3a32ecbe6379a",
    HOLD/"code.json":"62431d25c51ff5c9e5cad4b6f4fa55073ef0b1a889ffd6b91f0fbf8af1795003",
    FRESH/"Protocol.json":"e9ddcbc69cd0a8af02986b067e57aa9521b57e959bd7cfb06538ed44522073ff",
    FRESH/"Archives.json":"b1d2d4f43a7b940d67ae5b959111a124f6b049199acd387e089683b0a54b7de1",
    FRESH/"Prepared.json":"bf6a813f3403816fa60239769d1aa15d241f4511b95a11e8949bd8540171063b",
    FRESH/"trial01"/"Receipt.json":"5e05950761adfe5edd7d507ded331594252187a35306e8d34b7203b6571f6db4",
    LAB/"teams"/"fresh_review"/"data"/"evidence.json":"76032b525931105d31c828c4b46748268a5c5b9ccb160c0f140429195fa9c3f5",
    LEGACY/"results"/"receipt.json":"1bfb3e73f0a3da9be047c3f19d763fb592a5d00576694519afe0d1163b04d298",
}
def check(ok,*facts):
    if not ok:raise ValueError(facts)

def digest(path):
    check(path.resolve()==path and path.is_file() and not path.is_symlink(),"file",path.name)
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def snap():
    return datetime.now(UTC).isoformat()

def canonical(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")

def verified(path,obj,create):
    check(path.parent==HERE and path.resolve()==path,"seal destination")
    if create:
        with path.open("xb") as f:f.write(canonical(dict(utc=snap(),sealed=obj)))
    check(read(path)["sealed"]==obj,"seal mismatch",path.name)
    return digest(path)

def source():
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"Use Python 3.12 -B")
    paths={}
    def pin(path,expected):
        check(digest(path)==expected,"changed data",path.name)
        paths[path.relative_to(WORK).as_posix()]=expected
    for path,h in PINS.items():pin(path,h)
    code=read(HOLD/"code.json")["sealed"]
    pin(HOLD/"plan.json",code["plan"])
    plan=read(HOLD/"plan.json")["sealed"]
    pin(HOLD/"Protocol.md",plan["design"])
    pin(HOLD/"freeze.py",plan["seal_code"])
    pin(HOLD/"score.py",code["score"])
    pin(HOLD/"test_extension.py",code["tests"])
    for name,h in read(FRESH/"Protocol.json")["design"]["files"].items():pin(FRESH/name,h)
    earlier=read(FRESH/"Prepared.json")
    archive=read(FRESH/"trial01"/"Receipt.json")
    check(archive["pin"]==earlier["pin"]==PINS[FRESH/"Protocol.json"] and archive["source"]==PINS[FRESH/"Prepared.json"]
          and earlier["archive"]==PINS[FRESH/"Archives.json"],"earlier chain")
    independent=read(LAB/"teams"/"fresh_review"/"data"/"evidence.json")
    check(independent["source_hashes"]["independent_binary"]==earlier["binary"] and
          independent["source_hashes"]["prepared_inputs"]==earlier["features"],"independent tape")
    pin(FRESH/"hours.bin",earlier["binary"])
    pin(FRESH/"available.jsonl",earlier["features"])
    pin(FRESH/"trial01"/"rule-10.json",next(v["hash"] for v in archive["workers"] if v["arm"]==10))
    earlier_design=read(LEGACY/"results"/"receipt.json")
    pin(LEGACY/"legacy.py",earlier_design["code"])
    for name,h in earlier_design["frozen"].items():
        if name.endswith(("Origins.md","Plan.md","manifest.json","History-coverage.csv")):pin(WORK/name,h)
    for name in ("sources.csv","outages.csv","coverage.csv","monthly.jsonl"):
        pin(LEGACY/"results"/name,earlier_design["outputs"][name])
    return dict(sha256_relative_to_work=paths,seal=digest(Path(__file__).resolve()),python="3.12")

def sealed(stage="check"):
    check(stage in ("design","code","check"),"seal mode")
    d=verified(HERE/"Design.json",source(),stage=="design")
    if stage=="design":return d
    code=dict(design=d,code={name:digest(HERE/name) for name in ("markets.py","replay.py","test_windows.py","panels.py")})
    return verified(HERE/"Code.json",code,stage=="code")

if __name__=="__main__":
    print(sealed(*sys.argv[1:]))
