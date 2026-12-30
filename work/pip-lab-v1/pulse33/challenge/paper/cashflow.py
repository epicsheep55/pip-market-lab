"""Offline arithmetic referee. Only accepts already captured, sanitized, pinned price bytes."""
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as F
from hashlib import sha256
from typing import NamedTuple
import json
import re

PLAN="ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030"
RULES="5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6"
CAPTURE="652b1e2ed2d5af77223b71c67f73f3f91da59277d54cff4541e4760027bc96cf"
SYMBOLS=tuple("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
ROSTER=tuple(sorted(SYMBOLS+("TEVA","SPY","VNQ")))
N=10**9
MICRO=10**6
CLOCK=re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:[.](\d{1,9}))?(?:Z|[+]00:00)",re.ASCII)


class Missing(ValueError):
    pass


def need(ok,reason):
    if not ok:
        raise Missing(reason)


def utc_ns(t):
    hit=CLOCK.fullmatch(t) if type(t) is str else None
    need(hit,"timestamp")
    try:
        value=datetime.fromisoformat(hit[1]).replace(tzinfo=timezone.utc)
        sec=int((value-datetime(1970,1,1,tzinfo=timezone.utc)).total_seconds())
    except ValueError as ex:
        raise Missing("timestamp") from ex
    return sec*N+int((hit[2] or "").ljust(9,"0"))


def decimal(x):
    """Six decimal places, never used as state."""
    x=F(x)
    with localcontext() as ctx:
        ctx.prec=90
        v=(D(x.numerator)/D(x.denominator)).quantize(D(".000001"),rounding=ROUND_HALF_EVEN)
    need(round(x*MICRO)==int(v*MICRO),"decimal display")
    return format(v if v else D(0),".6f")


def price(x):
    need(type(x) in (D,int),"price type")
    z=D(x)
    need(z.is_finite() and D(".000001")<=z<=D("10000000") and z.as_tuple().exponent>=-10,"price domain")
    return F(z)


def unique(pairs):
    need(len(dict(pairs))==len(pairs),"duplicate")
    return dict(pairs)


def reject(_):
    raise Missing("nonfinite")


class Quote(NamedTuple):
    ticker:str
    stamp:str
    mid:F
    ask:F
    bid:F
    a_size:int
    b_size:int
    spread_bp:F


class Packet(NamedTuple):
    mode:str
    digest:str
    receipt:str
    quotes:dict
    missing:dict
    news_withheld:bool


def quote(name,raw,seen):
    need(name in SYMBOLS and type(raw) is dict,"missing or off roster")
    for k,v in {"S":name,"symbol":name,"currency":"USD","primary":"XNAS","feed":"iex","venue":"IEX","country":"US"}.items():
        need(raw.get(k,v)==v,"identity")
    need(raw.get("ax")==raw.get("bx")=="V" and raw.get("z")=="C" and raw.get("c")==["R"],"venue or condition")
    stamp=raw.get("t")
    need(0<=seen-utc_ns(stamp)<=5*N,"quote age")
    ask,bid=price(raw.get("ap")),price(raw.get("bp"))
    need(ask>bid,"locked or crossed")
    mid=(bid+ask)/2
    spread=10000*(ask-bid)/mid
    need(spread<=25,"wide")
    a,b=raw.get("as"),raw.get("bs")
    need(all(type(v)is int and 1<=v<=10**9 for v in (a,b)),"missing displayed size")
    return Quote(name,stamp,mid,ask,bid,a,b,spread)


