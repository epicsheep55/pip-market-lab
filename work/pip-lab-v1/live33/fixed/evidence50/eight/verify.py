"""Read-only test of a proposed study, using synthetic dispositions without prices."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[3]
WORK=("controls/profile","controls/enrollment","critic/challenge","critic/coverage","critic/grid")


def require(ok,item):
    if not ok:
        raise ValueError(item)


def digest(path):
    require(path.resolve().is_relative_to(LAB) and path.is_file() and not path.is_symlink(),path)
    return sha256(path.read_bytes()).hexdigest()


def pack(value):
    return (json.dumps(value,sort_keys=True,ensure_ascii=False,indent=2)+"\n").encode()


def check():
    if not __debug__:
        raise RuntimeError("Assertions required")
    study=json.loads((HERE/"Study.json").read_bytes())
    for name,pin in study["sources"].items():
        require(digest(LAB/name)==pin,name)
    for link in re.findall(r"\]\(([^)]+)\)",(HERE/"Review.md").read_text(encoding="utf-8")):
        if link!="Result.json":
            digest(HERE/link)
    require(study["state"]=="unregistered" and study["start_utc"] is None
            and study["settlement_cutoff_utc"] is None and study["starting_cycle"] is None,
            "This is only a registration design")
    require(not study["collection_authorized"] and not study["live_authority"]
            and study["credit_added"]==0,"Authority")
    s=study["opening"]
    require(s["mode"]=="BALANCE" and s["initial_equity_micro_usd"]==s["initial_cash_micro_usd"]==8_000_000
            and s["preliminary_targets_cents"]==[40,60,80],"Opening")
    require([s[k] for k in ("max_consecutive_screen_positions","max_minutes","first_unique_originals_per_tier",
            "maximum_originals")]==[12,30,3,9],"Window")
    require(s["independent_shadow_openings"] and not any(s[k] for k in
        ("allow_reference_data","allow_repeat_mint","allow_substitution","continue_as_single_account")),"Separation")
    original=json.loads((HERE.parent/"Result.json").read_bytes())
    require(original["market"]==study["prior_market"]==[1,4] and original["fresh_sales"]
            ==study["prior_fresh_sales"]==[0,100],"Roadmap")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    require([x["id"] for x in owners]==["evidence50","controls","critic"],"Owners")
    files=["Study.json","Review.md","Owners.json","verify.py","adjudicate.py"]+[x+".py" for x in WORK]
    require(len({x["file"] for x in owners})==3 and all(x["file"] in files for x in owners),"Assignments")
    results={name:run_path(str(HERE/(name+".py")))["proof"]() for name in WORK}
    require([x["checks"] for x in results.values()]==[21,15,10,6,40],"Independent checks")
    cases=run_path(str(HERE/"critic/grid.py"))["cases"]()
    results["lead"]=run_path(str(HERE/"adjudicate.py"))["proof"](cases)
    answer=pack(dict(unregistered=True,synthetic_only=True,proofs=results,observations=0,
        market=[1,4],fresh_sales=[0,100],credit_added=0,verified_trades=0,live_authority=False))
    return {"Result.json":answer,"Freeze.json":pack(dict(files={name:digest(HERE/name) for name in files},
            result=sha256(answer).hexdigest(),scope="Design only. No start, collection or release."))}


if __name__=="__main__":
    for name,data in check().items():
        require((HERE/name).read_bytes()==data,name)
        print(name,sha256(data).hexdigest())
    print("Independent admission grid and 820 outcome sequences checked. Zero observations or credit.")
