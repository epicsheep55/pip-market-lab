"""Read only the approved aggregate ticket report and link to released denominators."""
from pathlib import Path
import hashlib
import json
from fractions import Fraction as F
from support_a_check import EXTRA,more,freq
from ticket_math_a import ROWS

TICKET="15f8c0c90e18ff27770544ce6030b415a7be7f4a6dc7a2a718463e16eebd6710"


def run():
    raw=(Path(__file__).resolve().parent.parent/"architecture"/"ticket"/"ticket-a.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest()==TICKET
    v=json.loads(raw)
    assert v["source"]==EXTRA["route_review/support-a.json"]
    data=more("route_review/support-a.json")
    detail=more("route_review/detail-a.json")
    assert v["groups"]["all"]["outcome"]==freq(detail["counts"]["outcome"])
    aligned=data["groups"]["aligned"]
    assert v["groups"]["aligned"]["outcome"]==freq(aligned["route"]["all"])
    assert v["groups"]["aligned"]["matches"]=={f"{old}-{new}":n for n,old,new in ROWS}
    out={}
    for name,g in v["groups"].items():
        assert name in ("all","aligned")
        n=g["n"]
        flags=g["flags"]
        assert n==sum(g["matches"].values())==sum(g["outcome"].values())
        assert n==sum(g["desired"].values())
        costs=g["cost_pairs"]
        assert sum(costs.values())==flags["checked"]==g["outcome"]["cost"]
        assert costs["820000-820000"]==flags["cost_same"]
        assert all(count<=g["matches"][key] for key,count in costs.items())
        assert flags["size_matched"]==g["matches"]["820000-820000"]
        assert all(g["desired"][key.split("-")[1]]==value for key,value in g["matches"].items())
        assert g["fees"]=={"20000":sum(costs.values())}

        # Only counts in the signed report are available. The row-level
        # weighted fees cannot be recomputed from a histogram alone.
        keys=["40","60","61.29","80","100","150","200"]
        counts=[g["cases"][k]["cost_check"] for k in keys]
        in_align=(name=="aligned")
        assert counts==([6,6,6,4,3,3,3] if in_align else [39,36,36,29,21,18,6])
        assert counts[0]<=flags["no_network"]<=flags["checked"]
        assert flags["charge_alone"]<=flags["no_network"]
        assert flags["within_before"]==flags["checked"]
        assert costs["820000-820000"]==(3 if in_align else 5)
        # New charges cannot make an 820000-micro principal fit an 820000-
        # micro ceiling. No assumption about the numerical market fee is
        # needed beyond strict positivity.
        assert all(key=="820000-820000" for key in g["matches"]
                   if len(set(key.split("-")))==1)
        for key in keys:
            rec=g["cases"][key]
            assert rec["same_check"]==flags["cost_same"]<=rec["cost_check"]
            assert all(rec[str(rent)]==0 for rent in (0,767350,1521825))
            for rent in (0,767350,1521825):
                cap=820000-F(key)*(50000+rent)/1000
                assert cap<820000
        smaller=n-flags["size_matched"]
        out[name]=dict(reviews=n, smaller_required=smaller,
                       matched=flags["size_matched"],cost_cases=sum(costs.values()),
                       cost_stages=counts, fee_check_same_size=flags["cost_same"],
                       unchanged_after_positive_charge=0)
    assert out["all"]["reviews"]==v["total"]==3076
    assert out["aligned"]["reviews"]==data["groups"]["aligned"]["reviews"]==69
    return out


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
