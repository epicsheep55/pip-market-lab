"""Chronological PIP-240 Keep model, immutable signals, one purse, no external I/O."""
import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal as D, localcontext, ROUND_FLOOR, ROUND_HALF_EVEN
from pathlib import Path
import hashlib
import io
import json

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
REF=LAB/"teams/adaptive_cross"
CAP=D(40000)
DAY=timedelta(days=1)
FUNDS=("SPY","QQQ")
COINS=("BTC","ETH")
SYMS=FUNDS+COINS
ACTIVE=("Rotate","Split","NoSPY","NoQQQ","NoBTC","NoETH","NoCoins")
PASSIVE=("Cash","SPY","QQQ","Mix")
RATES={"Base":(D(".0005"),D(".002")),"Stress":(D(".002"),D(".005"))}
SPANS={"Long":0,"Late":48}
TINY=D("1e-30")


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_sources():
    assert sha(HERE/"Plan.md")=="34cf5742bceaf37e8caa5f8c9b5c48c91969c53a7b26f6d30bb72177b8cb60a5"
    assert sha(REF/"Sources.json")=="3a882ce4341ff80c5b19c8712c6551148de4b01f5310f79fe74483f103902a42"
    assert sha(REF/"Release.json")=="32bdf6468b4ffe0930e7a107ed4af7dc36ad9a1d7576a5bc6a5fd62deea034af"
    sources=json.loads((REF/"Sources.json").read_bytes())["inputs"]
    controls=json.loads((REF/"Release.json").read_bytes())
    assert controls["withheld"]==0
    for rel in ("Months.csv","Accounts.csv"):
        assert sha(REF/rel)==controls["files"][rel]
    assert len(sources)==6
    for rel, pin in sources.items():
        f=(REF/rel).resolve()
        assert f.is_relative_to(LAB) and sha(f)==pin


def read(file):
    with file.open(encoding="ascii",newline="") as fd:
        yield from csv.DictReader(fd, strict=True)


def valid(text):
    number=D(text)
    assert number.is_finite() and number>0
    return number


