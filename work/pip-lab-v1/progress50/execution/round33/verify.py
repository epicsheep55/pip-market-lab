"""Offline PIP-348 projection check. Only read anonymous visits on explicit request."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
import json, re, runpy, sys

HERE = Path(__file__).resolve().parent
prior = runpy.run_path(str(HERE / "prior.py"))
STEPS = prior["STEPS"]
need, uint = prior["require"], prior["uint"]
SOURCE = "38a79423b5d5fe40b5b64935df92ce151b47f19f9d5705aa0aeea025237f5068"
PLAN = prior["PINS"]["market/Plan.md"]
START = {i:int(datetime.fromisoformat(f"2026-12-29T23:{minute}:00+00:00").timestamp())*1000
         for i,minute in [(1,14),(2,19)]}
STOPS = {"http_401","http_403","http_429","unreadable","unexpected_payload"}
PATH_ERRORS = set("unsupported_hops invalid_path invalid_cost split_or_partial different_path "
                  "different_pool unsupported_bridge amount_chain invalid_fee_amount".split())


def attempt_sha(v):
    obj = {k:v[k] for k in ("visit","plan","program","started_ms","earlier")}
    return sha256((json.dumps(obj,sort_keys=True,indent=2)+"\n").encode()).hexdigest()


def eligible(row, i, previous):
    need(uint(row["i"]) and row["i"]==i,"ordinal")
    need(type(row["market"]) is str and re.fullmatch("[a-f0-9]{64}",row["market"]),"reference")
    for name in "verified migration rug macro veto recent duplicate eligible".split():
        need(type(row[name]) is bool,"row flag")
    age, event, flow, sale = [row[k+"_ms"] for k in ("age","migration","flow","sale")]
    need(uint(age) and all(type(a) is int and a>=-1 for a in (event,flow,sale)),"age")
    need(row["veto"] == (not (row["rug"] and row["macro"])),"veto")
    need(row["duplicate"] == (row["market"]==previous),"cross-visit duplicate")
    need(row["base"] in ("SOL","USDC","other") and uint(row["size"]) and row["size"] in (0,165,170),"market")
    need(uint(row["tier_bps"]) and row["tier_bps"] in (500,750,1000),"tier")
    if row["recent"]:
        need(age <= flow <= sale <=120000,"sale and flow order")
    if row["verified"]:
        need(age <= event <= age+90000,"migration precedes observation")
    ok=(0<=age<=60000 and 0<=event<=60000 and row["verified"] and row["migration"] and row["rug"]
        and row["recent"] and row["size"] in (165,170) and row["base"] in ("SOL","USDC")
        and not row["duplicate"])
    need(ok is row["eligible"],"eligibility")
    return ok


def leg(q, amount, elapsed):
    need(type(q) is dict and uint(q["input"],positive=True) and q["input"]==amount,"leg amount")
    a,b=q["start_ms"],q["end_ms"]
    need(uint(a) and uint(b) and a<=b<=elapsed,"leg chronology")
    need(type(q["ok"]) is bool and type(q["reason"]) is str,"status")
    if "expected" not in q:
        need(not q["ok"] and (q["reason"] in STOPS|{"unavailable"} or
                             re.fullmatch("http_[1-5][0-9][0-9]",q["reason"])),"partial leg")
        return False
    for k in "response_date_ok amounts_ok direction_ok router_ok slippage_ok path_ok".split():
        need(type(q[k]) is bool,"leg flag")
    need(type(q["requested_bps"]) is int and q["requested_bps"]==74,"tolerance")
    high,low=q["expected"],q["minimum"]
    need(all(x is None or uint(x,positive=True) for x in (high,low)),"output representation")
    allowed=False
    if high is not None and low is not None:
        floor,remainder=divmod(high*9926,10000)
        allowed=low in {floor, floor+int(bool(remainder))} and low*10000>=9925*high and low<=high
    if q["slippage_ok"]:
        need(allowed,"threshold rounding")
    tags=q["issues"]
    need(type(tags) is list and len(set(tags))==len(tags),"issues")
    for k,reason in (("router_ok","provider"),("direction_ok","direction_or_input"),
                     ("slippage_ok","slippage"),("response_date_ok","unverified_response_date")):
        need((reason in tags) != q[k],"leg flag conflict")
    path_bad=not(q["path_ok"] and q["amounts_ok"])
    need(path_bad==bool(set(tags)&PATH_ERRORS),"route reason")
    need(not q["amounts_ok"] or q["path_ok"],"amounts without path")
    value=q["impact"]
    if value is None:
        need(q["field"] in ("missing","invalid","conflict"),"impact absent")
        excessive=False
    else:
        need(type(value) is str and len(value)<=500 and q["field"] in ("points","ratio"),"impact field")
        n=Decimal(value)
        need(n.is_finite() and n.copy_abs()<=100,"impact range")
        excessive=n.copy_abs()>1
    need(("over_limit" in tags)==excessive and ("impact_unavailable" in tags)==(value is None),"impact")
    need(set(tags)<=PATH_ERRORS|{"provider","unexpected_clock","direction_or_input","slippage",
                "unverified_response_date","impact_unavailable","over_limit"},"leg reasons")
    expected=tags[0] if tags else "expired" if b>12000 else "ok"
    need(q["reason"]==expected and q["ok"]==(expected=="ok"),"leg decision")
    return q["ok"]


def review(v, visit, earlier=None, previous=None):
    need(type(v) is dict and uint(visit) and visit in START and uint(v["visit"]) and v["visit"]==visit,"visit")
    need(v["program"]==SOURCE and v["plan"]==PLAN and v["earlier"]==earlier,"binding")
    need(v["attempt"]==attempt_sha(v),"start fingerprint")
    start=v["started_ms"]
    need(uint(start) and START[visit]<=start<START[visit]+60000,"start window")
    need(v["live_authority"] is False and uint(v["verified_trades"]) and v["verified_trades"]==0
         and v["scope"]=="public_only","scope")
    need(type(v["stopped"]) is bool and type(v["coverage"]) is bool and type(v["disarmed"]) is bool,"guards")
    if v["reason"]=="read_or_guard_failure":
        need(v["stopped"] and not v["disarmed"],"guard stop")
        return dict(visit=visit,reason=v["reason"],checkable=False,complete=False,stopped=True)
    need(v["coverage"] and v["disarmed"],"coverage and status")
    decision,elapsed=v["decision_ms"],v["elapsed_ms"]
    need(uint(decision) and decision>=start and uint(elapsed),"decision time")
    rows=v["rows"]
    need(type(rows) is list and len(rows)>0,"rows")
    possible=[j for j,row in enumerate(rows) if eligible(row,j,previous)]
    times=[decision-r["age_ms"] for r in rows]
    upper=(start//1000)*1000
    need(times==sorted(times) and upper-120000<=times[0]<=upper-30000 and
         upper-90000<=times[-1]<upper,"scan order and coverage")
    i=possible[0] if possible else None
    need(v["selected"]==i and (i is None or uint(v["selected"])),"first eligible market")
    buy,sale=v["buy"],v["sale"]
    good=False
    row=rows[i] if i is not None else None
    need(v["stopped"]==any(q and q["reason"] in STOPS for q in (buy,sale)),"stop status")
    if row is None:
        need(v["principal"] is None and buy is None and sale is None and
             v["reason"]=="no_fresh_market","empty selection")
    else:
        key=row["tier_bps"],row["size"]
        amount=prior["LOOKUP"][key][0]
        need(uint(v["principal"]) and v["principal"]==amount,"benchmark amount")
        reason=v["reason"]
        if buy is None:
            need(sale is None and reason in {"preparation_delay","sale_evidence_expired","expired"},"no buy")
            if reason=="preparation_delay":need(elapsed>2000,"preparation")
            if reason=="sale_evidence_expired":need(row["sale_ms"]+elapsed>120000,"old sale")
        elif not leg(buy,amount,elapsed):
            need(sale is None and reason in {"buy_unavailable","expired"},"failed buy")
        elif sale is None:
            need(reason in {"pair_window","sale_evidence_expired","expired"},"missing sale")
            if reason=="sale_evidence_expired":need(row["sale_ms"]+elapsed>120000,"old sale")
        else:
            need(sale["start_ms"]-buy["end_ms"]>=2600,"request spacing")
            valid=leg(sale,buy["minimum"],elapsed)
            good=(valid and elapsed<=12000 and row["migration_ms"]+elapsed<=90000
                  and row["sale_ms"]+elapsed<=120000)
            expected="indicative_pair" if good else "expired" if valid else "sale_unavailable"
            if row["migration_ms"]+elapsed>90000: expected="expired"
            need(reason==expected,"pair status")
        if reason=="expired":
            need(row["migration_ms"]+elapsed>90000 or
                 (sale is not None and sale["ok"] and (elapsed>12000 or row["sale_ms"]+elapsed>120000)),
                 "expiration evidence")
    back=sale["minimum"] if good else None
    return dict(visit=visit,checkable=True,rows=len(rows),eligible=len(possible),selected=i,
                duplicate_rows=sum(r["duplicate"] for r in rows),reason=v["reason"],stopped=v["stopped"],
                principal=v["principal"],tier_bps=row["tier_bps"] if row else None,
                size=row["size"] if row else None,macro=row["macro"] if row else None,
                veto=row["veto"] if row else None,complete=good,
                buy_reason=buy["reason"] if buy else None,sale_reason=sale["reason"] if sale else None,
                buy_impact_points=buy.get("impact") if buy else None,
                sale_impact_points=sale.get("impact") if sale else None,
                sale_skipped=sale is None,sale_minimum=back,
                no_bridge_and_new_bridge=prior["compare"](*key,back) if row else None)


def receipts(n):
    prior["load"]()
    earlier=previous=None
    checks=[]
    for i in range(1,n+1):
        file=STEPS/"market"/f"Visit-{i}.json"
        if not file.exists():
            checks.append(dict(visit=i,missing=True,complete=False))
            continue
        need(file.resolve()==file,"input path")
        content=file.read_bytes()
        data=prior["read_json"](content)
        out=review(data,i,earlier,previous)
        earlier=sha256(content).hexdigest()
        out["input_sha256"]=earlier
        checks.append(out)
        if out["stopped"]:
            need(i==n or not (STEPS/"market"/"Visit-2.json").exists(),"visit after stop")
            break
        if out["selected"] is not None:
            previous=data["rows"][out["selected"]]["market"]
    return dict(study="PIP-348",reviews=checks,completed_pairs=sum(r["complete"] for r in checks),
                earned_votes=0,progress_change=0,verified_trades=0,live_authority=False)


if __name__=="__main__":
    if sys.argv[1:] not in (["--visit","1"],["--visit","2"]):
        raise SystemExit("Use --visit 1 or --visit 2 after release of anonymous projections")
    print(json.dumps(receipts(int(sys.argv[2])),indent=2,sort_keys=True))
