"""Precommitted historical $8 ETF test. No broker, network, writes or active authority."""
from collections import defaultdict
from datetime import date
from decimal import Decimal as D, ROUND_FLOOR, ROUND_CEILING, ROUND_HALF_EVEN, localcontext
from hashlib import sha256
from pathlib import Path
import csv
import json

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PRICES=ROOT/"multi_asset/Adjusted.csv"
RECEIPT=ROOT/"multi_asset/Source.json"
PLAN_HASH="812302579a67f4308df5c3b632fea1545d479f11bb3a35909535ec93bd7abf15"
PRICE_HASH="09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
META_HASH="c8be39ee637dfcdd91b06f71c8f6e8f240067595bd2929b591ceaf2380f2fe51"
TICK=D(".000000001")
ZERO=D(0)
CENT=D(".01")
START=D("8.00")
ASSETS=("SPY","IWM")
RULES={"Pair":("3.00","3.00"),"SPY":("6.00","0"),"IWM":("0","6.00"),
       "Cap":(".80",".80"),"Legacy":("3.00","3.00"),"Cash":("0","0")}
COSTS={"Base":(D(".0005"),ZERO),"Spread":(D(".002"),ZERO),"Ticket":(D(".002"),D(".35"))}


class Unpriced(ValueError):
    """A missing realization must not become an idle-cash gain."""


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def floor(n,step=CENT):
    return n.quantize(step,rounding=ROUND_FLOOR)


def ceiling(n):
    return n.quantize(CENT,rounding=ROUND_CEILING)


def cash(n):
    return format(n,".2f")


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def calendar():
    require(sha(HERE/"Plan.md")==PLAN_HASH and sha(RECEIPT)==META_HASH and sha(PRICES)==PRICE_HASH,
            "Preregistration or inputs changed")
    meta=json.loads(RECEIPT.read_bytes())
    require(meta["daily_sha256"]==PRICE_HASH and meta["sessions"]==2902,"source membership")
    dates=defaultdict(list)
    prices={}
    last=None
    with PRICES.open(encoding="ascii",newline="") as stream:
        for row in csv.DictReader(stream,strict=True):
            d=date.fromisoformat(row["Date"])
            require(d.weekday()<5 and (last is None or d>last),"session order")
            last=d
            prices[d]={s:D(row[s]) for s in ASSETS}
            require(all(v.is_finite() and v>0 for v in prices[d].values()),"bad price")
            dates[d.strftime("%Y-%m")].append(d)
    require(len(prices)==2902 and min(prices).isoformat()==meta["begin"] and max(prices).isoformat()==meta["end"],
            "session coverage")
    months=[f"{2020+k//12}-{k%12+1:02d}" for k in range(78)]
    require(all(17<=len(dates[m])<=23 for m in months) and sum(len(dates[m]) for m in months)==1631
            and sum(len(dates[m]) for m in months[-30:])==625,"window coverage")
    return prices,dates,months


def panel(data,start):
    prices,dates,months=data
    span=months[months.index(start):]
    first=dates[start][0]
    ends=[dates[m][-1] for m in span]
    require(first<ends[0] and ends[-1].isoformat()=="2026-06-30" and len(span) in (78,30),"trading clocks")
    return prices,first,ends


def value(prices,d,s):
    p=prices.get(d,{}).get(s)
    if type(p) is not D or not p.is_finite() or p<=0:
        raise Unpriced("missing "+s+" on "+str(d))
    return p


def fees(qty,gross,ticket,sell,by_ticket=False):
    require(set(qty)==set(gross) and all(v>0 for v in qty.values()),"fee population")
    def charged(values,mult):
        if by_ticket:
            return sum((ceiling(v*mult) for v in values),ZERO)
        return ceiling(sum(values,ZERO)*mult)
    cat=charged(qty.values(),D(".000003"))
    sec=charged(gross.values(),D(".0000206")) if sell else ZERO
    return cat,sec,ticket*len(qty)


