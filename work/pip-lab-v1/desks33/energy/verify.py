"""Offline only. Reproduce whole ledgers, missing receipts and both adjacent thresholds."""
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
PINS = {
    "Owner.json":"f069f30a202ce3a0624dc582368096a3ce52e2c949593f25affe01ebace63a8d",
    "Lease.json":"8bbfa22884e107849315f75d589221771caa98acb8f48fe094cb9c76a1e22bbf",
    "Thresholds.json":"58bf7d1120681afd0055fadc7574d7a69553da2e1f917c56ee5e7c069b3f8651",
    "Cards.json":"cdf84b89a6944e4c502a8eee2ab131f13c6eca39ba587d49f75c921bc31fc41a"}


def read(name):
    raw=(HERE/name).read_bytes()
    if name in PINS:
        assert sha256(raw).hexdigest()==PINS[name],name
    return json.loads(raw)


def equal(actual,expected):
    assert json.dumps(actual,sort_keys=True,allow_nan=False)==json.dumps(expected,sort_keys=True,allow_nan=False)


def schema(cards):
    assert len(cards)==len({c["id"] for c in cards})==2
    fields="id category name type cash_usd monthly_net_usd basis cash_note work downside test url".split()
    for c in cards:
        assert list(c)==fields and re.fullmatch("[a-z]+(?:-[a-z]+)*",c["id"])
        assert c["type"] in ("other","business") and c["basis"]=="assumption"
        assert c["url"] is c["monthly_net_usd"] is c["cash_usd"] is None
        assert len(c["name"])<=55 and "$8" in c["cash_note"]
        for k,v in c.items():
            if k not in ("url","cash_usd","monthly_net_usd"):
                assert type(v) is str and v.isprintable() and 0<len(v)<=220
                assert "<" not in v and ">" not in v


def conservation(case):
    entry=case["entry"]
    rows=case["rows"]
    totals=case["totals"]
    assert len(rows)==120 and case["status"]=="illustration"
    cash=entry["local_reserve_ils"]
    idle=entry["idle_usd"]
    debt=5_400_000-entry["equity_ils"]
    expected_cash=-5_400_000
    bill_sum=0
    for month,r in enumerate(rows,1):
        assert r["month"]==month and r["used_hundredths"]+r["export_hundredths"]==r["kwh"]*100
        assert r["interest"]==debt//200 and r["principal"]==min(debt,45_000)
        debt -= r["principal"]
        if month<=2:
            assert r["received"]==0
        else:
            assert r["received"]==rows[month-3]["invoiced"]-(totals["defaulted"] if month==9 else 0)
        net=r["received"]-r["upkeep"]-r["repair"]-r["interest"]
        expected_cash+=net
        bill_sum+=r["saved"]
        cash+=net-r["principal"]
        need=max(0,-cash)
        topup=r["topup_usd"]
        assert r["topup_ils"]==topup*3582//1000>=need
        if topup:
            assert (topup-1)*3582//1000<need
        cash+=r["topup_ils"]
        idle-=topup
        assert debt==r["debt"] and idle==r["idle_usd"]>=0 and cash==r["local_ils"]>=0
        assert r["cumulative_cash"]==expected_cash and r["cumulative_benefit"]==expected_cash+bill_sum
        assert cash==expected_cash+debt+entry["setup_usd"]*3582//1000+sum(x["topup_ils"] for x in rows[:month])
    assert debt==0 and totals["pending"]==sum(r["invoiced"] for r in rows[-2:])
    assert totals["received"]+totals["pending"]+totals["defaulted"]==totals["invoiced"]
    assert totals["yr1_target_months"]==totals["yr1_spendable_after_capital_months"]==0
    for fx, exit in totals["exits"].items():
        rate=int(fx.replace(".",""))
        sale=exit["required_sale_ils"]
        assert idle+cash*995//(10*rate)==exit["end_usd"]<entry["start_usd"]
        assert idle+(cash+sale)*995//(10*rate)>=entry["start_usd"]
        assert idle+(cash+sale-1)*995//(10*rate)<entry["start_usd"]


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    model=runpy.run_path(str(HERE/"model.py"))
    data=read("Owner.json")
    equal(model["ledger"](),data)
    assert len(data["cases"])==16
    for case in data["cases"].values():
        conservation(case)
    for key,s in data["small"].items():
        assert s["status"]=="blocked_before_fx" and s["cash_usd"]==800 and not s["rows"]
        assert s["entry"]["equity_shortfall_usd"]=={"cash":1_506_738,"loan":752_969}[key]
    base=[data["cases"][k+"-base"]["totals"] for k in ("30-cash","30-loan","75-cash","75-loan")]
    assert [x["exits"]["3.60"]["cash_change_usd"] for x in base]==[-639619,-745941,-1392627,-1502552]
    assert [x["benefit_recovery"]["through_end"] for x in base]==[104,113,80,86]
    assert [x["export_threshold_agorot"] for x in base]==[54,57,150,160]
    assert all(t["cash_recovery"]["first"] is None for t in base)
    assert base[3]["first_topup"]==38 and base[3]["topup_usd"]==360895
    sensitivity=runpy.run_path(str(HERE/"thresholds.py"))["verify"](model,data)
    equal(sensitivity,read("Thresholds.json"))
    assert sensitivity["highest_funded"]["self_use_percent"]==33
    assert sensitivity["first_short"]["minimum_local_balance"]==-24882
    assert sensitivity["baseline"]["additional_opening_usd"]==360892
    assert sensitivity["all_export"]["local_cash_result"]==-837450
    lease=runpy.run_path(str(HERE/"months/verify.py"))["verify"]()
    equal(lease,read("Lease.json"))
    assert lease["small"]["setup_gap_usd"]==49_452
    for key,count,terminal in (("regular",39,494844),("default",19,130010),("half",39,139131)):
        s=lease[key]
        assert s["collected_count"]==count and s["exits"]["3.60"]["gain_usd"]==terminal
        assert s["earned_ils"]==s["received_ils"]+s["pending_earned_ils"]+s["uncollectible_earned_ils"]
        assert s["year_one"]["full_months"]==0
    assert lease["half"]["recovery"]==[22,64] and lease["half"]["reversal"]==[61]
    schema(read("Cards.json"))
    owners=read("Owners.json")
    assert [c["id"] for c in owners]==["opportunity","months","critic"]
    assert all((HERE/c["file"]).is_file() for c in owners)
    for p in ("Review.md","Plan.md","ThresholdPlan.md"):
        for name in re.findall(r"\[[^\]]+\]\(([^)]+)\)",(HERE/p).read_text(encoding="utf-8")):
            assert (HERE/name).is_file(), name
    audit=runpy.run_path(str(HERE/"critic/verify.py"))["verify"]()
    assert audit
    return dict(illustrative=True,owner_cases=16,lease_cases=3,coverage_points=101,
                actual_income_observations=0,year_one_full_months=0,cards=2,independent=audit)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
