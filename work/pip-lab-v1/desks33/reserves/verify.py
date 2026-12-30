"""Read-only replay of the reserve ledger, FX cases, guard decisions and dashboard."""
from hashlib import sha256
from pathlib import Path
import json
import re
import runpy

ROOT = Path(__file__).resolve().parent
PINS = {"USD.json":"b729914805b79e61a694dcfe84d55e704a6b12b71140692db8c60f4c7eef5b9f",
        "ILS.json":"ce5220be225fcca768ca68a43fc4321ce82085624f8ccd3fe9bd979820e97ee4",
        "Buffer.json":"577e9fea3f9ebf7d1de61ba8283f42bfaf993ccd4e4372170c368036a34fd61c",
        "../../news33/costs/Events.json":"35d2978d03594ebee204a28385743247dfbbc048ea169c488f91a766a829d9ec"}


def read(name):
    raw=(ROOT/name).read_bytes()
    if name in PINS:
        assert sha256(raw).hexdigest()==PINS[name]
    return json.loads(raw)


def same(a,b):
    assert json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)


def check_cards(cards):
    assert len(cards)==len({c["id"] for c in cards})==3
    assert [c["id"] for c in cards]==["reserve-small-cash","reserve-usd-ladder","reserve-ils-ladder"]
    assert [(c["cash_usd"],c["monthly_net_usd"]) for c in cards]==[
        ("8.00","0.00"),("40000.00","19.90"),("40000.00",None)]
    for card in cards:
        assert list(card) == "id category name type cash_usd monthly_net_usd basis cash_note work downside test url".split()
        assert card["type"]=="cash" and card["basis"]=="assumption" and card["url"] is None
        assert re.fullmatch("[a-z]+(?:-[a-z]+)*",card["id"])
        assert len(card["name"])<=55
        for field,value in card.items():
            if value is None:
                assert field in {"monthly_net_usd","url"}
                continue
            assert type(value) is str and value.isprintable() and 0<len(value)<=220
            assert "<" not in value and ">" not in value
            if field.endswith("_usd"):
                assert re.fullmatch(r"\d+\.\d\d",value)
    assert "Month 1" in cards[1]["cash_note"] and "$896.70" in cards[1]["cash_note"]


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    model=runpy.run_path(str(ROOT/"model.py"))
    guard=runpy.run_path(str(ROOT/"guard.py"))
    currency=runpy.run_path(str(ROOT/"months/verify.py"))
    reference=runpy.run_path(str(ROOT/"critic/verify.py"))["verify"]()
    usd=read("USD.json")
    same(model["ledger"](),usd)
    cases=usd["cases"]
    same(guard["check"](cases),read("Buffer.json"))
    local=currency["verify"]()
    same(local,read("ILS.json"))
    assert len(cases)==16 and reference["cases"]==16 and reference["covered_months"]==0
    for key,entry in cases.items():
        summary=entry["summary"]
        assert not summary["payments_met"]
        assert summary["opening_core"]+summary["opening_growth"]==summary["initial"]
        assert summary["closing_core_book"]+summary["paid"]==summary["opening_core"]+summary["net_including_paid"]
        assert summary["unwithdrawn_total"]-summary["unwithdrawn_growth_wiped"]==summary["opening_growth"]
        if key.startswith("8-"):
            assert summary["opening_lock"]==summary["paid"]==summary["fees"]==0
            assert summary["unwithdrawn_total"]==800
        for row in entry["rows"]:
            assert not (row["paid"] and row["core"]<summary["opening_core"])
            assert row["cash"]>=summary["liquid_floor"] and row["placed"]%10000==0
            assert row["cash"]+row["outstanding"]==row["core"]
            assert row["month"]==0 or row["principal_received"]>0 or row["placed"]==0
    base=cases["40000-80-base-payout"]
    amounts=[r["paid"] for r in base["rows"][1:]]
    assert amounts==[1990,5380]+[8170]*7+[8370]*3
    assert 12*400_000-sum(amounts)==4_710_330
    assert cases["40000-80-base-compound"]["summary"]["net_including_paid"]==90_930
    assert cases["40000-100-base-compound"]["summary"]["net_including_paid"]==117_570
    assert model["simulate"](3008,80)["summary"]["opening_lock"]==0
    assert model["simulate"](3009,80)["summary"]["opening_lock"]==210_000
    assert local["cases"]["40000-80"]["exits"]["3.60"]["gain_usd"]==63_916
    for x in local["cases"].values():
        assert all(y["funded_months"]<=1 for y in x["exits"].values())
    first=runpy.run_path(str(ROOT/"months/first/verify.py"))["schedule"](60_000,80)
    corrected=currency["schedule"](60_000,80)
    assert 0<sum(x>0 for x in first["opening_ils"])<3 and corrected["placed"]==0
    check_cards(read("Cards.json"))
    owners=read("Owners.json")
    assert [x["id"] for x in owners]==["opportunity","months","critic"]
    assert all((ROOT/x["file"]).is_file() for x in owners)
    review=(ROOT/"Review.md").read_text(encoding="utf-8")
    policy=read("../../news33/costs/Events.json")
    assert {x["id"] for x in policy}=={"us-fed-funds-20261209","il-boi-policy-20261123"}
    assert all(x["url"] in review and x["category"]=="macro" for x in policy)
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)",review):
        assert target.startswith("https://") or (ROOT/target).is_file(),target
    return {"cards":3,"usd_cases":len(cases),"ils_cases":len(local["cases"]),
            "fully_funded_years":0,"verified_products":0,"independent":reference}


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
