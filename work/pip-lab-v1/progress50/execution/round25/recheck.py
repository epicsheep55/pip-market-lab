"""Repeat the foreground synthetic checks. No sample, app runtime or observed price reads."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
OWNERS = {
    "cash_cap":"public market and route identities",
    "stop_gap":"migration proof and coverage",
    "setup_cost":"watch-only ballots and vetoes",
    "exact_units":"principal and exact minimum lot",
    "quote_guard":"chronology and expiry",
    "fee_room":"threshold and impact by profile",
    "repeat_asset":"pool continuity, split balances and direction",
    "lot_floor":"labels and hop restrictions",
}


def run(path):
    p = ROOT/path
    return subprocess.check_output([sys.executable,"-B","-I","-S",str(p)],cwd=p.parent,
                                   text=True,encoding="utf-8",timeout=60)


def suite():
    records = {}
    for owner,scope in OWNERS.items():
        path = owner+"/test.py"
        records[owner] = dict(task=scope,tests=path,output=run(path).strip().splitlines())
    local = json.loads(run("test_integrated.py"))
    assert local["synthetic_checks"]==len(local["cases"])
    assert local["observations"]==local["approvals"]==local["forward_trades"]==0
    records["execution"] = dict(task="contract, parsing, integration and reproduction",
                                tests="test_integrated.py",evidence=local)
    critic = json.loads(run("critic/probe.py"))
    assert critic["passed"]==critic["total"]==sum(critic["groups"].values())
    assert not critic["issues"] and not critic["unseen"]
    records["critic"] = dict(task="independent adversarial challenge",tests="critic/probe.py",evidence=critic)
    code = {p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest()
            for p in sorted(ROOT.rglob("*.py"))}
    return dict(contributors=len(records),owners=records,sha256=code,
                observations=0,approvals=0,forward_trades=0)


if __name__=="__main__":
    assert sys.argv[1:] in ([],["--record"])
    facts = suite()
    raw = (json.dumps(facts,indent=2,sort_keys=True)+"\n").encode()
    archive = ROOT/"Team.json"
    if sys.argv[1:]:
        with archive.open("xb") as output:
            output.write(raw)
    if archive.exists():
        assert raw==archive.read_bytes(),"current results or source differ from recorded run"
    print(facts["contributors"],"contributors,",facts["owners"]["execution"]["evidence"]["synthetic_checks"],
          "integration cases,",facts["owners"]["critic"]["evidence"]["passed"],"independent cases")
