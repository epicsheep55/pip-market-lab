"""Independent study 600 cash check. No collector, account, browser or network."""
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / "operator" / "paper" / "forward"
PLAN = "9d92f87212ea5afd0cb06aa8c38124ff3e422dfba3a96b186ca3a5670a091c9e"
CLOCK = {"a1":(18,30), "a2":(18,47), "b1":(19,2), "b2":(19,19), "c1":(20,32), "c2":(20,49)}
FIXED = ("AAPL","AMZN","GOOGL","NVDA")
FEES = (0,5,20)
NS = 1_000_000_000
DATE = "2026-12-30"


def insist(criterion, message):
    if not criterion:
        raise ValueError(message)


def instant(text):
    """UTC nanoseconds from the common study-day midnight. Reject other dates."""
    if type(text) is not str:
        raise ValueError("missing timestamp")
    match = re.fullmatch(DATE+r"T([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])(?:\.([0-9]{1,9}))?Z",text)
    insist(match,"bad UTC stamp")
    return (int(match[1])*3600+int(match[2])*60+int(match[3]))*NS+int((match[4] or "").ljust(9,"0"))


def money(x):
    """Exact half-even USD, preserving only nine places for display."""
    if x is None:
        return None
    x=F(x)
    integral,left=divmod(abs(x.numerator)*NS,x.denominator)
    if 2*left>x.denominator or (2*left==x.denominator and integral%2):
        integral+=1
    return ("-" if x<0 and integral else "")+f"{integral//NS}.{integral%NS:09d}"


def amount(x):
    insist(type(x) in (int,str,Decimal) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",str(x)),
           "price precision")
    v=F(x)
    insist(v>0,"nonpositive price")
    return v


def frame(slot, doc):
    """Return first failed condition. No entry outcome depends on the second frame."""
    if doc is None:
        return None,"missing"
    if type(doc) is not dict or "unavailable" in doc:
        return None,"unavailable"
    try:
        insist(doc.get("slot")==slot,"slot")
        insist(doc.get("research_only") is True and type(doc.get("orders")) is int
               and doc["orders"]==0,"scope")
        insist(doc.get("open") is True and doc["screen"].get("open") is True,"closed")
        at,checked,provider,requested,seen=(instant(doc[k]) for k in
                   ("started","checked","provider","requested","seen"))
        h,m=CLOCK[slot]
        anchor=(60*h+m)*60*NS
        insist(anchor<=at<anchor+120*NS and anchor<=seen<anchor+120*NS,"window")
        insist(at<=checked<=requested<=seen,"order")
        insist(max(abs(provider-checked),abs(provider-seen))<=30*NS,"market_clock")
        rows=doc["screen"]["rows"]
        quotes=doc["quote_page"]["quotes"]
        insist(type(rows) is list and type(quotes) is dict,"page")
        return (seen,rows,quotes),None
    except (KeyError,AttributeError,TypeError,ValueError) as exc:
        return None,str(exc) if type(exc) is ValueError else "invalid_frame"


def gap(open_seen, close_seen):
    return 900*NS<=close_seen-open_seen<=1_140*NS


def price(package, ticker, previous=None):
    if not ticker or type(ticker) is not str or ticker!=ticker.strip():
        return None,"no_frozen_symbol"
    try:
        seen,rows,quotes=package
        listed=[r for r in rows if isinstance(r,dict) and r.get("symbol")==ticker]
        insist(len(listed)==1,"absent_or_duplicate")
        line=listed[0]
        insist(line["status"]=="research price","screen_hold")
        raw=quotes[ticker]
        at=instant(raw["t"])
        insist(instant(line["source_utc"])==at,"timestamp_disagreement")
        insist(0<=seen-at<=5*NS,"quote_age")
        insist(previous is None or at>previous,"exit_update")
        insist(type(line.get("age_ms")) in (int,Decimal) and 0<=line["age_ms"]<=5000,
               "screen_age")
        ask,bid=amount(raw["ap"]),amount(raw["bp"])
        insist(ask==amount(line["ask"]) and bid==amount(line["bid"]),"screen_disagreement")
        insist(0<(ask-bid)*20_000<=(ask+bid)*25,"invalid_spread")
        insist(all(type(raw.get(name)) is int and raw[name]>=1 for name in ("as","bs")),
               "size")
        return (ask,bid),None
    except (KeyError,TypeError,ValueError,ArithmeticError) as exc:
        return None,str(exc) if type(exc) is ValueError else "invalid_quote"


