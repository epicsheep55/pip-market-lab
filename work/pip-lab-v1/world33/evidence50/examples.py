"""Fictional panels for denominator checks. All examples stay in memory."""
from pathlib import Path
from runpy import run_path

def proof():
    lib=run_path(str(Path(__file__).resolve().with_name("coverage.py")))
    base=dict(source="a",country="US",venue="XAAA",symbol="X",name="Fiction One",kind="common",
              currency="USD",price="2.20",price_kind="close",asof="2026-12-30",
              isin="US0000000001",volume=None,prior=None,prior_asof=None)
    x=[base,dict(base,price="2.200"),dict(base,venue="XBBB",price_kind="holding"),
       dict(base,symbol="Y",isin=None,country="IL",venue="XCCC",currency="ILS",price=None,price_kind="none"),
       dict(base,symbol="Z",isin=None,country="JP",venue="XDDD",currency="JPY",asof="2026-12-22"),
       dict(base,symbol="Z",isin=None,country="JP",venue="XDDD",currency="JPY",asof="2026-12-23"),
       dict(base,symbol="Z",isin=None,country="JP",venue="XDDD",currency="JPY",asof="2026-12-23",price="2.21"),
       dict(base,symbol="X",isin=None,country="CA",venue="XEEE",currency="CAD",asof="2027-01-01"),
       dict(base,symbol="X.R",isin=None,country="CA",venue="XEEE",currency="CAD",asof="2026-12-22"),
       dict(base,symbol="A",isin=None,country="GB",venue="XFFF",currency="GBP",price_kind="reference"),
       dict(base,symbol=None),dict(base,source="other")]
    def packet(tag,rows,status="partial"):
        return (tag,rows,dict(rows=len(rows),source=tag,status=status),dict(state=status))
    def read(rows):
        return lib["analyze"]([packet("a",rows),packet("b",[dict(base,source="b")],"unavailable")])
    report=read(x)
    count=0
    def check(value):
        nonlocal count
        if not value:
            raise ValueError("invented ledger classification")
        count+=1
    a=report["overall"]
    check(a["listings"]==7)
    check(a["input_rows"]==10 and a["duplicate_excess"]==3)
    check(a["disputed"]==1 and a["undisputed"]==6)
    check(a["no_valid_price"]==1 and a["valued"]==5)
    check(a["nonmarket_only"]==2 and a["market"]==3)
    check(a["dated_market"]==2 and a["market_fraction"]==[2,7])
    check(a["market_day0"]==1 and a["market_days8_plus"]==1 and a["no_dated_market"]==1)
    check(report["regions"]["US"]["listings"]==2)
    check(report["regions"]["IL"]["market_fraction"]==[0,1])
    check(report["regions"]["other"]["listings"]==4 and len(report["countries"])==5)
    check(report["source_files"]["b"]["eligible_source_rows"]==0)
    check(report["identity"]["invalid_rows"]==1 and report["identity"]["multi_venue_isins"]==1)
    check(report["source_files"]["a"]["raw"]["rows"]==12)
    check(report["source_files"]["a"]["raw"]["gaps"]["unavailable_or_mismatched_source"]==1)
    check(report["source_files"]["a"]["raw"]["gaps"]["future_day"]==1)
    check(read([])["overall"]["market_fraction"] is None)
    check(read(list(reversed(x)))["overall"]==a)
    check(read([base]*4)["overall"]["market_fraction"]==[1,1])
    check(read([base,dict(base,price="200")])["overall"]["market_fraction"]==[0,1])
    check(read([base,dict(base,price_kind="holding")])["overall"]["disputed"]==1)
    check(read([dict(base,currency="usd")])["overall"]["valued"]==0)
    check(read([dict(base,asof="2026-12-23")])["overall"]["market_days1_7"]==1)
    check(all(report[k] is None for k in ("investability","executable_price","profit")))
    check(report["verified_investable"]==report["credit_added"]==0 and report["operational_authority"] is False)
    return dict(invented=True,checks=count)
