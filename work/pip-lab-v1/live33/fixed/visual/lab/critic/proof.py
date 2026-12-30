"""Independent offline receipts and rational arithmetic for the published lab."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import re

FIXED=Path(__file__).resolve().parents[3]


def evidence(path,pin):
    raw=(FIXED/path).read_bytes()
    if sha256(raw).hexdigest()!=pin:
        raise ValueError("changed evidence "+path)
    return json.loads(raw) if path.endswith(".json") else raw.decode()


def researchers():
    team=evidence("operator/Team.md","2def07a7b151d46a4e4c31e362d5800ca74c423b355ffa9ae64be5a46e9c2b3f")
    roster=evidence("operator/Roster.json","f49414ba3dc6310c662678cca2d15a21e57183aeca77d8696ab4b2bc4e14dfdf")
    native=evidence("operator/native/Team.json","2f35a79d6c327b5483e40fab6a58bcac1e0eb474c0dc0676e1e16a26bb561ff5")
    teams=re.findall(r"^\| (\w+) \| \[",team,re.M)
    owners=Counter(r["owner"] for r in roster["records"])
    assert len(teams)==len(set(teams))==11 and len(owners)==len(set(r["agent"] for r in native["records"]))==33
    assert Counter(k.split("/")[2] for k in owners)=={k:3 for k in teams}
    assert all(n==2 for n in owners.values()) and not roster["running_count"]
    assert set(owners)=={x["agent"] for x in native["records"]}
    for r in roster["records"]+native["records"]:
        p=(FIXED/r["file"]).resolve()
        assert p.is_relative_to(FIXED) and sha256(p.read_bytes()).hexdigest()==r["sha256"]


def facts():
    researchers()
    previous=evidence("evidence50/closed/Reviewed.json","b10e511342043274b8a75dea1d08084f94f5b2880621bda1c5e5e4a77a084062")
    prior=evidence("operator/study/one/Detail.json","a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f")
    assert previous["market"]==[1,4] and previous["fresh_sales"]==[0,100] and not previous["credit_added"]
    assert Counter(r["reason"] for r in prior["diagnostics"])==dict(repeat=28,assigned=5,safety_refused=3)
    out=evidence("operator/native/Outcome.json","293dfd2ca8912abfff67e25c0472eeed031f1a01f4df56d0519fd87488c1f40d")
    assert out["scope"]=="offline synthetic only" and out["actual_profit"] is None and out["actual_fees"] is None
    assert out["external_reads"]==out["milestone_credit"]==out["market_observations"]==out["qualifying_sales"]==0
    assert not out["authority"] and len(out["cases"])==31
    good=Counter()
    for c in out["cases"]:
        assert not c["authority"] and not c["observed"]
        assert (c["fault"]=="clean")== (c["outcome"]=="synthetic_complete")
        if c["fault"]=="clean":
            good[c["method"]]+=1
            assert c["amount"]==600000 and c["profile"]=="8.00" and c["cash"]=="7.40"
        if c["fault"]=="bps":
            assert c["reads"]==2 and c["outcome"]=="reported_slippage"
    assert good=={"Order":1,"Build":1}
    return out["results"]


def cents(text):
    assert re.fullmatch(r"\d+(?:\.\d+)?¢",text)
    return F(text[:-1])*10000


def scenarios(study,results):
    assert set(study)==set(results)=={"Order","Build"}
    n=0
    for method,bps in [("Order",74),("Build",75)]:
        result=results[method]
        lot=ceil(F(10000-bps,10000)*600000)
        gross=ceil(F(10000-bps,10000)*lot)
        pair=result["pair"]
        assert pair["entry"]["quote"]["minimum"]==pair["sale"]["amount"]==lot
        assert pair["sale"]["quote"]["minimum"]==gross and pair["cost"]=="cost_unknown"
        assert set(study[method])=={"ceiling","reference"}
        for rate,fees in [("ceiling",6000),("reference",40000)]:
            net=gross-fees
            states=study[method][rate]
            assert set(states)==set(result["projections"])=={"no_new_deposit","one","two","unknown"}
            for i,k in enumerate(("no_new_deposit","one","two","unknown")):
                a=states[k]
                m=result["projections"][k]["model"]
                assert m["actual_profit"] is None and m["eligibility"] is None and not m["live_authority"]
                assert a["risk"]==m[rate]["risk_ok"]==(net>=570000)
                assert cents(a["fees"])==fees and cents(a["allow"])==600000-gross
                assert cents(a["verdict"].split()[0])==net==int(m[rate]["net_before_setup_micro_usd"])
                assert ("clears" if a["risk"] else "misses") in a["verdict"] and "57¢ check before deposits" in a["verdict"]
                n+=1
                if k=="unknown":
                    assert set(m["reasons"])=={"missing_reserve","missing_deposit"} and m["ceiling"]["need_cash"] is None
                    assert a["cash"]==a["need"]==a["locked"]=="Unknown" and a["shares"] is None
                    assert a["what"]=="After fees, before setup" and cents(a["available"])==net
                    assert a["gap"]=="Setup costs unknown" and "on hold" in a["note"]
                    continue
                lock=F(i*754475*60,1000)
                assert cents(a["locked"])==lock==F(m["ceiling"]["locked_micro_usd"])
                assert cents(a["cash"])==cents(a["available"])==net-lock<600000
                assert a["gap"].endswith(" short") and cents(a["gap"].split()[0])==600000-net+lock
                assert cents(a["need"])==ceil(600000+fees+lock)
                if rate=="ceiling":
                    assert cents(a["need"])==m["ceiling"]["need_cash"]
                if i==2:
                    assert m["reasons"]==["opening_stop"] and "opening stop" in a["note"] and "Illustration only" in a["note"]
                amounts=[net-lock,600000-gross,fees,lock]
                assert sum(amounts)==600000
                assert all(abs(p-float(v/6000))<1e-9 for p,v in zip(a["shares"],amounts,strict=True))
    assert n==16
    return n
