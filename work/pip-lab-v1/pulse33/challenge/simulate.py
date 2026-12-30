"""Private retrospective simulation only. One balance per alternative, no orders or writes."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D, localcontext, ROUND_FLOOR, ROUND_HALF_EVEN
from hashlib import sha256
from pathlib import Path
import calendar
import csv
import json

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ARCHIVE = LAB / "teams/adaptive_cross"
PLAN = "d7460d9844e791ff275ed8ee53f129996a8f764cce2e340f67eb92aa77a32a55"
SOURCES = "3a882ce4341ff80c5b19c8712c6551148de4b01f5310f79fe74483f103902a42"
FUNDS = ("SPY","QQQ")
COINS = ("BTC","ETH")
WEIGHTS = dict(zip(FUNDS+COINS, map(D,(".4",".4",".1",".1")),strict=True))
FEES = {"Base":(D(".0005"),D(".002")), "Stress":(D(".002"),D(".005"))}
POLICIES = ("Guard","Monthly","Lock","Stop","Hold","Cash")
STARTS = (2020,2024)
DAY = timedelta(days=1)
CENT = D(".01")
GRID = D(".00000001")
ZERO = D(0)
EPS = D("1e-35")


class Incomplete(ValueError):
    """Refuse to convert unavailable or inconsistent evidence into a cash result."""


def need(ok, message):
    if not ok:
        raise Incomplete(message)


def money(n):
    return format(n, ".2f")


def floor(n, grid=CENT):
    return n.quantize(grid,rounding=ROUND_FLOOR)


def rows(path):
    with path.open(encoding="ascii",newline="") as f:
        yield from csv.DictReader(f,strict=True)


def positive(s):
    d=D(s)
    need(d.is_finite() and d>0,"Unusable input")
    return d


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def read_inputs():
    pins=ARCHIVE/"Sources.json"
    need(digest(HERE/"Plan.md")==PLAN and digest(pins)==SOURCES, "Plan or source list changed")
    items=json.loads(pins.read_bytes())["inputs"]
    need(len(items)==6,"Input membership")
    for name,pin in items.items():
        f=(ARCHIVE/name).resolve()
        need(f.is_relative_to(LAB) and f.is_file() and digest(f)==pin, "Source drift")
    funds={}
    for row in rows(LAB/"multi_asset/Adjusted.csv"):
        d=date.fromisoformat(row["Date"])
        need(d.weekday()<5 and d not in funds,"Stock date conflict")
        funds[d]={s:positive(row[s]) for s in FUNDS}
    need(list(funds)==sorted(funds) and len(funds)==2902,"Stock calendar")
    coins={}
    for sym in COINS:
        base=LAB/"three_places"
        series={}
        expected=date(2019,11,1)
        for p,a in zip(rows(base/"prices"/(sym+".csv")),rows(base/"support"/(sym+".csv")),strict=True):
            day=date.fromisoformat(p["date"])
            ms=(day-date(1970,1,1)).days*86400000
            need(day==expected and int(a["open_ms"])==ms and int(a["close_ms"])==ms+86399999
                 and int(a["trades"])>0,"Coin dates or activity")
            start,end,low,high=[positive(p[k]) for k in ("open","close","low","high")]
            need(low<=min(start,end)<=max(start,end)<=high,"Coin range")
            series[day]=(start,end,positive(a["volume"]))
            expected+=DAY
        need(expected==date(2026,12,1) and len(series)==2587,"Coin calendar")
        coins[sym]=series
    return funds,coins


def panel(funds,coins):
    sessions=defaultdict(list)
    for d in funds:
        sessions[d.year,d.month].append(d)
    months=[]
    for i in range(78):
        y,m=2020+i//12,1+i%12
        dates=sessions[y,m]
        need(17<=len(dates)<=23 and dates==sorted(set(dates)),"Stock session count")
        fifth,last=dates[4],dates[-1]
        end=date(y,m,calendar.monthrange(y,m)[1])
        need(fifth+DAY<last<=end and (end-last).days<=4,"Month chronology")
        if months:
            need(fifth>months[-1]["coin_out"],"Settlement timing")
        try:
            buy=dict(funds[fifth])
            sell=dict(funds[last])
            volume={}
            for s in COINS:
                buy[s]=coins[s][fifth+DAY][0]
                sell[s]=coins[s][end][1]
                volume[s]=(coins[s][fifth-DAY][2],coins[s][end-DAY][2])
            need(all(v.is_finite() and v>0 for v in [*buy.values(),*sell.values(),
                 *(u for pair in volume.values() for u in pair)]) and set(buy)==set(sell)==set(WEIGHTS),
                 "Invalid execution or support")
        except KeyError as exc:
            raise Incomplete("Missing execution or support") from exc
        months.append(dict(month=f"{y}-{m:02d}",fund_in=fifth,coin_in=fifth+DAY,
                           fund_out=last,coin_out=end,buy=buy,sell=sell,volume=volume))
    return months


def protect(policy,initial,q,peak,core,stopped):
    need(q>=core>=0 and peak>=initial,"Invalid settlement")
    if policy in ("Guard","Lock"):
        core=max(core,floor(max(ZERO,q-initial)/2))
    peak=max(q,peak)
    stopped=stopped or (policy in ("Guard","Stop") and q<=peak*D(".80"))
    need(core<=q,"Locked cash spent")
    return peak,core,stopped


def simulate(history,budget,cost,policy,step=GRID):
    need(policy in POLICIES and cost in FEES and budget in (8,40000),"Case")
    initial=D(budget)
    cash=peak=last=initial
    core=fees=worst_drop=ZERO
    holdings={}
    stop=None
    ledger=[]
    buys=sales=small=0
    def fee(sym,value):
        return D(sym in FUNDS)+value*FEES[cost][int(sym in COINS)]
    for i,tick in enumerate(history):
        month=tick["month"]
        start_core=core
        active=policy!="Cash" and stop is None and (policy!="Hold" or i==0)
        entries=exits=misses=0
        before_fees=fees
        if active:
            need(not holdings,"Unsettled inventory")
            free=cash-core
            caps={s:floor(free*w) for s,w in WEIGHTS.items()}
            need(sum(caps.values())<=free,"Double allocation")
            for sym,budget_cap in caps.items():
                if budget_cap<10:
                    misses+=1
                    continue
                price=tick["buy"][sym]
                rate=FEES[cost][int(sym in COINS)]
                units=floor((budget_cap-D(sym in FUNDS))/(price*(1+rate)),step)
                gross=price*units
                charge=fee(sym,gross)
                need(units>0 and gross+charge<=budget_cap,"Entry overspent")
                if sym in COINS:
                    need(gross>=5 and units*100<=tick["volume"][sym][0],"Unsupported entry")
                cash-=gross+charge
                fees+=charge
                holdings[sym]=units
                entries+=1
            need(cash>=core,"Reserve invaded")
        mark=cash
        exit_fee=ZERO
        for sym,units in holdings.items():
            gross=units*tick["sell"][sym]
            charge=fee(sym,gross)
            need(gross>charge,"Unsupported sale")
            if sym in COINS:
                need(gross>=5 and units*100<=tick["volume"][sym][1],"Unsupported exit")
            mark+=gross-charge
            exit_fee+=charge
        # Full close only. Values are not available to any earlier purchase.
        if policy!="Hold" or i==len(history)-1:
            cash=mark
            fees+=exit_fee
            exits=len(holdings)
            holdings.clear()
        prior_peak=peak
        peak,core,stopped=protect(policy,initial,mark,peak,core,stop is not None)
        if stopped and stop is None:
            stop=month
        dd=1-mark/peak
        worst_drop=max(worst_drop,dd)
        need(cash>=core>=start_core and peak>=prior_peak and cash<=mark,"Budget")
        if stop and stop!=month:
            need(not entries and not exits and mark==last,"Unauthorized restart")
        ledger.append(dict(month=month,after_cost=mark,settled=cash,change=mark-last,core=core,
                           growth_cash=cash-core,locked_step=core-start_core,peak=peak,drawdown=dd,
                           fees=fees-before_fees,buys=entries,sales=exits,skipped=misses))
        last=mark
        buys+=entries
        sales+=exits
        small+=misses
    need(not holdings and buys==sales and abs(sum(x["change"] for x in ledger)+initial-cash)<EPS,
         "Terminal reconciliation")
    need(abs(sum(x["fees"] for x in ledger)-fees)<EPS,"Costs")
    need(len(ledger)>12 and ledger[-1]["settled"]==cash,"Horizon")
    worst=min(ledger,key=lambda x:x["change"])
    first=ledger[11]["after_cost"]-initial
    n=len(history)
    net=cash-initial
    result=dict(start=history[0]["month"],end=history[-1]["month"],months=n,budget_usd=budget,
                cost=cost,policy=policy,status="modeled",terminal_usd=money(cash),net_usd=money(net),
                monthly_net_usd=money(net/n),core_usd=money(core),outside_core_usd=money(cash-core),
                drawdown_pct=format(worst_drop*100,".4f"),stop_month=stop,
                fees_usd=money(fees),simulated_buys=buys,simulated_sales=sales,
                below_minimum=small,missing=0,withdrawals_usd="0.00",first12_net_usd=money(first),
                later_monthly_net_usd=money((net-first)/(n-12)),losing_months=sum(x["change"]<0 for x in ledger),
                months_ge_4000=sum(x["change"]>=4000 for x in ledger),
                worst_month=worst["month"] if worst["change"]<0 else None,
                worst_net_usd=money(min(ZERO,worst["change"])))
    if budget==40000 and policy=="Guard":
        result["yearly"]=[dict(start=ledger[j]["month"],months=len(ledger[j:j+12]),
                          net_usd=money(sum(x["change"] for x in ledger[j:j+12]))) for j in range(0,n,12)]
    return result,ledger


def build():
    with localcontext() as c:
        c.prec=52
        c.rounding=ROUND_HALF_EVEN
        panels=panel(*read_inputs())
        cases=[]
        detail={}
        tests=[]
        for start in STARTS:
            history=panels[(start-2020)*12:]
            for cost in FEES:
                for budget in (8,40000):
                    cohort={}
                    for policy in POLICIES:
                        row,ledger=simulate(history,budget,cost,policy)
                        cases.append(row)
                        detail[row["start"],budget,cost,policy]=ledger
                        cohort[policy]=ledger
                    if budget==8:
                        need(all(x[-1]["settled"]==8 for x in cohort.values()), "Small case moved")
                        continue
                    def end(policy):
                        return cohort[policy][-1]["settled"]
                    def dd(policy):
                        return max(m["drawdown"] for m in cohort[policy])
                    guard=end("Guard")
                    tests.append(dict(start=history[0]["month"],cost=cost,
                        vs_monthly_usd=money(guard-end("Monthly")),vs_hold_usd=money(guard-end("Hold")),
                        vs_lock_usd=money(guard-end("Lock")),vs_stop_usd=money(guard-end("Stop")),
                        reduced_drawdown=dd("Guard")<dd("Monthly"),
                        improved=guard>max(end("Cash"),end("Monthly"),end("Hold")) and dd("Guard")<dd("Monthly"),
                        year_one_target=cohort["Guard"][11]["settled"]>=88000,
                        full_target=guard>=40000+4000*len(history)))
        need(len(cases)==48 and len(tests)==4, "Case coverage")
        result=dict(research_only=True,orders=0,study="Monthly settled basket with a rising cash reserve and permanent stop",
            assumptions=dict(weights_pct={"SPY":40,"QQQ":40,"BTC":10,"ETH":10},core_pct_of_peak_gain=50,
                retirement_drawdown_pct=20,minimum_debit_usd=10,minimum_coin_gross_usd=5,
                entry="Fifth US session close, coins at following UTC open",
                exit="Last US session and UTC calendar close. Hold exits only at end.",
                charges_per_side="Funds $1 + 5 or 20 bp. Coins 20 or 50 bp.",
                limits="Adjusted fractional funds, USDT parity and settlement assumed. No live fills, taxes, withdrawal stream or trade eligibility.",
                programs="Guard locks half of new net highs and stops at 20%. Monthly has neither rule. Lock and Stop isolate the two rules."),
            coverage=dict(start="2020-01",restart="2024-01",through="2026-06",months=len(panels),
                overlap_months=30,missing=0,failed_exits=0,actual_trades=0,
                meaning="Historical reuse. Account alternatives are separate, not additive. Intermediate Hold values are conditional liquidation estimates."),
            cases=cases,tests=tests,
            all_improved=all(v["improved"] for v in tests),
            all_income_benchmarks=all(v["year_one_target"] and v["full_target"] for v in tests))
        return result,detail


def main():
    print(json.dumps(build()[0],allow_nan=False,sort_keys=True,separators=(",",":")))


if __name__=="__main__":
    main()
