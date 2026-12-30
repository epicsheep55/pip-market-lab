"""Read-only independent verification. No adapter execution or transport."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
FILES=("coverage.py","Definition.md","examples.py","Owners.json","controls/identity.py","critic/check.py","verify.py")


def wire(value):
    return (json.dumps(value,ensure_ascii=True,sort_keys=True,allow_nan=False,indent=1)+"\n").encode("ascii")


def frozen():
    files={name:sha256((HERE/name).read_bytes()).hexdigest() for name in FILES}
    checks={name:run_path(str(HERE/path))["proof"]()["checks"] for name,path in (
        ("controls","controls/identity.py"),("critic","critic/check.py"),("evidence50","examples.py"))}
    return dict(contract=sha256((HERE.parent/"Contract.md").read_bytes()).hexdigest(),files=files,
                invented_checks=checks,independent_coverage_only=True)


def verify():
    pin=(HERE/"Frozen.json").read_bytes()
    if pin!=wire(frozen()):
        raise ValueError("independent definitions changed")
    coverage=run_path(str(HERE/"coverage.py"))
    answer=coverage["summarize"]()
    raw=wire(answer)
    if raw!=(HERE/"Result.json").read_bytes():
        raise ValueError("source bytes or coverage changed")
    return dict(definition_sha256=sha256(pin).hexdigest(),result_sha256=sha256(raw).hexdigest(),
                sources={k:v.get("files") for k,v in answer["source_files"].items()},
                inventory=answer["overall"]["listings"],dated_market=answer["overall"]["dated_market"],
                investable=answer["verified_investable"],evidence_credit=answer["credit_added"])


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,indent=2))
