"""Offline reproduction of the fictional stock tickets with Python 3.12 -B -I -S."""
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
from runpy import run_path
import sys

P=Path(__file__).resolve().parent


def sha(name):
    return sha256((P/name).read_bytes()).hexdigest()


def load(name):
    return json.loads((P/name).read_text(encoding="utf-8"))


def module(name):
    return run_path(str(P/name))


def build():
    assert sha("Plan.md")=="7c0abe7f3b7a657e3af60ab005f5d47f5b933aad0589c6c2a9a3db6408270c86"
    assert sha("Assumptions.json")=="18e880bd98d08bedb5847f1733472f4a0ab2bd23a962893fbdcb407879e7fd9d"
    api=module("model.py")
    ticket=api["ticket"]
    checks=(module("reversal/check.py")["check"](ticket),module("critic/check.py")["check"](ticket))
    assert checks==(24,21)
    table=load("Table.json")
    assert api["table"]()==table and len({r["id"] for r in table})==len(table)==5
    assert [r["net_usd"] for r in table]==["-0.05",None,"-0.57","199.52","-1.24"]
    samples=[]
    for row in table:
        assert all(key.isascii() for key in row)
        market=row["market"]
        us=market=="US"
        variant="single" if row["id"]=="il-single-8" else "standard"
        assert F(row["sell_price"])/F(row["buy_price"])==F("1.007")
        assert row["unit"]==("USD" if us else "agorot")
        amount=F(row["budget_usd"])*100
        assert amount.denominator==1
        t=ticket(market,int(amount),variant)
        assert t["min_budget"]==100*F(row["min_budget_usd"])
        assert (t["units"]==0)==(row["status"]=="ineligible")
        minimum=5 if us else 100
        rate=F(1) if us else F("3.50")
        haircut=F(1) if us else F("0.9975")
        scale=100 if us else 1
        price=F(row["buy_price"])*scale
        pay_price=F(row["sell_price"])*scale
        fee=lambda g:max(minimum,ceil(F(g,1000)))
        def debit(shares):
            whole=ceil(price*shares)
            return ceil((whole+fee(whole))/(rate*haircut))
        def credit(gross):
            return floor((gross-fee(gross))*haircut/rate)
        assert debit(F(row["min_shares"]))==t["min_budget"]
        qty=F(row["shares"])
        assert qty==F(t["units"],t["scale"])
        if t["units"]==0:
            assert debit(F(row["min_shares"]))>amount==t["idle"]
            assert all(row[k] is None for k in ("debit_usd","recovery_usd","net_usd","break_even_price","break_even_gross"))
            samples.append(t)
            continue
        assert debit(qty)<=amount<debit(qty+F(1,t["scale"]))
        assert debit(qty)==t["debit"]==F(row["debit_usd"])*100
        assert credit(floor(qty*pay_price))==t["recovery"]==F(row["recovery_usd"])*100
        assert t["recovery"]+t["idle"]-amount==F(row["net_usd"])*100
        assert t["be_price"]==F(row["break_even_price"])*scale
        assert t["be_gross"]==F(row["break_even_gross"])*scale
        for test,target in (("be",t["debit"]),("positive",t["debit"]+1)):
            total,px=t[test+"_gross"],t[test+"_price"]
            assert credit(total-1)<target<=credit(total)
            assert credit(floor(qty*(px-1)))<target<=credit(floor(qty*px))
        unclosed=ticket(market,int(amount),variant,False)
        assert unclosed["status"]=="open" and unclosed["debit"]==t["debit"]
        assert unclosed["recovery"] is unclosed["sell_fee"] is unclosed["net"] is None
        samples.append(t)
    for args in (("USD",800),("IL",True),("US",0),("IL",8.0),("US",800,"single"),
                 ("IL",800,"whole"),("IL",800,"standard",1)):
        try:
            ticket(*args)
        except ValueError:
            continue
        raise AssertionError("unsupported ticket accepted")
    smallest_flat=next(b for b in range(105,1586) if ticket("US",b)["status"]=="flat")
    smallest_gain=next(b for b in range(105,1586) if ticket("US",b)["status"]=="gain")
    assert (smallest_flat,smallest_gain)==(1435,1585)
    continuous_factor=F("1.007")*F(".999")*F(".9975")**2/F("1.001")
    assert continuous_factor<1
    return dict(cash_unit="USD cents",gross_and_fee_units="US cents or Israeli agorot",
                quantity_units="US thousandths or Israeli whole shares",
                independent_us=checks[0],independent_il=checks[1],fictional=True,observed_trades=0,
                first_us_flat_budget=smallest_flat,first_us_gain_budget=smallest_gain,
                il_required_rise_ratio_before_rounding=str(F("1.007")/continuous_factor-1),
                tickets=samples)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -B -I -S")
    files=load("Release.json")["files"]
    for file,digest in files.items():
        assert sha(file)==digest,file
    assert len(load("Owners.json"))==3 and all(r["file"] in files for r in load("Owners.json"))
    result=build()
    assert result==load("Audit.json")
    print(json.dumps(dict(ok=True,rows=len(result["tickets"]),us=result["independent_us"],
                          il=result["independent_il"],real_trades=0)))
