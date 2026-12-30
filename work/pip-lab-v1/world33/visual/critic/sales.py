"""Synthetic fiscal-data boundary. This fixture is never an observation or a price source."""
from copy import deepcopy
from decimal import Decimal as D
import re

FIELD=("revenue_usd","revenue_period","revenue_source")
REPORT="sec_fsds_2026q3"
END="2026-06-30"
MISSING=object()
QUOTE=("symbol","name","price_source","currency","price","price_kind","asof","prior","prior_asof","volume","group","why")


def need(test,label):
    if not test:
        raise ValueError(label)


def validate(row,receipts):
    sales,period,source=(row.get(k) for k in FIELD)
    if all(x is None for x in (sales,period,source)):
        return False
    need(type(sales) is str and re.fullmatch(r"(?:0|[1-9]\d*)(?:\.\d+)?",sales,re.ASCII) and
         D(sales)>0,"unsupported sales amount")
    need(period==END and source==REPORT and receipts.get(source,{}).get("status") in ("ok","partial"),
         "unsupported fiscal evidence")
    need(row["country"]=="US" and row["source"]=="us_directory" and row["kind"]=="common" and
         type(row.get("issuer_id")) is str and row["issuer_id"].strip(),"unsupported issuer")
    return True


def sample(tests):
    """A separate usable synthetic price receipt preserves the quote for negative tests."""
    x=tests["example"]()
    x["rows"]=x["rows"][:1]
    x["rows"][0].update(source="us_directory",price_source="mockquotes",issuer_id="lab:annual",
                        revenue_usd="9007199254740993.01",revenue_period=END,revenue_source=REPORT)
    x["sources"]=[tests["source"](k,"ok",1) for k in ("us_directory",REPORT,"mockquotes","mockother")]
    x["sources"][1]["asof"]=END
    return x


def negatives(origin,tests):
    probes={
        "revenue_usd":[MISSING,None,"","0","0.000","-1","1.0 "," 1","$1","1e3","1,000","NaN","Infinity",
                       "+2.3","0x10",0,1,1.1,False,True,{},[],tests["BREAKOUT"],tests["ATTRIBUTE"]],
        "revenue_period":[MISSING,None,"2026-06-29","2026-06-31","2026-6-30","20260630","2026-06-30T00:00:00Z",
                          "2025-06-30","2026-09-30","2028-02-29","2026-12-31",20260630,True,[],tests["HTML"]],
        "revenue_source":[MISSING,None,"","mockother","sec_fsds_2026q2","SEC_FSDS_2026Q3","sec_ftd",
                          "https://example.invalid","sec_fsds_2026q3 ",True,[],{},tests["BREAKOUT"]],
        "issuer_id":[MISSING,None,"","   ","\u202e",True,42,[]],
        "kind":["adr","preferred","reit","fund","unknown","other",None],
        "country":["IL","CA","us",None],
        "source":["mockother"],
    }
    for key,values in probes.items():
        for i,v in enumerate(values,1):
            x=deepcopy(origin)
            if v is MISSING:
                x["rows"][0].pop(key)
            else:
                x["rows"][0][key]=v
            yield f"{key}-{i}",x
    for state in ("missing","unavailable","unknown"):
        x=deepcopy(origin)
        if state=="missing":
            del x["sources"][1]
        else:
            x["sources"][1]["status"]=state
        yield "receipt-"+state,x


def run(render,check,tests):
    valid=sample(tests)
    main,_=check(render(valid))
    reference=main.snapshot["rows"][0]
    need(tuple(reference.get(k) for k in FIELD)==("9007199254740993.01",END,REPORT),"valid decimal lost")
    need(reference["price"]=="12.50" and reference["prior"]=="10","missing independent quote")
    original=tuple(reference.get(key) for key in QUOTE)
    for value in ("1","0.01","1250000000.00"):
        x=deepcopy(valid)
        x["rows"][0]["revenue_usd"]=value
        page,_=check(render(x))
        need(page.snapshot["rows"][0]["revenue_usd"]==value,"rounded sales")
    for value,conflict in [("9007199254740993.010",False),("9007199254740993.02",True)]:
        x=deepcopy(valid)
        x["rows"].append(dict(x["rows"][0],symbol="DLTA.B",revenue_usd=value))
        x["sources"][0]["rows"]=2
        page,_=check(render(x))
        need(len(page.snapshot["rows"])==2,"lost share class")
        for row in page.snapshot["rows"]:
            need((row.get("revenue_usd") is None)==conflict,"inconsistent per-issuer treatment")
            need(row["prior"]=="10" and row["price"]=="12.50","changed share-class quote")
    x=deepcopy(valid)
    x["generated_utc"]="2026-06-29T12:00:00Z"
    x["rows"][0].update(asof="2026-06-26",prior_asof="2026-06-25")
    page,_=check(render(x))
    need(page.snapshot["rows"][0].get("revenue_usd") is None and page.snapshot["rows"][0]["price"]=="12.50",
         "future annual period credited")
    n=0
    for label,x in negatives(valid,tests):
        try:
            page,tally=check(render(x))
        except Exception as e:
            raise ValueError("invalid sales must leave a usable dashboard "+label) from e
        need(tally["total"]==tally["market"]==1,"listing dropped "+label)
        row=page.snapshot["rows"][0]
        need(all(row.get(f) is None for f in FIELD),"invalid revenue retained "+label)
        need(tuple(row.get(key) for key in QUOTE)==original,"price or prior changed "+label)
        n+=1
    return n