def cash(offer, later_bid, bps):
    """USD as Fractions. No assumed proceeds when only an opening price exists."""
    insist(type(bps) is int and bps in FEES,"fee setting")
    if offer is None:
        return dict(entry_fee_paid=F(0),idle=F(8),gross_sale=None,sale_fee_paid=F(0),
                    sale_credit=None,ending_cash=F(8),net=None)
    insist(type(offer) in (int,F) and offer>0,"entry")
    rate=F(bps,10_000)
    idle=7-rate
    if later_bid is None:
        return dict(entry_fee_paid=rate,idle=idle,gross_sale=None,sale_fee_paid=F(0),
                    sale_credit=None,ending_cash=None,net=None)
    insist(type(later_bid) in (int,F) and later_bid>0,"exit")
    gross=F(later_bid)/offer
    fee=rate*gross
    credit=gross-fee
    ending=idle+credit
    insist(ending-8==gross-1-rate-fee,"cash reconciliation")
    return dict(entry_fee_paid=rate,idle=idle,gross_sale=gross,sale_fee_paid=fee,
                sale_credit=credit,ending_cash=ending,net=ending-8)


def summary(accounts, planned):
    usable=[a for a in accounts if a is not None]
    return dict(required=planned,priced=len(usable),
                priced_subset_usd=money(sum(usable,F())) if usable else None,
                all_required_usd=money(sum(usable,F())) if len(usable)==planned else None)


def check(snapshots):
    insist(type(snapshots) is dict and snapshots.keys()<=CLOCK.keys(),"unknown slot")
    values={}
    output=[]
    failures={}
    for interval in "abc":
        opening,later=interval+"1",interval+"2"
        entry=snapshots.get(opening)
        first,reason1=frame(opening,entry)
        last,reason2=frame(later,snapshots.get(later))
        if first and last and not gap(first[0],last[0]):
            reason2="receipt_gap"
        failures[opening]=reason1
        failures[later]=reason2
        frozen=entry.get("selection") if first else None
        if type(frozen) is not dict:
            frozen={}
        identities={symbol:symbol for symbol in FIXED}
        for role in ("news","control"):
            value=frozen.get(role)
            identities[role]=value if type(value) is str and value else None
        for role,ticker in identities.items():
            start,why=(None,reason1) if reason1 else price(first,ticker)
            end=None
            if start:
                end,why=(None,reason2) if reason2 else price(last,ticker,first[0])
            outcome="no_entry" if not start else "open" if not end else "priced"
            item=dict(interval=interval,role=role,symbol=ticker,status=outcome,reason=why,costs={})
            for bps in FEES:
                ledger=cash(start[0] if start else None,end[1] if end else None,bps)
                item["costs"][str(bps)]={key:money(v) for key,v in ledger.items()}
                values[interval,role,bps]=ledger["net"]
            output.append(item)
    tables={}
    for bps in FEES:
        fixed=[values[win,role,bps] for win in "abc" for role in FIXED]
        news=[values[win,"news",bps] for win in "abc"]
        control=[values[win,"control",bps] for win in "abc"]
        pairs=[a-b if a is not None and b is not None else None for a,b in zip(news,control)]
        tables[str(bps)]=dict(fixed=summary(fixed,12),news=summary(news,3),
                              control=summary(control,3),paired_difference=summary(pairs,3))
    counts={}
    for panel,roles in (("fixed",FIXED),("news",("news",)),("control",("control",))):
        rows=[item for item in output if item["role"] in roles]
        counts[panel]={key:sum(item["status"]==key for item in rows)
                       for key in ("no_entry","open","priced")}
    return dict(research_only=True,orders=0,capped_cash_usd=money(8),capped_entries=0,
                actual_fills=0,actual_charges=None,provided_slots=len(snapshots),
                first_failure_by_slot=failures,rows=output,counts=counts,diagnostics=tables)


def checked_files():
    """Only explicitly invoked after the operator releases the named snapshots."""
    insist(sha256((ARCHIVE/"Plan.md").read_bytes()).hexdigest()==PLAN,"changed plan")
    snapshots={}
    pins={}
    def unique(items):
        insist(len(items)==len(dict(items)),"duplicate key")
        return dict(items)
    for key in CLOCK:
        path=ARCHIVE/(key+".json")
        if path.is_file():
            raw=path.read_bytes()
            pins[key]=sha256(raw).hexdigest()
            snapshots[key]=json.loads(raw,parse_float=Decimal,object_pairs_hook=unique)
    return dict(check(snapshots),file_sha256=pins)


if __name__=="__main__":
    if sys.argv[1:]!=["--retained"]:
        raise SystemExit("Use --retained for the six retained files, or verify.py for fixtures")
    print(json.dumps(checked_files(),allow_nan=False,sort_keys=True))
