"""Run from the lab with Python 3.12 -B -I -S. No network or writes."""
from decimal import Decimal
from itertools import product
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path


BASE = Path(__file__).resolve().parent


def local(name):
    return run_path(str(BASE/name))


def deliverable(compare):
    # Synthetic catalog only. A real customer's file is neither requested nor opened.
    before = [("001",12,1200), ("1",12,1200), ("A-B",8,3000), ("AB",8,3000),
              ("D",1,100), ("D",1,90), ("Q",2,1000), ("U",3,500)]
    after = [("001",12,1300), ("1",12,1200), ("A-B",4,1500), ("D",1,100),
             ("N",1,500), ("Q",2,950), ("U",3,400), ("U",3,400)]
    expected = [("001","price_change",100), ("A-B","pack_review",None),
                ("AB","absent",None), ("D","duplicate",None), ("N","new",None),
                ("Q","price_change",-50), ("U","duplicate",None)]
    assert compare(before,after) == expected == compare(before[::-1],after[::-1])
    refusals = [(1,1,5), ("",1,4), ("A ",2,5), ("A",False,50), ("A",1,True),
                ("A",1,0), ("A",1,5.0), ("A",0,10), ("A\nB",1,2)]
    for line in refusals:
        try:
            compare([line], after)
        except ValueError:
            continue
        raise AssertionError("Malformed file should be held")
    return dict(synthetic_only=True, example=expected, invalid_lines_held=len(refusals))


def adverse(model):
    # A post-plan robustness bound. Even the optimistic upper bound grants
    # immediate full capacity regardless of hours, retention or refund risk.
    full = 11*8*(60_000-5400-50-1000) - 400 - 12*200
    assert full == 4709600 < 4800000
    try:
        local("initial/verify.py")["adverse"](local("initial/service.py")["model"])
    except ValueError as exc:
        assert str(exc) == "Unfunded refund liability"
    else:
        raise AssertionError("Earlier unfunded case no longer reproduced")
    tested = feasible = first_year_hit = withdrawals = 0
    highest = 0
    unpaid = []
    for starts,churn,lag,refund in product(range(9),range(3),(1,2),("none","once","each")):
        tested += 1
        try:
            path = model(starts=starts, churn=churn, lag=lag, reversal=refund)
        except ValueError as exc:
            if str(exc) != "Unfunded refund liability":
                raise
            unpaid.append([starts, churn, lag, refund, str(exc)])
            continue
        feasible += path["hold"] is None
        highest = max(highest, path["first_year_net_cents"])
        first_year_hit += path["first_year_target_met"]
        withdrawals += path["withdrawals_met"]
    assert unpaid == json.loads((BASE/"initial/Refusals.json").read_bytes())
    assert len(unpaid) == 6 and all(x[0]==1 and x[3]=="each" for x in unpaid)
    assert highest < full and first_year_hit == withdrawals == 0
    return dict(post_plan=True, synthetic_paths=tested, without_hold=feasible,
                unfunded_refund=len(unpaid), other_holds=tested-len(unpaid)-feasible,
                best_first_year_cents=highest, full_capacity_ignoring_hours_cents=full,
                first_year_successes=first_year_hit, withdrawals_successes=withdrawals)


def validate_cards(a,b):
    cards = json.loads((BASE/"Cards.json").read_bytes())
    names = ("id", "category", "name", "type", "cash_usd", "monthly_net_usd", "basis",
             "cash_note", "work", "downside", "test", "url")
    assert len(cards) == len({card["id"] for card in cards}) == 2
    for c in cards:
        assert tuple(c) == names and re.fullmatch(r"[a-z]+(?:-[a-z]+)*", c["id"])
        assert c["url"] is None and c["basis"]=="assumption" and c["type"]=="business"
        assert len(c["name"])<=55 and all(type(v) is str and v and v.isprintable()
                 and len(v)<=220 and "<" not in v and ">" not in v
                 for k,v in c.items() if k!="url")
        for key in ("cash_usd","monthly_net_usd"):
            assert re.fullmatch(r"[0-9]+\.[0-9]{2}",c[key])
    assert [Decimal(c["cash_usd"])*100 for c in cards]==[800,0]
    assert [Decimal(c["monthly_net_usd"])*100 for c in cards] == [
        a["cases"]["base"]["ledger"][5]["net_cents"], b["scenarios"]["base"]["m3"]]


def check():
    people = json.loads((BASE/"Owners.json").read_bytes())
    assert [p["id"] for p in people] == ["routing","barriers","critic"]
    assert all((BASE/p["file"]).is_file() for p in people)
    service = local("service.py")
    a, b = service["check"](), local("barriers/partnership.py")["check"]()
    validate_cards(a,b)
    checks = local("critic/check.py")["check"]()
    return dict(unit="USD cents, except fields explicitly named USD or described otherwise",
                basis="Assumption-only tests. No customer order or cash receipt in evidence.",
                service=a, partnership=b, product_test=deliverable(service["compare_catalog"]),
                extra_stress=adverse(service["model"]), independent=checks,
                plan_sha256=sha256((BASE/"Plan.md").read_bytes()).hexdigest())


if __name__ == "__main__":
    out = check()
    if json.loads(json.dumps(out)) != json.loads((BASE/"Result.json").read_bytes()):
        raise ValueError("Result changed")
    print(json.dumps(dict(service_year_cents=out["service"]["cases"]["base"]["first_year_net_cents"],
                          partnership_year_cents=out["partnership"]["scenarios"]["base"]["first_year"],
                          extra_stress=out["extra_stress"], confirmed_orders=0)))