def entry(prices,d,offers,minimum,rate,ticket,omit=(),by_ticket=False):
    require(all(s in ASSETS and n.is_finite() and n>0 and floor(n)==n for s,n in offers.items()),"offer")
    wants={s:n for s,n in offers.items() if n>=max(D("1.00"),minimum)}
    qty={s:floor(n/(value(prices,d,s)*(1+rate)),TICK) for s,n in wants.items()}
    require(all(q>0 for q in qty.values()),"quantity")
    needed=sum(wants.values(),ZERO)+sum(fees(qty,wants,ticket,False,by_ticket))
    rejects=len(offers)-len(wants)
    if needed>START:
        return {},START,dict(below_minimum=rejects,insufficient=len(wants),skipped_fills=0,
            entry_fees=ZERO,entry_notional=ZERO,entry_spread_and_dust=ZERO)
    # A reservation covers all intended orders even when a simulated order fails.
    qty={s:q for s,q in qty.items() if s not in omit}
    debits={s:wants[s] for s in qty}
    notional=sum(debits.values(),ZERO)
    charge=sum(fees(qty,debits,ticket,False,by_ticket))
    mark=sum((q*value(prices,d,s) for s,q in qty.items()),ZERO)
    dust=notional-mark
    free=START-notional-charge
    require(free>=0 and dust>=0 and free==floor(free),"opening cash")
    return qty,free,dict(below_minimum=rejects,insufficient=0,skipped_fills=len(wants)-len(qty),
        entry_fees=charge,entry_notional=notional,entry_spread_and_dust=dust)


def sale(prices,d,qty,free,rate,ticket,final=False,by_ticket=False,unfilled=()):
    marked={s:q*value(prices,d,s) for s,q in qty.items()}
    proceeds={s:floor(n*(1-rate)) for s,n in marked.items()}
    if final and (set(unfilled)&set(qty) or any(v<D(1) for v in proceeds.values())):
        raise Unpriced("unconfirmed sale")
    cat,sec,commission=fees(qty,proceeds,ticket,True,by_ticket)
    gross=sum(proceeds.values(),ZERO)
    charge=cat+sec+commission
    if gross<charge:
        raise Unpriced("negative sale proceeds")
    return dict(date=str(d),mark=free+sum(marked.values(),ZERO),liquidation=free+gross-charge,
                exit_fees=charge,cat=cat,sec=sec,commission=commission,sale_principal=gross,
                exit_spread_and_rounding=sum(marked.values(),ZERO)-gross)


def account(history,start,cost,policy,*,omit=(),unfilled=(),by_ticket=False,override=None):
    prices,first,ends=history
    rate,ticket=COSTS[cost] if override is None else override
    offers={s:D(n) for s,n in zip(ASSETS,RULES[policy],strict=True) if D(n)>0}
    qty,free,initial=entry(prices,first,offers,D(25 if policy=="Legacy" else 1),rate,ticket,omit,by_ticket)
    path=[]
    prior=peak=START
    for i,d in enumerate(ends):
        item=sale(prices,d,qty,free,rate,ticket,i==len(ends)-1,by_ticket,unfilled)
        balance=item["liquidation"]
        peak=max(peak,balance)
        item.update(change=balance-prior,drawdown=1-balance/peak,realized=(i==len(ends)-1 and bool(qty)))
        path.append(item)
        prior=balance
    end=path[-1]
    before=end["mark"]
    total=end["liquidation"]
    charges=initial["entry_fees"]+end["exit_fees"]
    friction=initial["entry_spread_and_dust"]+end["exit_spread_and_rounding"]
    require(START+sum(x["change"] for x in path)==total and total==floor(total),"cash changes")
    require(total==START-initial["entry_notional"]+end["sale_principal"]-charges,"cash conservation")
    require(before>=total and free>=0 and peak>=START,"balance")
    month12=path[11]["liquidation"]
    worst=min(path,key=lambda r:r["change"])
    label="hypothetical_sales" if qty else ("idle" if not offers else "no_purchase")
    summary=dict(start=start,budget_usd=8,cost=cost,policy=policy,status=label,months=len(path),
        scheduled_entry=str(first),through=end["date"],first_year_end=path[11]["date"],
        simulated_buys=len(qty),simulated_sales=len(qty),below_minimum=initial["below_minimum"],
        insufficient=initial["insufficient"],skipped_fills=initial["skipped_fills"],unresolved=0,
        notional_usd=cash(initial["entry_notional"]),entry_fees_usd=cash(initial["entry_fees"]),
        idle_before_sale_usd=cash(free),first12_liquidation_usd=cash(month12),
        first12_net_usd=cash(month12-START),later_net_usd=cash(total-month12),
        later_monthly_net_usd=format((total-month12)/(len(path)-12),".4f"),
        mark_before_exit_usd=format(before,".6f"),gross_sale_usd=cash(end["sale_principal"]),
        exit_fees_usd=cash(end["exit_fees"]),sale_net_usd=cash(end["sale_principal"]-end["exit_fees"]),
        fees_usd=cash(charges),adverse_prices_and_rounding_usd=format(friction,".6f"),
        terminal_usd=cash(total),net_usd=cash(total-START),monthly_net_usd=format((total-START)/len(path),".4f"),
        drawdown_pct=format(max(x["drawdown"] for x in path)*100,".6f"),
        worst_month=worst["date"][:7] if worst["change"]<0 else None,worst_change_usd=cash(min(worst["change"],ZERO)),
        losing_months=sum(m["change"]<0 for m in path),withdrawals_usd="0.00")
    return summary,path


