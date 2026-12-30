"""Reproduce the offline review against the exact inspected allocation revision."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
FILES=("independent.py","graphs.py","controls/observed.py","critic/check.py",
       "Owners.json","Review.md","verify.py","AllocationAudit.txt")
PINS={
    "controls/observed.py":"1e645a7eceaae50bfbf39f4fdc1071f03e1b9ed187a872911c9f726ec40b410d",
    "critic/check.py":"206053317b26de983024bcd6b4d6de0a01cd36df654cbe2000d283dc655f4d0a",
    "AllocationAudit.txt":"d2d62f33e7cf57c0fefaa1fa86dff97ac573dc01d9067a7668674f7bc80562d3"}


def verify():
    if not __debug__:
        raise ValueError("Enable assertions")
    files={f:sha256((HERE/f).read_bytes()).hexdigest() for f in FILES}
    assert all(files[n]==v for n,v in PINS.items())
    assert [x["id"] for x in json.loads((HERE/"Owners.json").read_bytes())]==["evidence50","controls","critic"]
    for link in re.findall(r"\]\(([^)]+)\)",(HERE/"Review.md").read_text(encoding="utf-8")):
        assert link=="Result.json" or (HERE/link).is_file(),link
    def load(name):
        return run_path(str(HERE/name))
    independent=load("independent.py")
    result=independent["proof"]()
    graphs=load("graphs.py")["proof"](independent)
    exposure=load("controls/observed.py")["proof"]()
    counter=load("critic/check.py")["proof"]()
    assert exposure["checks"]==70 and counter["checks"]==4
    assert exposure["intact"]["final_net"]==2 and exposure["interrupted"]["final_net"] is None
    assert graphs["all_three_screen_four_choice_graphs"]==4096 and result["exhaustive_decisions"]==2048
    assert result["example"]["greedy"]["additional"]==counter["examples"]["greedy_first"]["greedy_gain"]==1
    assert result["example"]["greedy"]["upper"]==counter["examples"]["greedy_first"]["frozen_matching"]==2
    assert result["example"]["later_baseline"]["additional"]==counter["examples"]["appears_later"]["gain"]==0
    assert result["example"]["interrupted"]["verdict"]=="withheld"
    packet=dict(files=files,source=independent["PINS"],scope="Fictional discovery examples only",
                lead=result,graphs=graphs,controls=exposure,critic=counter,observations=0,
                new_requests=0,credit_added=0,market=[1,4],fresh_sales=[0,100],live_authority=False)
    return (json.dumps(packet,sort_keys=True,ensure_ascii=False,indent=2)+"\n").encode("utf-8")


if __name__=="__main__":
    record=verify()
    if record!=(HERE/"Result.json").read_bytes():
        raise ValueError("Review changed")
    print("Discovery-only cases and ceiling verified",sha256(record).hexdigest())
