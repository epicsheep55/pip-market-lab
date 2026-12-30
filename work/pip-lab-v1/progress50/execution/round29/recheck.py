"""PIP-338 offline reproduction with local static sources and synthetic cases only."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
OWNERS={
    "cash_cap":"Isolate reviewed numeric source helpers",
    "exact_units":"Independent signed percentage interpretation",
    "fee_room":"Exact decimal decoding and rounding controls",
    "lot_floor":"Static failure ordering",
    "repeat_asset":"Pool, detour and quantity checks",
    "quote_guard":"Alternate route conditions",
    "stop_gap":"Skipped sale versus unknown stage",
    "setup_cost":"Downstream risk and veto checks",
    "execution":"Combined impact, route and risk comparisons",
    "critic":"Independent diagnostic challenge",
}


def collect():
    results={}
    for owner,task in OWNERS.items():
        script=HERE/"test.py" if owner=="execution" else HERE/owner/"test.py"
        answer=subprocess.check_output([sys.executable,"-B","-I","-S",str(script)],
            cwd=script.parent,timeout=60,text=True,encoding="utf-8")
        summary=json.loads(answer) if owner in ("execution","critic") else answer.strip().splitlines()
        results[owner]=dict(task=task,script=script.relative_to(HERE).as_posix(),result=summary)
    local=results["execution"]["result"]
    critic=results["critic"]["result"]
    assert local["checked"]==sum(local["outcomes"].values())==192
    assert critic==json.loads((HERE/"critic/Counts.json").read_bytes())
    assert not critic["failures"] and critic["total"]==critic["passed"]==sum(critic["groups"].values())
    assert not local["observations"] and not critic["observations"] and not local["forward_trades"]
    code={p.relative_to(HERE).as_posix():sha256(p.read_bytes()).hexdigest() for p in HERE.rglob("*.py")}
    return dict(contributors=len(results),owners=results,sha256=code,observations=0,
                approvals=0,forward_trades=0)


if __name__=="__main__":
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in ([],["--record"]):
        raise SystemExit("Use Python 3.12 with assertions enabled.")
    result=collect()
    raw=(json.dumps(result,sort_keys=True,indent=2)+"\n").encode()
    path=HERE/"Team.json"
    if sys.argv[1:]:
        with path.open("xb") as output:
            output.write(raw)
    assert raw==path.read_bytes(),"code or evidence differs from recorded run"
    print(result["contributors"],"contributors")
    print(result["owners"]["execution"]["result"]["checked"],"combined synthetic comparisons")
    print(result["owners"]["critic"]["result"]["passed"],"independent synthetic checks")
    print("No market observations or approvals")