def packet(raw,expected,mode,reader=CAPTURE):
    need(type(raw)is bytes and 2<=len(raw)<=2_000_000 and sha256(raw).hexdigest()==expected,"packet hash")
    try:
        obj=json.loads(raw.decode("utf-8"),parse_float=D,parse_constant=reject,object_pairs_hook=unique)
    except (UnicodeError,json.JSONDecodeError) as ex:
        raise Missing("packet decoding") from ex
    need(type(obj)is dict and mode in ("entry","exit") and obj.get("mode")==mode,"phase")
    need(obj.get("research_only") is True and type(obj.get("orders")) is int and obj["orders"]==0,"research")
    need("unavailable" not in obj and obj.get("in_window") is True,"capture unavailable")
    need(obj.get("plan_sha256")==PLAN and obj.get("quote_rules_sha256")==RULES and obj.get("reader_sha256")==reader,"rule digest")
    need(obj.get("symbols")==list(ROSTER) and obj.get("feed")=="iex" and obj.get("currency")=="USD"
         and obj.get("server")=="Alpaca Trading Paper","market")
    t0=utc_ns("2026-12-30T17:"+("38" if mode=="entry" else "53")+":00Z")
    started,clock,server,before,seen=[utc_ns(obj.get(k)) for k in ("started","clock_seen","clock_utc","quote_start","quote_seen")]
    need(t0<=started<=clock<=before<=seen<t0+120*N,"window")
    need(obj.get("is_open") is True and abs(server-clock)<=30*N,"provider clock")
    news_withheld=True
    if mode=="entry":
        news=obj.get("news_page")
        news_withheld=(type(news)is not dict or news.get("more") is not False or
            type(news.get("news"))is not list or len(news["news"])>=50)
        try:
            news_withheld=news_withheld or not clock<=utc_ns(obj.get("news_seen"))<=before
        except Missing:
            news_withheld=True
    page=obj.get("quote_page")
    need(type(page)is dict and set(page)=={"quotes"} and type(page["quotes"])is dict
         and set(page["quotes"])<=set(ROSTER),"quote page")
    quotes={}
    missing={}
    for s in SYMBOLS:
        try:
            quotes[s]=quote(s,page["quotes"].get(s),seen)
        except Missing as why:
            missing[s]=str(why)
    return Packet(mode,expected,obj["quote_seen"],quotes,missing,news_withheld)


class Fixed(NamedTuple):
    group:str
    symbol:str|None
    kind:str
    bps:int
    initial:int
    price:Quote|None
    quantity:F
    gross:F
    fee:F
    spare:F
    status:str


class Opening(NamedTuple):
    digest:str
    receipt:str
    rows:tuple
    count:int
    synthetic:bool


def fix(pkt,all_name,news_name,*,synthetic):
    """Consume externally adjudicated selection. Never accept an exit packet here."""
    need(type(synthetic)is bool and pkt.mode=="entry","entry or label")
    narrow=min(pkt.quotes,key=lambda s:(pkt.quotes[s].spread_bp,s)) if pkt.quotes else None
    need(all_name==narrow,"all-stock entry differs")
    need(news_name is None or (not pkt.news_withheld and news_name in pkt.quotes),"news unavailable")
    rows=[]
    for group,s in (("all",all_name),("news",news_name)):
        p=pkt.quotes.get(s)
        for bps in (5,20):
            for kind,start in (("capped",8),("dollar",8),("large",40000)):
                q=F(0)
                if p is None:
                    status="no selection"
                elif kind=="capped":
                    status="blocked below $1"
                elif kind=="dollar":
                    status="open"
                    q=1/p.ask
                    if q>p.a_size:
                        q=F(0)
                        status="insufficient ask"
                else:
                    full=(3900*MICRO)//p.ask
                    q=min(F(p.a_size),F(full,MICRO))
                    need(q*p.ask<=3900 and (q==p.a_size or (q+F(1,MICRO))*p.ask>3900),"quantity rounding")
                    status="open"
                    if q*p.ask<1:
                        q=F(0)
                        status="blocked below $1"
                gross=q*p.ask if q else F(0)
                fee=gross*bps/10000
                spare=start-gross-fee
                need(spare>=0 and (q==0 or (q<=p.a_size and gross>=1)),"funding")
                if kind=="dollar" and q:
                    need(gross==1,"notional")
                rows.append(Fixed(group,s,kind,bps,start,p,q,gross,fee,spare,status))
    need(len(rows)==12,"path count")
    return Opening(pkt.digest,pkt.receipt,tuple(rows),len(pkt.quotes),synthetic)