def calendar_data():
    check_sources()
    market=LAB/"three_places"
    stock={}
    sessions=defaultdict(list)
    for r in read(LAB/"multi_asset/Adjusted.csv"):
        dt=date.fromisoformat(r["Date"])
        assert dt.weekday()<5 and dt not in stock
        stock[dt]={s:valid(r[s]) for s in FUNDS}
        sessions[dt.replace(day=1)].append(dt)
    assert len(stock)==2902 and list(stock)==sorted(stock)
    assert min(stock)==date(2014,12,31) and max(stock)==date(2026,7,17)
    coins={}
    for s in COINS:
        prices=read(market/"prices"/(s+".csv"))
        support=read(market/"support"/(s+".csv"))
        expected=date(2019,11,1)
        data={}
        for r,q in zip(prices,support,strict=True):
            dt=date.fromisoformat(r["date"])
            assert dt==expected
            t=(dt-date(1970,1,1)).days*86_400_000
            assert int(q["open_ms"])==t and int(q["close_ms"])==t+86_399_999 and int(q["trades"])>0
            a,h,l,b=(valid(r[k]) for k in ("open","high","low","close"))
            assert l<=min(a,b)<=max(a,b)<=h
            data[dt]=(a,b,valid(q["volume"]))
            expected+=DAY
        assert expected==date(2026,12,1) and len(data)==2587
        coins[s]=data

    def mark(t):
        last=sessions[t.replace(day=1)][-1]
        assert 0<=(t-last).days<=4
        return dict(stock[last],**{s:coins[s][t][1] for s in COINS})

    def fill(t, terminal=False):
        fund_day=sessions[t.replace(day=1)][-1] if terminal else t
        coin_day=t if terminal else t+DAY
        px=dict(stock[fund_day],**{s:coins[s][coin_day][int(terminal)] for s in COINS})
        volume={s:coins[s][t-DAY][2] for s in COINS}
        return Fill(fund_day,coin_day,px,volume)

    blocks=[]
    for idx in range(78):
        m=date(2020+idx//12,1+idx%12,1)
        days=sessions[m]
        assert 17<=len(days)<=23
        end=(m+timedelta(days=32)).replace(day=1)-DAY
        before=mark(m-DAY)
        earlier=mark((m-DAY).replace(day=1)-DAY)
        win=leader(before,earlier)
        assert days[4]>days[0]+DAY and days[4]+DAY<days[-1]<=end
        blocks.append(Block(m.isoformat()[:7],win,before,fill(days[0]),fill(days[4]),fill(end,True)))
    return blocks


@dataclass
class Fill:
    stock:date
    coin:date
    price:dict
    volume:dict


@dataclass
class Block:
    month:str
    winner:str
    prior:dict
    first:Fill
    fifth:Fill
    last:Fill


def leader(new,old):
    return "SPY" if new["SPY"]*old["QQQ"]>=new["QQQ"]*old["SPY"] else "QQQ"


def targets(policy,winner):
    assert policy in ACTIVE
    w={s:D("0.1") for s in COINS}
    for s in FUNDS:
        w[s]=D(".4") if policy=="Split" else D(".8") if s==winner else D(0)
    omitted=COINS if policy=="NoCoins" else (policy[2:],) if policy.startswith("No") else ()
    for s in omitted:
        w[s]=D(0)
    assert 0<=sum(w.values())<=1
    return w


def down(amount, step=".01"):
    return amount.quantize(D(step),rounding=ROUND_FLOOR)


class Withheld(Exception):
    pass


def replay(span,policy,cost,history,capital=CAP):
    """Produce terminal proceeds only after all principal is sold and settled."""
    cash=previous=capital
    pending=fees=D(0)
    qty, basis, profits=({s:D(0) for s in SYMS} for _ in range(3))
    ledger=[]
    tickets=[]
    prefix=dict(span=span,policy=policy,cost=cost)
    rate={s:RATES[cost][int(s in COINS)] for s in SYMS}
    minimum_cash=capital

    def charge(s,value):
        return value*rate[s]+int(value>0 and s in FUNDS)

    def valuation(price):
        amounts={s:qty[s]*price[s] for s in SYMS}
        gross=cash+pending+sum(amounts.values())
        return gross,gross-sum(charge(s,v) for s,v in amounts.items())

    def action(s,event,leg,order):
        nonlocal cash,pending,fees,minimum_cash
        buy=leg=="Buy"
        if buy:
            assert pending==0
            budget=down(min(order,cash))
            if budget<10:
                return
            units=down((budget-int(s in FUNDS))/(event.price[s]*(1+rate[s])),"1e-8")
        else:
            units=order
        if not units:
            return
        assert units>0
        gross=units*event.price[s]
        fee=charge(s,gross)
        dt=event.coin if s in COINS else event.stock
        if s in COINS and (units>event.volume[s]/100 or gross<5):
            if buy:
                counts["refused"]+=1
                return
            raise Withheld(f"{dt} {s} {leg} unsupported")
        closed=0
        net=D(0)
        if buy:
            assert 0<gross+fee<=budget<=cash
            basis[s]+=gross+fee
            qty[s]+=units
            cash-=gross+fee
            minimum_cash=min(cash,minimum_cash)
            counts["buys"]+=1
        else:
            if gross<=fee:
                raise Withheld(f"{dt} {s} no positive proceeds")
            assert units<=qty[s]
            closed=int(units==qty[s])
            released=basis[s] if closed else basis[s]*units/qty[s]
            basis[s]-=released
            qty[s]-=units
            pending+=gross-fee
            net=gross-fee-released
            profits[s]+=net
            counts["sales"]+=1
            counts["closures"]+=closed
        fees+=fee
        assert min(cash,pending,*qty.values(),*basis.values())>=0
        assert abs(cash+pending+sum(basis.values())-sum(profits.values())-capital)<TINY
        assert all(bool(qty[a])==bool(basis[a]) for a in SYMS)
        assert not tickets or tickets[-1]["day"]<=dt.isoformat()
        tickets.append(dict(prefix,month=b.month,day=dt.isoformat(),leg=leg,name=s,units=units,
                            gross=gross,charge=fee,realized=net,closed=closed,settled_cash=cash,pending=pending))

    for i,b in enumerate(history):
        counts=dict(buys=0,sales=0,closures=0,refused=0)
        aim=targets(policy,b.winner)
        gross,_=valuation(b.prior)
        buy={}
        sell={}
        for s in SYMS:
            delta=gross*aim[s]-qty[s]*b.prior[s]
            buy[s]=delta if delta>=10 else D(0)
            sell[s]=qty[s] if not aim[s] else down(-delta/b.prior[s],"1e-8") if delta<=-10 else D(0)
            assert not (sell[s] and buy[s])
        for s in SYMS:
            action(s,b.first,"Sell",sell[s])
        entry=b.fifth if i else b.first
        assert not pending or entry.stock>b.first.coin
        cash+=pending
        pending=D(0)
        for s in FUNDS:
            action(s,entry,"Buy",buy[s])
        limit=valuation(entry.price)[0]*D(".1")
        for s in COINS:
            remaining=max(D(0),limit-qty[s]*entry.price[s])
            original=qty[s]
            action(s,entry,"Buy",min(remaining,buy[s]))
            if qty[s]!=original:
                assert qty[s]*entry.price[s]+tickets[-1]["charge"]<=limit
        end=valuation(b.last.price)[1]
        if i==len(history)-1:
            for s in SYMS:
                action(s,b.last,"End",qty[s])
            cash+=pending
            pending=D(0)
            assert abs(cash-end)<TINY and not any(qty.values())
            end=cash
        ledger.append(dict(prefix,month=b.month,winner=b.winner,liquid=end,change=end-previous,
                           cash=cash,basis=sum(basis.values()),realized=sum(profits.values()),fees=fees,**counts))
        previous=end
    assert abs(cash-capital-sum(profits.values()))<TINY
    return ledger,tickets,profits,minimum_cash

def format_rows(rows):
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k:format(v,".8f" if k=="units" else ".12f") if isinstance(v,D) else v
                         for k,v in row.items()})
    return buf.getvalue()


