"""Independent archive and timeline checks. Offline and read-only."""
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
from fractions import Fraction as F
from pathlib import Path
from typing import NamedTuple


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ARCHIVE = LAB / "three_places"
FROM = date(2019,11,1)
TO = date(2026,11,30)
DAY = timedelta(days=1)
SYMBOLS = tuple("ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split())
UNIT = 10**8
DOLLAR = UNIT*UNIT*1000
CENT = DOLLAR//100
TRIO = ("BNB","BTC","ETH")


class Bar(NamedTuple):
    op: D
    hi: D
    lo: D
    cl: D
    volume: D


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def pinned(location,digest):
    data = location.read_bytes()
    require(hashlib.sha256(data).hexdigest()==digest,location.name)
    return data.decode("utf-8-sig")


def parse(day,row,support):
    require(row["date"]==day.isoformat(),"duplicate, missing or disordered bar")
    offset = (day-date(1970,1,1)).days * 86_400_000
    require(int(support["open_ms"])==offset and int(support["close_ms"])==offset+86_399_999,
            "wrong UTC interval")
    bar = Bar(*(D(row[k]) for k in ("open","high","low","close")),D(support["volume"]))
    require(all(v.is_finite() and v>0 for v in bar) and int(support["trades"])>0,"unsupported bar")
    require(bar.lo<=min(bar.op,bar.cl)<=max(bar.op,bar.cl)<=bar.hi,"OHLC mismatch")
    return bar


def market():
    pinned(HERE.parents[1]/"Contract.md","25eacf66798ad85f5db722012cd1af975622bafc6b4d33a6fc60f839915fe193")
    pinned(HERE.parent/"Plan.md","4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023")
    manifest = json.loads(pinned(ARCHIVE/"Source.json",
        "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"))
    require((TO-FROM).days+1==manifest["calendar_days"]==2587,"archive length")
    prices = {}
    for name in SYMBOLS:
        files = [f"{kind}/{name}.csv" for kind in ("prices","support")]
        rows,metadata = [csv.DictReader(io.StringIO(pinned(ARCHIVE/f,manifest["sources"][f]))) for f in files]
        bars = {}
        day = FROM
        for row,meta in zip(rows,metadata,strict=True):
            value = parse(day,row,meta)
            bars[day] = Bar(*(units(v) for v in value))
            day += DAY
        require(day==TO+DAY,"archive incomplete")
        prices[name] = bars
    require(sum(map(len,prices.values()))==manifest["price_rows"]==31044,"wrong observation count")
    rules = {}
    reference = json.loads(pinned(ARCHIVE/"Reference.json",manifest["sources"]["Reference.json"]))
    for row in reference["market"]:
        symbol = row["symbol"].removesuffix("USDT")
        size, = row["size"]
        value, = row["notional"]
        require(symbol not in rules and size["filterType"]=="LOT_SIZE","ambiguous reference")
        require(value["minNotional"]==manifest["minimum"][row["symbol"]],"inconsistent minimum")
        rules[symbol] = (units(D(size["minQty"])),units(D(size["maxQty"])),
                         units(D(size["stepSize"])),units(D(value["minNotional"]))*UNIT)
    require(set(rules)==set(SYMBOLS),"missing reference market")
    return prices,rules


def units(value):
    n = value*UNIT
    require(n==int(n),"unexpected data precision")
    return int(n)


def money(amount,scale=DOLLAR):
    with localcontext() as context:
        context.prec,context.rounding = 50,ROUND_HALF_EVEN
        return format(D(amount)/D(scale),".2f")


def begin(n):
    return date(2020+n//12,n%12+1,1)


def losses(closes):
    require(len(closes)==29,"unexpected signal span")
    return sum((F(a-b,a)**2 for a,b in zip(closes,closes[1:]) if a>b),F(0))


def decisions(prices, first):
    risk = {s:losses([bars[first-i*DAY].cl for i in range(29,0,-1)]) for s,bars in prices.items()}
    return {policy:tuple(sorted(sorted(risk,key=lambda s:(sign*risk[s],s))[:3]))
            for policy,sign in (("Quiet",1),("Loud",-1))}


def valid(quantity,price,volume,rule):
    minimum,maximum,step,notional = rule
    return (minimum<=quantity<=maximum and quantity%step==0
            and quantity*price>=notional and quantity*100<=volume)


def size(ticket,op,rate,step):
    return ticket//(op*(1000+rate)*step)*step


def replay(prices,rules,picks,span,strategy,budget,cost,skip=None):
    start = 0 if span=="Long" else 48
    rate = 2 if cost=="Base" else 5
    initial = budget*DOLLAR
    cash = high = previous = initial
    max_draw = F(0)
    fills = sales = refused = charges = 0
    positions = {}
    flow = Counter()
    changes = []
    for month in range(start,83):
        first = begin(month)
        last = begin(month+1)-DAY
        if strategy in ("Quiet","Loud"):
            selection = picks[month][strategy]
        elif strategy=="Fixed" or (strategy=="Hold" and month==start):
            selection = TRIO
        else:
            selection = ()
        # A single account. Set one batch limit from the free balance before the first debit.
        ticket = (cash//(10*CENT))*CENT
        for i in range(last.day):
            day = first+i*DAY
            if i==1:
                for s in selection:
                    if s==skip:
                        continue
                    op = prices[s][day].op
                    qty = size(ticket,op,rate,rules[s][2])
                    if not valid(qty,op,prices[s][first].volume,rules[s]):
                        refused+=1
                        continue
                    gross = qty*op
                    debit = gross*(1000+rate)
                    require(0<debit<=ticket<=cash and s not in positions,"unfunded or overlapping buy")
                    cash -= debit
                    flow[s] -= debit
                    positions[s] = qty
                    charges += gross*rate
                    fills += 1
            liquidate = day==last and (strategy!="Hold" or last==TO)
            wealth = cash
            for s,qty in sorted(positions.items()):
                px = prices[s][day].cl
                gross = qty*px
                credit = gross*(1000-rate)
                wealth += credit
                if liquidate:
                    require(valid(qty,px,prices[s][day-DAY].volume,rules[s]),("blocked exit",s,day))
                    cash += credit
                    flow[s] += credit
                    charges += gross*rate
                    sales += 1
                    fills += 1
            if liquidate:
                require(wealth==cash,"sale does not balance")
                positions.clear()
            high = max(high,wealth)
            if (high-wealth)*max_draw.denominator>high*max_draw.numerator:
                max_draw = F(high-wealth,high)
        changes.append(wealth-previous)
        previous = wealth
    require(not positions and fills==2*sales,"unresolved sale")
    require(sum(changes)==sum(flow.values())==cash-initial,"cash mismatch")
    state = "settled" if sales else ("cash_only" if strategy=="Cash" else "unfunded")
    result = dict(strategy=strategy,span=span,budget_usd=money(initial),cost=cost,
        months=len(changes),status=state,end_usd=money(cash),net_usd=money(cash-initial),
        monthly_net_usd=money(cash-initial,DOLLAR*len(changes)),first12_net_usd=money(sum(changes[:12])),
        fees_usd=money(charges),worst_month_usd=money(min(changes)),
        drawdown_pct=money(max_draw.numerator*100,max_draw.denominator),
        simulated_fills=fills,completed_sales=sales,refused=refused,loss_months=sum(v<0 for v in changes))
    return result,flow,changes


def calculate():
    prices,rules = market()
    picks = [decisions(prices,begin(n)) for n in range(83)]
    runs = {}
    for span in ("Long","Late"):
        for strategy in ("Quiet","Loud","Fixed","Hold","Cash"):
            for budget in (8,40_000):
                for cost in ("Base","Stress"):
                    key = span,strategy,budget,cost
                    runs[key] = replay(prices,rules,picks,*key)
    return runs,(prices,rules,picks)


def input_controls():
    stamp = date(1970,1,2)
    raw = dict(date="1970-01-02",open="1",low="1",high="3",close="3")
    meta = dict(open_ms="86400000",close_ms="172799999",volume="1",trades="1")
    require(parse(stamp,raw,meta)==Bar(D(1),D(3),D(1),D(3),D(1)),"valid endpoints")
    cases = 0
    for obj,field,bad in ((raw,"date","1970-01-03"),(raw,"open","0"),(raw,"close","NaN"),
                          (raw,"low","1.00001"),(raw,"high","2.99999"),(meta,"trades","0"),
                          (meta,"volume","0"),(meta,"open_ms","86399999"),(meta,"close_ms","172800000")):
        r,s = raw.copy(),meta.copy()
        (r if obj is raw else s)[field]=bad
        try:
            parse(stamp,r,s)
        except ValueError:
            cases+=1
        else:
            raise AssertionError("bad bar accepted")
    return cases