def build():
    data=calendar()
    results=[]
    tests=[]
    trace={}
    with localcontext() as ctx:
        ctx.prec=60
        ctx.rounding=ROUND_HALF_EVEN
        for start in ("2020-01","2024-01"):
            schedule=panel(data,start)
            for cost in COSTS:
                alternatives={}
                for policy in RULES:
                    row,ledger=account(schedule,start,cost,policy)
                    results.append(row)
                    trace[start,cost,policy]=ledger
                    alternatives[policy]=ledger
                def gap(control):
                    return alternatives["Pair"][-1]["liquidation"]-alternatives[control][-1]["liquidation"]
                def dd(policy):
                    return max(x["drawdown"] for x in alternatives[policy])
                safer=dd("Pair")<dd("SPY")
                tests.append(dict(start=start,cost=cost,vs_spy_usd=cash(gap("SPY")),
                    vs_iwm_usd=cash(gap("IWM")),vs_cash_usd=cash(gap("Cash")),less_drawdown=safer,
                    passed=safer and gap("Cash")>0 and gap("SPY")>0))
    require(len(trace)==36 and len(tests)==6,"cases")
    return dict(research_only=True,orders=0,study="Fractional US equity funds from one $8 cash balance",
        assumptions=dict(size="Pair $3 per ETF. Single ETF holds $6. Ten-percent Cap permits $0.80 each. Legacy uses $25.",
           scope="Conditional eligibility only. This is a local model. Neither an Alpaca session nor live access was tested.",
           proxy="First January and last June session close proxies. Adjusted units assume reinvestment. Month 12 is only a liquidation estimate.",
           fees="Dated Dec 2026 CAT and SEC daily type ceilings to cents. Base 5 bp per side, Spread 20 bp, Ticket adds $0.35 per fill to Spread.",
           costs_excluded="No FX, tax, remittance, individual restrictions or live depth. Pre-funded USD only.",
           minimum_buy_usd="1.00",precision="Notional cents. Adjusted quantity floored to nine decimals. Sale dollars floored separately per name."),
        coverage=dict(start="2020-01",overlapping_start="2024-01",through="2026-06",long_sessions=1631,
            short_sessions=625,unpriced=0,conditional_only=True,reused_history=True,actual_orders=0),
        cases=results,tests=tests,all_passed=all(t["passed"] for t in tests)),trace


def main():
    print(json.dumps(build()[0],allow_nan=False,sort_keys=True,separators=(",",":")))


if __name__=="__main__":
    main()
