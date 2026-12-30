"""Read-only replay of the fictional examples. No collection interface."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
MODULES=("controls/schedule","controls/closure","critic/challenge","critic/order","accounting")
SOURCES=("Protocol.md","Review.md","Owners.json","verify.py","../Review.md","../Result.json",
         "../../robustness/Review.md","../../opportunity/Review.md","../../dataset/Review.md")


def pack(record):
    return (json.dumps(record,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode()


def output():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    pins={n:sha256((HERE/n).read_bytes()).hexdigest() for n in SOURCES+tuple(x+".py" for x in MODULES)}
    assert pins["Protocol.md"]=="281ac7f9d9c6f324f4a55b1232d7e61abae8be82e54e243eca23ed114fd8990e"
    assert pins["../Result.json"]=="41d3942d5f5dee8116e27c774b77098f1b92bcead8237c484280ecd2dfd4a485"
    for doc in ("Review.md","Protocol.md"):
        for link in re.findall(r"\]\(([^)]+)\)",(HERE/doc).read_text(encoding="utf-8")):
            assert link in ("Freeze.json","Synthetic.json") or (HERE/link).is_file(),link
    owners=json.loads((HERE/"Owners.json").read_bytes())
    assert [x["id"] for x in owners]==["evidence50","controls","critic"] and all(x["file"] in pins for x in owners)
    study=json.loads((HERE/"../Result.json").read_bytes())
    assert study["market"]==[1,4] and study["fresh_sales"]==[0,100] and study["requested_bps"]=={"order":74,"build":75}
    schedule,closure,challenge,priority,rounds=(run_path(str(HERE/(name+".py")))["proof"]() for name in MODULES)
    assert [x["checks"] for x in (schedule,closure,challenge,priority)]==[166,36,17,4]
    assert schedule["blocks"]==["ABBA","BAAB","ABBA"]
    assert "".join(schedule["blocks"])==challenge["positions"]
    totals={k:Counter() for k in challenge["counts"]}
    breaches=[]
    for r in rounds:
        assert "".join(x["arm"] for x in r["positions"])==schedule["blocks"][r["round"]-1]
        for g in r["groups"]:
            assert sum(g["counts"].values())==g["assigned"]==len(g["decisions"])
            assert g["availability"]==([g["counts"]["success"],g["assigned"]] if g["assigned"] else None)
            assert g["amount"]%10_000==0
            key=g["arm"]+str(g["amount"]//10_000)
            totals[key].update(g["counts"])
            for case in g["decisions"]:
                if case["reason"]=="substitution":
                    breaches.append(case["position"])
                if case["status"]=="success":
                    assert case["gross_ratio"][1]==g["amount"] and case["gross_ratio"][0]>0
                else:
                    assert case["gross_ratio"] is None
    assert {k:dict(v) for k,v in totals.items()}==challenge["counts"] and breaches==[6]
    example=pack(dict(synthetic=True,observed_pairs=0,verified_trades=0,credit_added=0,live_authority=False,
                      comparisons_withheld=True,assignment_breaches=breaches,illustrative_rounds=rounds,
                      independent_counterexample=challenge,priority=priority,scheduling=schedule,limits=closure))
    freeze=pack(dict(files=pins,example_sha256=sha256(example).hexdigest(),scope="offline design only",
        collection_authorized=False,release_authorized=False,live_authority=False,
        registered_start=None,registered_cycle=None,ceiling_minutes=30,blocks=schedule["blocks"],
        methods={"A":{"name":"order","bps":74},"B":{"name":"build","bps":75}},
        max_opportunities=closure["maximum_opportunities"],max_leg_starts=closure["maximum_leg_starts"],
        assigned_ratio="timely usable pairs / all assigned in the same round, method and exact amount",
        market=study["market"],fresh_sales=study["fresh_sales"],verified_trades=0))
    return {"Synthetic.json":example,"Freeze.json":freeze}


if __name__=="__main__":
    for file,data in output().items():
        if (HERE/file).read_bytes()!=data:
            raise ValueError("File drift "+file)
        print(file,sha256(data).hexdigest())
    print("Three fictional rounds. Registration unset. 1/4, 0/100. No authority.")