def compute():
    with localcontext() as context:
        context.prec=50
        context.rounding=ROUND_HALF_EVEN
        blocks=calendar_data()
        assert leader({"QQQ":1,"SPY":1},{"QQQ":2,"SPY":2})=="SPY"
        assert targets("NoQQQ","QQQ")=={"SPY":0,"QQQ":0,"BTC":D(".1"),"ETH":D(".1")}
        assert targets("NoCoins","SPY")=={"SPY":D(".8"),"QQQ":0,"BTC":0,"ETH":0}
        paths={}
        small=0
        rejected={}
        for span,offset in SPANS.items():
            history=blocks[offset:]
            assert len(history)==(78 if span=="Long" else 30)
            for cost in RATES:
                for policy in ACTIVE:
                    key=(span,policy,cost)
                    tiny,tickets,_,_=replay(*key,history,D(8))
                    assert not tickets and all(t["cash"]==t["liquid"]==8 for t in tiny)
                    small+=1
                    try:
                        paths[key]=replay(*key,history)
                    except Withheld as exc:
                        rejected["/".join(key)]=str(exc)
        files={"Months.csv":format_rows([r for m,_,_,_ in paths.values() for r in m]),
               "Trades.csv":format_rows([r for _,t,_,_ in paths.values() for r in t]),
               "Holds.json":json.dumps(dict(account_holds=rejected,small_unfunded_paths=small),
                                       sort_keys=True,indent=2)+"\n"}
        return files,paths

