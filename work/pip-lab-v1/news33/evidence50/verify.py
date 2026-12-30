"""Read-only verification of the news chronology, the two scopes and their test controls."""
from hashlib import sha256
from pathlib import Path
import json
import runpy


HERE=Path(__file__).resolve().parent
CODE=("../Contract.md","Scope.md","ArchiveScope.md","HaltScope.md","Owners.json",
      "timeline.py","bundle.py","examples.py","controls/clock.py","controls/archive.py",
      "critic/challenge.py","critic/member.py","verify.py")


def wire(x):
    return (json.dumps(x,indent=2,sort_keys=True,allow_nan=False)+"\n").encode("utf-8")


def calculate():
    def load(path):
        return runpy.run_path(str(HERE/path))
    audit=load("timeline.py")["audit"]
    rules={name:sha256((HERE/name).read_bytes()).hexdigest() for name in CODE}
    if rules["../Contract.md"]!="5898ce17d7cc6182f4a4074c0b27c0ad85b4464c8182afe05dddd98874fa7f73":
        raise ValueError("news contract changed")
    tests={
        "lead":load("examples.py")["proof"](audit),
        "clock":load("controls/clock.py")["proof"](),
        "independent":load("critic/challenge.py")["proof"](audit),
        "item_membership":load("critic/member.py")["proof"](audit)
    }
    for name in ("independent","item_membership"):
        if tests[name]["checks"]!=tests[name]["passed"] or tests[name]["failures"]:
            raise ValueError(name+" independent check failed")
    bundle=load("bundle.py")
    pins=bundle["proof"]()
    filings=bundle["read"]("robustness/Events.json")
    halts=bundle["read"]("execution/Events.json")
    batch=filings+halts
    cutoff=max(e["seen_utc"] for e in batch)
    answer=audit(batch,cutoff)
    if len(answer)!=8 or answer!=audit([*reversed(batch),*batch],cutoff):
        raise ValueError("observation order or repeat changed membership")
    if audit(filings,"2026-12-30T16:05:05Z")!=answer[:6]:
        raise ValueError("changed earlier information")
    for row in answer:
        if row["state"]!="current" or row["time_basis"]!="date_only":
            raise ValueError("not a confirmed publication clock")
    return dict(source_hashes=rules,checks=tests,exception_receipts=pins,
                observation_scope="Two approved shared sources only, excluding ordinary issuer documents.",
                cutoff_utc=cutoff,observed=answer,authority=False)


def verify():
    raw=wire(calculate())
    if raw!=(HERE/"Result.json").read_bytes():
        raise ValueError("news result or controls changed")
    result=json.loads(raw)
    return dict(sha256=sha256(raw).hexdigest(),observed=len(result["observed"]),
                checks={k:v["checks"] for k,v in result["checks"].items()},
                archive_checks=result["exception_receipts"]["filing_input_checks"])


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
