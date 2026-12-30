"""Reproduce the first reading and all fictional challenges without reading later cycles."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path

D=Path(__file__).resolve().parent


def module(name):
    return run_path(str(D/(name+".py")))


def audit():
    original=module("ruling")
    corrected=module("reviewed")
    opening=original["first"]()
    assert original["encode"](opening)==(D/"Opening.json").read_bytes()
    suites=("controls/order","controls/bounds","critic/collision","critic/rejects","critic/adverse")
    checks={name:module(name)["proof"]() for name in suites}
    adverse=module("controls/lost")["proof"]
    old=adverse()
    new=adverse(corrected["cases"])
    assert len(old["protection_gaps"])==8
    assert new["checks"]==40 and new["protection_gaps"]==[]
    assert checks["controls/order"]["first_cycle"]==opening["cycle"]
    assert checks["controls/bounds"]["feasible_tuples"]==219
    assert checks["critic/collision"]["same_first_projection"]
    assert checks["critic/rejects"]["possible_row_indices"]==[0,1,2]
    assert checks["critic/adverse"]["joined"]["preliminary"]==1
    assert checks["critic/adverse"]["joined"]["approved"]==0
    coverage=module("synthetic")["proof"]()
    owners=original["loads"]((D/"Owners.json").read_bytes())
    assert [x["id"] for x in owners]==["evidence50","controls","critic"]
    assert len({x["task"] for x in owners})==len({x["file"] for x in owners})==3
    assert all((D/x["file"]).is_file() for x in owners)
    local=[n+".py" for n in (*suites,"controls/lost","ruling","reviewed","interpret","synthetic","audit")]
    local+=["Owners.json","Opening.json"]
    receipt=dict(first_cycle=opening["cycle"],last_cycle=original["END"],
                 earlier_sources=original["PINS"],
                 files={n:sha256((D/n).read_bytes()).hexdigest() for n in local},
                 checks={n:a["checks"] for n,a in checks.items()},revised_checks=new["checks"],
                 preserved_failures=old["protection_gaps"],revised_failures=new["protection_gaps"],
                 fictional=coverage,market_checks=[1,4],fresh_sales=[0,100],
                 scope="Opening receipt, static projection, fixed prior criteria and synthetic challenges only.")
    return original["encode"](receipt)


if __name__=="__main__":
    if audit()!=(D/"Audit.json").read_bytes():
        raise ValueError("Earlier evidence changed")
    print("Opening cycle and synthetic tests verified.")
