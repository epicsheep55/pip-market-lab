"""Reproduce only the fixed synthetic challenges. Never load a field result."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys


HERE=Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE/name).read_bytes())


def verify():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    before=set(sys.modules)
    pins=read("Agreement.json")["files"]
    for name,pin in pins.items():
        assert sha256((HERE/name).read_bytes()).hexdigest()==pin,name
    for page in HERE.rglob("*.md"):
        text=re.sub(r"```.*?```","",page.read_text(encoding="utf8"),flags=re.DOTALL)
        for link in re.findall(r"\]\(([^)]+)\)",text):
            assert (page.parent/link.split("#")[0]).exists(),(page,link)
    assert [r["id"] for r in read("Owners.json")]==["ideas","residual","critic"]
    assert all(r["task"] and r["file"] in pins for r in read("Owners.json"))
    def check(source,saved=None):
        output=run_path(str(HERE/source))["check"]()
        if saved:
            assert output==read(saved),saved
        return output
    primary=check("lead/check.py","lead/Checks.json")
    critic=check("critic/check.py","critic/Check.json")
    witness=check("residual/check.py","residual/Witness.json")
    extended=check("residual/supplement.py")
    assert critic["audit"]==extended["audit"]==pins["lead/audit.py"]
    assert primary["synthetic"] and primary["observed_cases"]==primary["market_credit"]==0
    assert primary["normal"]["sizing_reconciled"] and primary["normal"]["schedule_checked"]
    assert primary["no_launch_assigned"]==critic["results"]["refusal_assigned"]==1
    assert critic["results"]["probes"]["timeout"]==[1,0,True]
    assert critic["results"]["rejected_count"]==43
    assert len(witness["hidden_difference_and_original_raw"])==extended["ambiguous_histories"]==8
    assert extended["assigned"]==0 and extended["status"]=="held"
    assert all(primary["rejected"].values()) and len(primary["rejected"])==6
    assert not {"data","live","httpx","requests","solders"} & {s.split(".")[0] for s in set(sys.modules)-before}
    assert "core.voting_engine" not in set(sys.modules)-before
    return "43 contradictions rejected, 8 source ambiguities, 6 direct checks, no field data"


if __name__=="__main__":
    print("PASS",verify())
