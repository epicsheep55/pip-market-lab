"""PIP-175. New sizing engine using the PIP-173 local price reader and the original Keep phase order."""
from collections import Counter
from datetime import date,timedelta
from fractions import Fraction
import importlib.util
from seal import HERE, SOURCE, PIN, freeze, load, need

DAY = timedelta(days=1)
WINDOWS = {"early":(date(2020,1,1),date(2023,12,31)),
           "later":(date(2024,1,1),date(2026,11,30))}
FEES = {"standard":(20,3100),"stress":(50,6200)}
MODES = ("Fixed62","Fixed42","Flexible")
INITIAL,CAP,LARGE,SMALL,CENT = 8_000_000,820_000,620_000,420_000,10_000


def source():
    freeze()
    spec = importlib.util.spec_from_file_location("pip173_prices",SOURCE/"prices.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    px,h = reader.read("check")
    need(h==PIN,"Price seal")
    floors = {r["symbol"].removesuffix("USDT"):int(Fraction(r["notional"][0]["minNotional"])*1_000_000)
              for r in load(SOURCE/"Reference.json")["market"] if r["notional"][0]["applyMinToMarket"]}
    need(set(px)==set(floors) and min(floors.values())>LARGE,"Market coverage")
    return px,floors


def allowance(mode,settled,free,fixed):
    need(mode in MODES and free>=0 and settled>=free,"Sizing inputs")
    limit = min(CAP,settled//10,free)
    cents = max(0,min(LARGE,((limit-2*fixed)//CENT)*CENT))
    order = LARGE if mode=="Fixed62" else SMALL if mode=="Fixed42" else cents
    return (order if SMALL<=order<=cents else 0),limit


def fill(stake,num,den,cost,haircut):
    bps,fixed = FEES[cost]
    raw = stake*num
    gross = raw//den-stake
    credit = raw*(10_000-bps)**2*(10_000-haircut)//(den*10**12)
    return gross,credit-stake-2*fixed,credit


def rank(px,names,day):
    recent,old = day-2*DAY,day-30*DAY
    ratios = {t:Fraction(px[t][recent].c,px[t][old].c) for t in names}
    return sorted([t for t in ratios if ratios[t]>1],key=lambda t:(-ratios[t],t))


def dates(window):
    a,b = WINDOWS[window]
    return [a+i*DAY for i in range(1+(b-a).days)]


def run(px,floors,window,cost,mode,excluded="",haircut=0):
    key = dict(window=window,cost=cost,mode=mode,excluded=excluded,haircut=haircut)
    days = dates(window)
    names = sorted(set(px)-{excluded})
    fixed = FEES[cost][1]
    daily,orders,refusals,decisions = [],[],[],[]
    cash = capital = peak = INITIAL
    worst_usd = 0
    decline = Fraction()
    high_day = peak_day = trough = days[0]
    lots = {}
    max_open = held_days = lot_days = 0

    def sell(t,phase,num,den):
        nonlocal cash,capital
        lot = lots.pop(t)
        gross,net,credit = fill(lot["stake"],num,den,cost,haircut)
        cash += credit
        capital += net
        closed.add(t)
        need(cash+sum(x["stake"]+2*fixed for x in lots.values())==capital,"Sale funding")
        orders.append(dict(**key,ticker=t,entry=str(lot["day"]),exit=str(day),reason=phase,
                    stake=lot["stake"],gross=gross,net=net,cash=cash,costs=gross-net,
                    fixed=2*fixed,credit=credit,realized=capital,sequence=len(orders)+1,
                    elapsed=(day-lot["day"]).days,entry_free=lot["cash"],
                    entry_settled=lot["settled"],limit=lot["limit"],num=num,den=den,
                    floor=floors[t],buy_below=int(lot["stake"]<floors[t]),
                    sale_below=int(gross+lot["stake"]<floors[t])))

    for day in days:
        closed=set()
        for t in sorted(lots):
            open_px = px[t][day].o
            if open_px*100<=lots[t]["price"]*85:
                sell(t,"gap",open_px,lots[t]["price"])
        if day.weekday()==0 and (days[-1]-day).days>=6:
            rising = rank(px,names,day)
            for t in sorted(lots):
                if t not in rising[:5]:
                    sell(t,"rank",px[t][day].o,lots[t]["price"])
            if 2*len(rising)>=len(names):
                for t in rising[:3]:
                    if len(lots)==3:
                        break
                    if t in lots or t in closed:
                        continue
                    stake,limit = allowance(mode,capital,cash,fixed)
                    if not stake:
                        minimum = (LARGE if mode=="Fixed62" else SMALL)+2*fixed
                        refusals.append(dict(**key,date=str(day),ticker=t,free=cash,settled=capital,
                            required=minimum,limit=capital//10,available=limit,short=minimum-limit,
                            positions=len(lots)))
                        continue
                    debit = stake+2*fixed
                    need(debit<=min(cash,CAP,capital//10) and SMALL<=stake<=LARGE and
                         stake%CENT==0 and t not in lots,"Admission")
                    lots[t] = dict(day=day,price=px[t][day].o,stake=stake,cash=cash,settled=capital,limit=limit)
                    cash -= debit
            decisions.append(dict(**key,date=str(day),known_close=str(day-2*DAY),
                    positive=len(rising),top3=" ".join(rising[:3]),open_after=" ".join(sorted(lots))))
        max_open = max(max_open,len(lots))
        held_days += int(bool(lots))
        lot_days += len(lots)
        for t in sorted(lots):
            if px[t][day].l*100<=85*lots[t]["price"]:
                sell(t,"stop",85,100)
        if day==days[-1]:
            for t in sorted(lots):
                sell(t,"end",px[t][day].c,lots[t]["price"])
        need(len(lots)<=3 and cash>=0 and cash+sum(x["stake"]+2*fixed for x in lots.values())==capital,
             "Daily cash identity")
        equity=cash+sum(fill(lot["stake"],px[t][day].c,lot["price"],cost,haircut)[2]
                        for t,lot in lots.items())
        if equity>=peak:
            peak,high_day = equity,day
        draw = peak-equity
        worst_usd=max(worst_usd,draw)
        if draw*decline.denominator>decline.numerator*peak:
            decline,peak_day,trough = Fraction(draw,peak),high_day,day
        daily.append(dict(**key,date=str(day),positions=len(lots),cash=cash,settled=capital,
                          equity=equity,high=peak,draw=draw))

    def total(field):
        return sum(s[field] for s in orders)
    annual = {str(k):0 for k in range(days[0].year,days[-1].year+1)}
    assets = Counter()
    for r in orders:
        annual[r["exit"][:4]]+=r["net"]
        assets[r["ticker"]]+=r["net"]
    max_sale=max(orders,key=lambda s:s["net"],default={})
    prior_peak=daily[(peak_day-days[0]).days]["high"]
    recovered=next((r["date"] for r in daily if r["date"]>str(trough) and r["equity"]>=prior_peak),None)
    outlay = total("stake")+total("fixed")
    need(not lots and cash==capital==INITIAL+total("credit")-outlay==INITIAL+total("net") and
         total("gross")-total("costs")==total("net"),"Closing identity")
    summary = dict(**key,sales=len(orders),wins=sum(r["net"]>0 for r in orders),
            gross=total("gross"),net=total("net"),fees=total("costs"),fixed=total("fixed"),final=capital,
            rejected=len(refusals),denied_days=len({r["date"] for r in refusals}),
            stops=sum(r["reason"] in ("gap","stop") for r in orders),
            without_best=total("net")-max(0,max_sale.get("net",0)),
            without_year=total("net")-max(0,*annual.values()),
            max_positions=max_open,held_days=held_days,lot_days=lot_days,peak=peak,
            worst_usd_micro=worst_usd,drawdown_pct=round(float(100*decline),9),
            from_peak=str(peak_day),trough=str(trough),recovery=recovered if decline else None,missing=0,
            min_stake=min((r["stake"] for r in orders),default=None),
            max_stake=max((r["stake"] for r in orders),default=None),
            below62=sum(r["stake"]<LARGE for r in orders),outlay=outlay,credited=total("credit"),
            variable_drag=total("costs")-total("fixed"),reviews=len(decisions),
            first_refusal=refusals[0]["date"] if refusals else None,
            last_refusal=refusals[-1]["date"] if refusals else None,
            best_net=max_sale.get("net"),best_symbol=max_sale.get("ticker"),best_exit=max_sale.get("exit"),
            buy_below=total("buy_below"),sale_below=total("sale_below"),
            gap_stops=sum(r["reason"]=="gap" for r in orders),
            beyond_stop=sum(r["net"]*100 < -15*r["stake"] for r in orders))
    return summary,orders,refusals,daily,decisions,annual,dict(assets)


def passive(px,window,cost,haircut,stake):
    days = dates(window)
    start=next(d for d in days if d.weekday()==0)
    end=days[-1]
    parts=[fill(stake,px[t][end].c,px[t][start].o,cost,haircut) for t in ("BTC","ETH","BNB")]
    gain=sum(s[1] for s in parts)
    return dict(window=window,cost=cost,haircut=haircut,stake=stake,entry=str(start),exit=str(end),
                gross=sum(s[0] for s in parts),net=gain,final=INITIAL+gain)
