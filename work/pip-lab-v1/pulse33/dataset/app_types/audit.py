"""Frozen ordered-prefix check. Only the source contains prices and percentages."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json,re

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[2]
PREVIOUS=ROOT.parent/"mover_types"
APP=ROOT.parents[1]/"operator/paper/AppMovers.json"
PIN="31d8a9d24bd351d5cc6d6b9ea41fba62fdf2a271b0b54bc381a51fe5f31b7747"
PRIOR="3182e945fda6129704364cf515fdc0753d3e0e736898cd4729143ef8d350fce5"
CLOCK="2026-12-30T17:34:00.124086438Z"
SIDES=("gainers","losers")
EQUITY={"common","ordinary","ADS"}

def need(ok):
    if not ok:
        raise ValueError("screen structure or evidence mismatch")

def unique(pairs):
    need(len(pairs)==len(dict(pairs)))
    return dict(pairs)

def load(path,digest):
    raw=path.read_bytes()
    need(sha256(raw).hexdigest()==digest)
    return json.loads(raw,object_pairs_hook=unique)

def validate(data):
    need(type(data) is dict and set(data)==set("asof_utc market mode requested_per_side source scope research_only orders gainers losers".split()))
    need(data["asof_utc"]==CLOCK and data["market"]=="stocks" and data["mode"]=="paper data")
    need(data["source"]=="Alpaca Paper Trading app get_market_movers")
    need(data["scope"]=="Leading rows retained for the equity ranking. This is an intraday screen.")
    need(data["research_only"] is True and type(data["orders"]) is int and data["orders"]==0)
    need(type(data["requested_per_side"]) is int and data["requested_per_side"]==50)
    held=set()
    for side,expected,sign in (("gainers",24,1),("losers",10,-1)):
        need(type(data[side]) is list and len(data[side])==expected)
        previous=None
        for row in data[side]:
            need(type(row) is dict and set(row)=={"symbol","price","percent_change"})
            s=row["symbol"]
            need(type(s) is str and re.fullmatch(r"[A-Z]{1,5}(?:\.WS)?",s) and s not in held)
            held.add(s)
            for k in ("price","percent_change"):
                need(type(row[k]) is str and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",row[k]))
            price=Decimal(row["price"])
            pct=Decimal(row["percent_change"])
            need(price.is_finite() and price>0 and pct.is_finite() and pct*sign>0 and pct>-100)
            need(previous is None or previous>pct*sign)
            previous=pct*sign
    return True

def failures(data):
    def reject(x):
        try: validate(x)
        except ValueError:return 1
        raise AssertionError("bad screen admitted")
    errors=sum(reject(dict(data,**{k:v})) for k,v in
               (("market","crypto"),("research_only",1),("orders",False),("requested_per_side",50.0),
                ("asof_utc","2026-12-30T17:28:00Z"),("extra",0)))
    for side in SIDES:
        for k,v in (("symbol","genvr"),("price","0"),("price","NaN"),("price",1),
                    ("percent_change","-100"),("percent_change","0"),("percent_change","3%"),("extra",None)):
            x=deepcopy(data)
            x[side][0][k]=v
            errors+=reject(x)
        x=deepcopy(data)
        x[side][:2]=x[side][:2][::-1]
        errors+=reject(x)
        x=deepcopy(data)
        x[side][1]["percent_change"]=x[side][0]["percent_change"]
        errors+=reject(x)
        x=deepcopy(data)
        x[side][1]["symbol"]=x[side][0]["symbol"]
        errors+=reject(x)
        x=deepcopy(data)
        x[side].pop()
        errors+=reject(x)
    x=deepcopy(data)
    x["losers"][0]["symbol"]=x["gainers"][0]["symbol"]
    errors+=reject(x)
    need(errors==31)
    return errors

def build():
    data=load(APP,PIN)
    need(validate(data))
    case=run_path(str(PREVIOUS/"classify.py"))
    old=load(PREVIOUS/"Classified.json",PRIOR)
    need(old==case["build"]())
    old_rows={r["symbol"]:r for s in SIDES for r in old[s]["rows"]}
    us=case["US"]
    records=case["index"](json.loads(x) for x in case["bound"](us/"rows.jsonl").splitlines())
    directory=case["index"](json.loads(case["bound"](LAB/"world33/operator/Listings.json"))["rows"])
    raw=case["bound"](us/"inputs/nasdaq.txt").decode("utf-8").splitlines()
    out=dict(source_sha256=PIN,screen_utc=data["asof_utc"],market=data["market"],
             earlier_source_sha256=PRIOR,earlier_screen_utc=old["screen_utc"],requested_per_side=50,
             omissions_unknown=True,provider_prices_independently_verified=False,broker_calls=0,orders=0,
             numeric_order_passed=True,research_only=True,adverse_screens_rejected=failures(data))
    number=Counter()
    shape=[]
    for side in SIDES:
        rows=[]
        previous=old[side]["including_ADS"]
        former=[x["symbol"] for x in old[side]["rows"]]
        for position,row in enumerate(data[side],1):
            s=row["symbol"]
            if s in case["PAIRS"]:
                prev=old_rows[s]
                need(not prev["exact_class"] and prev["kind"]=="warrant_form")
                kind,flag,line="warrant_form",None,None
            else:
                pair="XNAS",s
                need(pair in records and pair in directory)
                item=records[pair]
                name=item["name"]
                need(all(directory[pair][k]==item[k] for k in ("name","issuer_id","kind","financial_status")))
                line=item["line"]
                rawrow=raw[line-1].split("|")
                flag=item["financial_status"]
                need(rawrow[:2]==[s,name] and rawrow[3:5]==["N",flag] and rawrow[6:]==["N","N"])
                kind={"common":"common","ordinary":"ordinary","adr":"ADS","right":"right","warrant":"warrant"}[item["subtype"]]
                if "Contingent Value Rights" in name:
                    need(kind=="right")
                    kind="contingent_right"
                if s in old_rows:
                    need(kind==old_rows[s]["kind"] and flag==old_rows[s]["financial_status"])
                else:
                    shape.append(s)
            number[kind]+=1
            rows.append(dict(symbol=s,screen_position=position,kind=kind,financial_status=flag,nasdaq_line=line))
        names=[x["symbol"] for x in rows]
        qualifying=[x for x in rows if x["kind"] in EQUITY]
        leaders=[x["symbol"] for x in qualifying[:5]]
        need(len(leaders)==5)
        boundary=qualifying[4]["screen_position"]
        out[side]=dict(retained=len(rows),top_five=leaders,
            screen_positions=[x["screen_position"] for x in qualifying[:5]],
            skipped_before_fifth=[x["symbol"] for x in rows[:boundary] if x["kind"] not in EQUITY],
            first_five_common_ordinary=[x["symbol"] for x in qualifying if x["kind"]!="ADS"][:5],
            status_N_only=[x["symbol"] for x in qualifying if x["financial_status"]=="N"][:5],
            previous_top_five=previous,added_to_prefix=[s for s in names if s not in former],
            absent_from_prefix=[s for s in former if s not in names],
            earlier_top_five_rank={s:(previous.index(s)+1 if s in previous else None) for s in leaders},rows=rows)
    need(shape==["INTZ","NWCLW","ZOOZW"])
    out["classification_counts"]=dict(number)
    return out

def encode():
    return (json.dumps(build(),indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")
