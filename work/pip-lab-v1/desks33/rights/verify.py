"""Rights desk replay. Local, offline, integer cents."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import re
import sys

HOME=Path(__file__).resolve().parent
LAB=HOME.parents[1]
LOCAL=("Plan.md","Registered.json","Owners.json","Cards.json","Review.md",
       "model.py","coverage/model.py","critic/check.py","critic/Review.md",
       "boundaries.py","Boundaries.json","Result.json","verify.py")
PRIOR=("world33/crowd/Review.md","world33/challenge/cash_terms/Review.md",
       "world33/costs/revenue/Review.md","world33/participation/Review.md",
       "world33/israel_business/Review.md","teams/creative_investing/rights/README.md")
PINS={"Plan.md":"f0ad68e0d54e1785fed5eb9d14a64bc83deaf44cf2e8b05df128545f4bf7c83e",
      "Cards.json":"2958bb2fdef3a63bb591a357b424b5a3b19c54027f2bd84d6f7f6d48e96c736f",
      "Result.json":"20420336be3365e29bac9b360433a69f6c16b6666c993c1d8a399fa802aca5c8",
      "critic/check.py":"a985c25a67efc5ca6a443a6620030093321d9c82967fe62748556470ce78d919",
      "coverage/model.py":"9f9c49071b755cf876c2413053ab5803f9d5da406a5b2471fddbf7a529c47ab2"}


def need(test):
    if not test:
        raise AssertionError("rights replay mismatch")


def doc(obj):
    return (json.dumps(obj,sort_keys=True,indent=2)+"\n").encode("ascii")


def file(name):
    return (HOME/name).read_bytes()


def hashes():
    return {n:sha256(file(n)).hexdigest() for n in LOCAL}


def load(name):
    return run_path(str(HOME/name))


def cards():
    labels=json.loads(file("Cards.json"))
    review=file("Review.md").decode("utf-8")
    need(len(labels)==len({r["id"] for r in labels})==3)
    need([r["type"] for r in labels]==["other","royalty","equity"])
    for r in labels:
        need(list(r)[0]=="id" and set(r)==set("id category name type cash_usd monthly_net_usd basis cash_note work downside test url".split()))
        need(re.fullmatch("[a-z]+(?:-[a-z]+)*",r["id"]) and len(r["name"])<=55)
        need(r["basis"]=="assumption" and r["cash_usd"] is r["monthly_net_usd"] is None)
        need(r["url"].startswith("https://") and r["url"] in review)
        for k,t in r.items():
            if k in ("cash_usd","monthly_net_usd"):
                continue
            need(type(t) is str and 0<len(t)<=220 and t.isprintable() and "<" not in t and ">" not in t)
    need(all("../../"+r in review for r in PRIOR))
    return [r["id"] for r in labels]


def proof():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and __debug__)
    local=hashes()
    need(all(local[n]==v for n,v in PINS.items()))
    need(json.loads(file("Registered.json"))["plan"]==local["Plan.md"])
    owners=json.loads(file("Owners.json"))
    need([o["id"] for o in owners]==["dataset","coverage","critic"])
    need(all(set(o)=={"id","file","task"} and o["file"] in local and o["task"] for o in owners))
    specialist=load("coverage/model.py")
    model=load("model.py")
    independent=load("critic/check.py")
    report=model["build"](specialist["cases"]())
    need(doc(report)==file("Result.json"))
    limits=load("boundaries.py")["check"](model,report)
    need(doc(limits)==file("Boundaries.json"))
    critic=independent["check_result"](json.loads(file("Result.json")))
    need(critic["rejected_mutations"]==52 and critic["additional_rejections"]==10)
    need(critic["annual_target_cases"]==critic["all_twelve_draws"]==critic["renewed_lots"]==0)
    need(critic["most_draws"]==3 and critic["checked_scaled_months"]==160)
    need(critic["verified_monthly_income"] is None and report["confirmed_monthly_surplus"] is None)
    need(report["real_purchases"]==report["real_distributions"]==0)
    return dict(scope="Private fictional scenarios, no live income or access verified",cards=cards(),
                local_sha256=local,prior_sha256={n:sha256((LAB/n).read_bytes()).hexdigest() for n in PRIOR},
                waterfall=specialist["test"](),independent=critic,
                additional_bounds=dict(lot_counts=limits["integer_lot_counts_checked"],
                 rejected=limits["rejected_cash_changes"],annual_gap_cents=limits["annual_surplus_shortfall"]))


def verify():
    saved=file("Receipt.json")
    need(json.loads(saved)["local_sha256"]==hashes())
    need(doc(proof())==saved)
    print("PASS  10 fictional paths, 30 accounts, 160 ledger months, 62 independent rejections. No verified income.")


if __name__=="__main__":
    verify()