def opening_receipt(opened):
    def summary(a):
        p=a.price
        return dict(group=a.group,symbol=a.symbol,kind=a.kind,bps=a.bps,status=a.status,
            quantity_exact=str(a.quantity),quantity_display=decimal(a.quantity),
            source_utc=p.stamp if p else None,ask_exact=str(p.ask) if p else None,
            bid_exact=str(p.bid) if p else None,ask_size=p.a_size if p else None,
            initial_usd=decimal(a.initial),gross_usd=decimal(a.gross),fee_usd=decimal(a.fee),
            free_usd=decimal(a.spare),debit_usd=decimal(a.gross+a.fee))
    return dict(research_only=True,orders=0,synthetic=opened.synthetic,entry_sha256=opened.digest,
        quote_seen=opened.receipt,eligible=opened.count,
        same_selection=opened.rows[0].symbol is not None and opened.rows[0].symbol==opened.rows[-1].symbol,
        rows=[summary(r) for r in opened.rows])


def seal(opened):
    return sha256(json.dumps(opening_receipt(opened),sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()


def finish(opened,expected,closing=None,*,unavailable="missing exit"):
    """Require independent opening seal. An unavailable packet or bid cannot imply a sale."""
    need(seal(opened)==expected,"opening seal")
    need(closing is None or closing.mode=="exit","exit phase")
    rows=[]
    for a,before in zip(opened.rows,opening_receipt(opened)["rows"],strict=True):
        start=a.initial
        q=a.quantity
        out=dict(**before,cash_only_usd=decimal(start),no_exposure_usd=decimal(start),
            end_usd=None,net_usd=None,closed=False,exit_quote_utc=None,sale_gross_usd=None,sale_fee_usd=None,
            sale_credit_usd=None,mid_move_usd=None,mid_control_end_usd=None,crossing_usd=None,costs_usd=None,
            open_quantity_exact=str(q),contribution_usd=None)
        rows.append(out)
        if not q:
            if a.status!="no selection":
                out.update(end_usd=decimal(start),net_usd=decimal(0))
            continue
        if closing is None:
            out["status"]=unavailable
            continue
        gap=utc_ns(closing.receipt)-utc_ns(opened.receipt)
        if not 13*60*N<=gap<=17*60*N:
            out["status"]="observation spacing"
            continue
        if a.symbol not in closing.quotes:
            out["status"]="unpriced: "+closing.missing.get(a.symbol,"missing bid")
            continue
        exit=closing.quotes[a.symbol]
        out["exit_quote_utc"]=exit.stamp
        if utc_ns(exit.stamp)<=utc_ns(a.price.stamp):
            out["status"]="quote not newer"
            continue
        if exit.b_size<q:
            out["status"]="insufficient bid"
            continue
        gross=q*exit.bid
        fee=gross*a.bps/10000
        credit=gross-fee
        end=a.spare+credit
        gain=end-start
        mid=q*(exit.mid-a.price.mid)
        crossing=q*((a.price.ask-a.price.mid)+(exit.mid-exit.bid))
        cost=fee+a.fee
        need(a.gross+a.fee+a.spare==start and credit+fee==gross,"cash ledger")
        need(gain==mid-crossing-cost==q*(exit.bid-a.price.ask)-cost,"contribution")
        need(mid>gain and end>0 and crossing>0 and cost>0,"controls")
        break_even=a.price.ask*F(10000+a.bps,10000-a.bps)
        need((gain>=0)==(exit.bid>=break_even),"price threshold")
        out.update(status="simulated complete",end_usd=decimal(end),net_usd=decimal(gain),net_exact=str(gain),
            contribution_usd=decimal(gain),closed=True,sale_gross_usd=decimal(gross),sale_fee_usd=decimal(fee),
            sale_credit_usd=decimal(credit),exit_bid_exact=str(exit.bid),exit_ask_exact=str(exit.ask),
            bid_size=exit.b_size,mid_move_usd=decimal(mid),mid_control_end_usd=decimal(start+mid),
            crossing_usd=decimal(crossing),costs_usd=decimal(cost),open_quantity_exact="0",
            break_even_bid_exact=str(break_even),positive=gain>0)
    return dict(research_only=True,orders=0,synthetic=opened.synthetic,opening_seal=expected,
        entry_sha256=opened.digest,exit_sha256=closing.digest if closing else None,
        entry_seen=opened.receipt,exit_seen=closing.receipt if closing else None,
        completed=sum(r["closed"] for r in rows),outstanding=sum(r["open_quantity_exact"]!="0" for r in rows),
        missing_selection=sum(r["status"]=="no selection" for r in rows),withdrawn_usd="0.000000",rows=rows)
