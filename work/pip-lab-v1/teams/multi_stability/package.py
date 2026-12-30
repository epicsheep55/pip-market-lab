"""Read-only verification for the PIP-230 research package, with one create-only release."""
from pathlib import Path
from fractions import Fraction
import json
import math
import re
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import challenge

REVIEW = "3efd5a4c2012bdd07efd298566edcbc8e509903bcb741e59655ddcf446d15c5a"
COMPARISON = "8a8d3013b6360e1512b268d9179d14558144616361446ad55fb4176f63e68955"


def package():
    review = challenge.check_pin(here/"independent/Release.json", REVIEW)
    assert challenge.digest(here/"Comparison.json") == COMPARISON
    result = challenge.regression()
    assert result == json.loads((here/"Comparison.json").read_bytes())
    assert review["tests"] == 1711 and result["disagreements"] == 0
    assert result["accepted_histories"] == 7428 and result["invalid_histories_per_rule"] == 419
    against = json.loads((here/"independent/Cliff.json").read_bytes())["cases"]
    lead = challenge.model(here)
    threshold = {}
    for key, value in (("exact_flat", 1.0), ("slight_rise", math.nextafter(1.0, math.inf))):
        asset = (1.0,)*12 + (value,)
        history = challenge.pack(asset, challenge.jump(6000), challenge.jump(6000))
        w = lead.weights(history)
        total = sum(w.values())
        assert against[key]["weights"] == w == challenge.direct(history)
        assert against[key]["cash"] == 40000 - total*4
        rate = Fraction(1000,total)
        assert str(rate) == against[key]["uniform_gain_needed_on_invested_portion_for_4000"]
        assert against[key]["hypothetical_20pct_loss_in_first_name_only"] == w["GLD"] * 4 // 5
        threshold[key] = {"allocated":4*total,"needed_pct":round(float(rate)*100,2)}
    assert threshold["exact_flat"] == {"allocated":11428,"needed_pct":35.00}
    assert threshold["slight_rise"] == {"allocated":31428,"needed_pct":12.73}
    linked = 0
    names = ["Plan.md","rule.py","Seal.json","Tests.md","challenge.py","Comparison.json",
             "package.py","independent/Release.json"]
    names += ["independent/"+k for k in review["files"]]
    for name in names:
        if name.endswith(".md"):
            path = here/name
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                assert (path.parent/link).resolve().is_file(), (path,link)
                linked += 1
    return {"task":"PIP-230","rule_name":lead.NAME,"operator_scoring":"separate",
            "market_data_used":False,"files":{f:challenge.digest(here/f) for f in names},
            "link_count":linked,"challenge":threshold}


if __name__ == "__main__":
    item = package()
    output = (json.dumps(item,sort_keys=True,indent=2)+"\n").encode("ascii")
    name = here/"Release.json"
    if sys.argv[1:] == ["save"]:
        with name.open("xb") as f:
            f.write(output)
    else:
        assert not sys.argv[1:]
    assert name.read_bytes() == output
    print(len(item["files"]),item["link_count"],challenge.digest(name))
