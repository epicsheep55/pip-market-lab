"""Read-only replay of both methods and the two follow-up challenges."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def code(name):
    return run_path(str(HERE/name))


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    pins=read("Release.json")["files"]
    for name,pin in pins.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    owners=read("Owners.json")
    assert [e["id"] for e in owners]==["ideas","residual","critic"]
    assert all(e["task"] and e["file"] in pins for e in owners)
    for page in HERE.rglob("*.md"):
        if "first" in page.relative_to(HERE).parts:
            continue  # the preserved archive uses its original relative link base
        for link in re.findall(r"\]\(([^)]+)\)",page.read_text(encoding="utf8")):
            if not link.startswith("https://"):
                assert (page.parent/link.split("#")[0]).exists(),(page,link)
    assert (HERE/"first/Plan.md").read_bytes()==(HERE/"Plan.md").read_bytes()
    try:
        code("first/simulate.py")["data"]()
    except ValueError as exc:
        assert str(exc)=="Changed protocol"
    else:
        raise AssertionError("Lost the startup refusal")
    source=code("residual/check.py")["check"]()
    assert source["active_sessions"]==2637 and source["months"]==126
    flat=code("residual/witness.py")["witness"]()
    assert flat["artificial"]["settled_cash"]=="15992/2001"
    assert flat["minimum_25"]["fills"]==0
    assert flat["fixed_1_no_minimum"]["settled_cash"] is None
    assert code("critic/witness.py")["check"]()==read("critic/Witness.json")
    code("critic/correction.py")["check"]()
    other=code("critic/check.py")["check"]()
    assert other==read("critic/Check.json")
    api=code("simulate.py")
    core=api["run"]()
    agreement=code("compare.py")["compare"](core,other)
    assert agreement==read("Agreement.json")
    result=api["report"](core)
    assert result==read("Result.json")
    capture=io.StringIO()
    with redirect_stdout(capture):
        run_path(str(HERE/"simulate.py"),run_name="__main__")
    assert len(capture.getvalue().splitlines())==1
    assert json.loads(capture.getvalue())==result
    assert result["orders"]==0 and result["research_only"] is True
    assert result["checks"]["passes"] is False
    assert result["accounts"]["8"]["fractional"]["equal"]["buys"]==46
    assert result["accounts"]["8"]["standard"]["strategy"]["increases_below_minimum"]==504
    assert all(r["cash"]==8 and r["sales"]==r["buys"]==0 for r in core["cases"]
               if r["capital"]==8 and r["cost"]!="fractional")
    print("PASS one JSON report, 126 decisions, 36 cases, 3528 monthly comparisons, two follow-ups, zero orders")


if __name__=="__main__":
    verify()
