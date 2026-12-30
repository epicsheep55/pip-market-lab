"""Synthetic checks only. Never open a real packet, user state, credentials or collector."""
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import copy,json,runpy

HERE=Path(__file__).resolve().parent


def need(ok,what):
    if not ok:
        raise ValueError(what)


def verify():
    m=runpy.run_path(str(HERE/"cashflow.py"))
    for name,pin in (("Plan.md","59e05cc8b881561d0b0d04e6f32fe49c887d6cd87e23f4c1b45f00930bccb9b6"),
                     ("../../operator/paper/Plan.md",m["PLAN"]),("../../operator/iex.py",m["RULES"])):
        need(sha256((HERE/name).read_bytes()).hexdigest()==pin,"terms "+name)
    def make(mode):
        minute=38 if mode=="entry" else 53
        t=f"2026-12-30T17:{minute:02d}:"
        quote={"ap":100 if mode=="entry" else 103.10,"bp":99.90 if mode=="entry" else 103,
               "as":50,"bs":50,"ax":"V","bx":"V","z":"C","c":["R"],"t":t+"55Z"}
        record=dict(mode=mode,research_only=True,orders=0,plan_sha256=m["PLAN"],
            quote_rules_sha256=m["RULES"],reader_sha256=m["CAPTURE"],in_window=True,
            symbols=list(m["ROSTER"]),feed="iex",server="Alpaca Trading Paper",currency="USD",
            started=t+"56Z",clock_seen=t+"57Z",clock_utc=t+"57+00:00",is_open=True,
            quote_start=t+"59Z",quote_seen=f"2026-12-30T17:{minute+1:02d}:00.000000000Z",
            quote_page={"quotes":{"AMD":quote}})
        if mode=="entry":
            record.update(news_page={"news":[{"id":17,"source":"fiscal.ai","symbols":["AMD"],
                "created_at":t+"01Z","updated_at":t+"01Z"}],"more":False},news_seen=t+"58Z")
        return record
    def parse(record):
        b=json.dumps(record,allow_nan=False,sort_keys=True).encode("ascii")
        return m["packet"](b,sha256(b).hexdigest(),record["mode"])
    failures=[]
    def refuse(name,fn):
        try:
            fn()
        except m["Missing"]:
            failures.append(name)
        else:
            raise ValueError(name+" accepted")
    entry,exit=make("entry"),make("exit")
    p0,p1=parse(entry),parse(exit)
    fix=m["fix"]
    opened=fix(p0,"AMD","AMD",synthetic=True)
    signed=m["seal"](opened)
    settle=lambda packet:m["finish"](opened,signed,packet)
    final=settle(p1)
    need(final["completed"]==8 and final["outstanding"]==0 and final["synthetic"] is True,"complete")
    rows={(r["group"],r["bps"],r["kind"]):r for r in final["rows"]}
    need(len(rows)==12,"coverage")
    for bp,fee,free,net in ((5,F("1.95"),F("36098.05"),F("113.0415")),(20,F("7.8"),F("36092.20"),F("101.166"))):
        large=rows["all",bp,"large"]
        need(F(large["quantity_exact"])==39 and F(large["free_usd"])==free and F(large["fee_usd"])==fee,"opening")
        need(F(large["net_usd"])==net and F(large["sale_credit_usd"])==40000+net-free,"exit")
        need(F(large["crossing_usd"])==F("3.90") and F(large["mid_move_usd"])==F("120.90"),"midpoint")
        for group in ("all","news"):
            capped=rows[group,bp,"capped"]
            dollar=rows[group,bp,"dollar"]
            need(not capped["closed"] and capped["end_usd"]=="8.000000","capped")
            need(F(dollar["quantity_exact"])==F(1,100) and F(dollar["net_exact"])==net/3900,"notional")
            for kind in ("dollar","large"):
                r=rows[group,bp,kind]
                need(r["net_usd"]==r["contribution_usd"] and r["open_quantity_exact"]=="0","account")
    need(m["opening_receipt"](opened)["same_selection"],"overlap")
    need(settle(None)["outstanding"]==8,"missing")
    bad_exit=[
      ("too old",{"t":"2026-12-30T17:53:54.999999999Z"}),
      ("future",{"t":"2026-12-30T17:54:00.000000001Z"}),
      ("tape",{"z":"B"}),("wrong venue",{"bx":"Q"}),("condition",{"c":["R","C"]}),
      ("locked",{"ap":103}),("size boolean",{"bs":True}),("zero",{"bs":0}),
      ("identity",{"symbol":"NVDA"}),("wide by 1e-10",{"bp":799,"ap":D("801.0000000001")})]
    for label,updates in bad_exit:
        if label.startswith("wide"):
            data={**exit["quote_page"]["quotes"]["AMD"],**updates}
            refuse(label,lambda:m["quote"]("AMD",data,m["utc_ns"](p1.receipt)))
            continue
        copy1=copy.deepcopy(exit)
        copy1["quote_page"]["quotes"]["AMD"].update(updates)
        no_sale=settle(parse(copy1))
        need(no_sale["outstanding"]==8 and not no_sale["completed"],label)
        need(all(r["end_usd"] is r["sale_credit_usd"] is r["contribution_usd"] is None
                 for r in no_sale["rows"] if r["open_quantity_exact"]!="0"),"imputation")
    thin=copy.deepcopy(exit)
    thin["quote_page"]["quotes"]["AMD"]["bs"]=38
    shortage=settle(parse(thin))
    need(shortage["outstanding"]==4 and shortage["completed"]==4,"full-size bid")
    for r in shortage["rows"]:
        if r["kind"]=="large":
            need(r["open_quantity_exact"]=="39" and r["end_usd"] is None,"no inferred partial fill")
    thin["quote_page"]["quotes"]["AMD"].update({"bs":39,"ap":801,"bp":799})
    need(settle(parse(thin))["completed"]==8,"exact size and spread")
    dropped=copy.deepcopy(exit)
    dropped["quote_page"]={"quotes":{}}
    need(settle(parse(dropped))["outstanding"]==8,"missing bid")
    cut=copy.deepcopy(entry)
    cut["news_page"]["more"]=True
    refuse("incomplete news",lambda:fix(parse(cut),"AMD","AMD",synthetic=True))
    withheld=fix(parse(cut),"AMD",None,synthetic=True)
    need(m["finish"](withheld,m["seal"](withheld),p1)["missing_selection"]==6,"unknown news")
    equal=copy.deepcopy(entry)
    equal["quote_page"]["quotes"]["AAPL"]=entry["quote_page"]["quotes"]["AMD"].copy()
    refuse("alphabetic tie",lambda:fix(parse(equal),"AMD",None,synthetic=True))
    need(fix(parse(equal),"AAPL","AMD",synthetic=True).rows[0].symbol=="AAPL","spread tie")
    for label,change in (("end excluded",dict(quote_seen="2026-12-30T17:55:00Z")),
                         ("clock",dict(clock_utc="2026-12-30T17:53:26.999999999Z")),
                         ("market closed",dict(is_open=False)),("metadata",dict(feed="sip")),
                         ("authority",dict(orders=False))):
        refuse(label,lambda:parse({**exit,**change}))
    refuse("wrong phase",lambda:settle(p0))
    refuse("old hash",lambda:m["packet"](b"{}","0"*64,"entry"))
    refuse("replacement",lambda:m["finish"](opened._replace(rows=opened.rows[:-1]),signed,p1))
    refuse("duplicate",lambda:json.loads('{"bp":1,"bp":1}',object_pairs_hook=m["unique"]))
    need(settle(p1._replace(receipt="2026-12-30T17:51:59.999999999Z"))["outstanding"]==8,"spacing")
    need(settle(p1._replace(quotes={"AMD":p1.quotes["AMD"]._replace(stamp=p0.quotes["AMD"].stamp)}))["outstanding"]==8,"time")
    no_winner=copy.deepcopy(exit)
    no_winner["quote_page"]["quotes"]["AMD"].update(bp=99.90,ap=100)
    loss=settle(parse(no_winner))
    need(all(not r["positive"] and r["mid_move_usd"]=="0.000000" for r in loss["rows"] if r["closed"]),"flat midpoint")
    need(m["seal"](opened)==signed,"opening mutation")
    ref=runpy.run_path(str(HERE/"reference/verify.py"))["verify"]()
    critic=runpy.run_path(str(HERE/"critic/verify.py"))["verify"]()
    need(critic==json.loads((HERE/"critic/Check.json").read_bytes()),"partial-fill audit")
    return dict(research_only=True,orders=0,synthetic=True,real_packets=0,illustrative_paths=12,
                synthetic_open_seal=signed,simulated_completed=final["completed"],
                sole_stock="AMD (invented prices)",large_net_usd={str(k):rows["all",k,"large"]["net_usd"] for k in (5,20)},
                small_net_usd={str(k):rows["all",k,"dollar"]["net_usd"] for k in (5,20)},
                withheld_without_bid=8,partial_bid_open=shortage["outstanding"],bad_exit_scenarios=len(bad_exit),
                refused=failures,synthetic_rounding=ref["admissible_microshares"],
                independent_partial_tests=len(critic["cases"]),brokerage_closures=critic["brokerage_closures"])


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True,allow_nan=False))
