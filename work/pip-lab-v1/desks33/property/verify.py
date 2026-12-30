"""Python 3.12 -B -I -S. No write, remote retrieval, or market orders."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path
from runpy import run_path
from urllib.parse import urlsplit
import json
import re
import sys

ROOT=Path(__file__).resolve().parent
HISTORY=ROOT.parents[1]/"teams"/"il_property"


def read(path):
    return json.loads((ROOT/path).read_text(encoding="utf-8"))


def sha(path):
    return sha256((ROOT/path).read_bytes()).hexdigest()


def module(path):
    return run_path(str(ROOT/path))


def check_cards():
    cards=read("Cards.json")
    assert len(cards)==2 and len({c["id"] for c in cards})==2
    history=(HISTORY/"README.md").read_text(encoding="utf-8")
    for c in cards:
        assert list(c)==["id","category","name","type","cash_usd","monthly_net_usd","basis",
                         "cash_note","work","downside","test","url"]
        assert c["type"]=="property" and c["basis"]=="assumption"
        assert c["cash_usd"] is c["monthly_net_usd"] is None
        assert re.fullmatch("[a-z]+(-[a-z]+)+",c["id"])
        assert len(c["name"])<=55 and c["url"] in history and urlsplit(c["url"]).scheme=="https"
        for v in c.values():
            assert v is None or (type(v) is str and v.isprintable() and len(v)<=220
                                 and "<" not in v and ">" not in v)


def minimum(x):
    return F(ceil(100*x),100)


def build():
    assert sha("Plan.md")=="c0085b4e7434d6d690753384e173c1af3ce4f2a3625be09dcb6a7a508ffdafca"
    assert sha(HISTORY/"README.md")=="be1b78f79270f9f23c7d3f6528c57d126bf47fd4e9dcf7be3e264b7587223c22"
    assert sha(HISTORY/"independent/Review.md")=="0a5da90502767324d474bc155a2e388a3a1638141ad9d6bd90f08265f40d1043"
    assert sha(HISTORY/"Summary.json")=="7d663843d9a5fef15dd17697872a70877bedfdd6f100041e7f581943b05cc7f2"
    check_cards()
    m=module("property.py")
    direct,listed=m["direct"],m["listed"]
    direct_tests=module("reversal/check.py")["check"](direct)
    listed_tests=module("critic/check.py")["check"](listed)
    assert (direct_tests,listed_tests)==(54,32)
    for fn,args in [(direct,(True,0)),(direct,(800,False)),(direct,(8,-1)),(direct,(9,13)),
                    (direct,(8,2,None)),(listed,(0,)),(listed,(40,"unknown")),(listed,(8,"base",1))]:
        try:
            fn(*args)
        except ValueError:
            continue
        raise AssertionError("accepted malformed inputs")
    rentals=[direct(40000,k) for k in (0,1,2,12)]+[direct(40000,2,True)]
    trusts=[listed(40000,s) for s in ("base","capital","withheld","stress")]
    for row in rentals+trusts:
        assert row["hypothetical"] is True and row["eligibility"] is row["actual_proceeds"] is None
        assert row["income_target_months"]==0
        assert row["status"]=="modeled" and len(row["ledger"])==13
        assert row["ending_usd"]==row["ledger"][-1]["conditional_sale_usd"]
        assert row["ending_usd"]-40000==row["gain_usd"]
        marks=[F(40000)]+[r["conditional_sale_usd"] for r in row["ledger"]]
        high, low=row["peak_month"],row["trough_month"]
        assert high <= low and 1-marks[low+1]/marks[high+1]==row["drawdown"]
        assert row["drawdown"]==max(1-v/marks[i] for i in range(14) for v in marks[i:])
    for row in rentals:
        assert row["annual_cash_ils"]==sum(r["cash_flow_ils"] for r in row["ledger"])
        assert row["principal_paid_ils"]+row["ending_debt_ils"]==100000
        balance=19300
        for step in row["ledger"]:
            balance -= step["bills_ils"]
            assert balance>=0
            balance += step["rent_ils"]
            assert balance==step["cash_balance_ils"]
        threshold=minimum(row["breakeven_sale_ils"])
        for price, sign in ((threshold,True),(threshold-F("0.01"),False)):
            net_ils=balance+price*F(".98")-95200
            assert (net_ils*F(".995")/step["ils_per_usd"] >= 40000) is sign
    base,capital,withheld,stress=trusts
    assert base["receipt_ils"]==capital["receipt_ils"]==stress["receipt_ils"]==F("5566.40")
    assert base["gain_usd"]>0>capital["gain_usd"]>withheld["gain_usd"]>stress["gain_usd"]
    assert base["spent_ending_usd"]<40000
    assert stress["peak_month"]==6 and stress["trough_month"]==7
    assert max(r["income_ils"] for r in base["ledger"])*F(199,700)==F("296.709")
    critical=(20-base["breakeven_price_ils"])/F(".8")
    for step in (-1,0,1):
        nav=20-F(".8")*(critical+F(step,10000))
        wealth=(base["unspent_ils"]+base["shares"]*(nav*F(".999")+F(".8")))*F(199,700)
        assert (wealth>40000)-(wealth<40000)==-step
    evidence=[base["gain_usd"]-n*F("1391.60")*F(199,700) for n in (0,1,2)]
    assert evidence[1]>0>evidence[2]
    cash=[direct(8,2),listed(8)]
    assert all(r["status"]=="idle" and r["ending_usd"]==8 and not r["ledger"] for r in cash)
    opened=[direct(40000,2,sale=False),listed(40000,sale=False)]
    assert all(r["status"]=="open" and r["ending_usd"] is r["gain_usd"] is None for r in opened)
    data=dict(research_only=True,actual_trades=0,eligibility=None,assumed_budgets_usd=[8,40000],
              controls=dict(direct=direct_tests,listed=listed_tests),
              amount_format="Exact integer or rational strings in indicated major units. Times are monthly indices.",
              idle=cash, direct=rentals, listed=trusts,
              no_exit=[{k:v for k,v in r.items() if k!="ledger"} for r in opened],
              threshold_returned_fraction=critical, gain_if_zero_one_two_credits_omitted_usd=evidence)
    return json.loads(json.dumps(data,default=str))


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated
            and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    release=read("Release.json")["files"]
    for name, expected in release.items():
        assert sha(name)==expected,name
    assert len(read("Owners.json"))==3 and all(o["file"] in release for o in read("Owners.json"))
    report=build()
    assert report==read("Result.json")
    print(json.dumps(dict(ok=True,cards=2,controls=report["controls"],actual_trades=0)))
