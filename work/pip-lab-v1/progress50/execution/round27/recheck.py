"""Reproduce the synthetic evidence without reading any market records."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
OWNERS = {
    "cash_cap":"Strict, immutable evidence input",
    "lot_floor":"Public source and venue",
    "stop_gap":"Missing-price reasons",
    "quote_guard":"Externally reviewed times",
    "setup_cost":"Reference ballot and pre-Macro diagnosis",
    "exact_units":"Exact cost handoff binding",
    "repeat_asset":"Independent review matching and freshness",
    "fee_room":"Additional and embedded charges, reserved rent",
    "execution":"Integration, recovery and budget boundaries",
    "critic":"Independent negative cases and custody limitation",
}


def run():
    prior=HERE.parent/"round25"
    old=json.loads((prior/"Team.json").read_bytes())["sha256"]
    assert all(sha256((prior/path).read_bytes()).hexdigest()==digest for path,digest in old.items())
    evidence={}
    for owner,scope in OWNERS.items():
        path=HERE/"test_handoff.py" if owner=="execution" else HERE/owner/"test.py"
        result=subprocess.check_output([sys.executable,"-B","-I","-S",str(path)],
                                       cwd=path.parent,timeout=60,text=True,encoding="utf-8")
        value=json.loads(result) if owner in ("execution","critic") else result.strip().splitlines()
        evidence[owner]=dict(scope=scope,script=path.relative_to(HERE).as_posix(),result=value)
    reviewer=evidence["critic"]["result"]
    assert reviewer==json.loads((HERE/"critic/Counts.json").read_bytes())
    assert reviewer["passed"]==reviewer["total"] and not reviewer["failures"] and reviewer["unseen"]==0
    assert evidence["execution"]["result"]["observations"]==0
    files={p.relative_to(HERE).as_posix():sha256(p.read_bytes()).hexdigest() for p in HERE.rglob("*.py")}
    return dict(contributors=len(evidence),owners=evidence,sha256=files,observations=0,approvals=0,forward_trades=0)


if __name__=="__main__":
    assert sys.argv[1:] in ([],["--record"])
    result=run()
    data=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
    path=HERE/"Team.json"
    if sys.argv[1:]:
        with path.open("xb") as f:
            f.write(data)
    if path.exists():
        assert path.read_bytes()==data
    print(result["contributors"],"contributors")
    for owner in ("execution","critic"):
        print(owner,result["owners"][owner]["result"]["passed"],"synthetic expectations met")
