"""Independent Keep-only rotation audit. No scoring engine imports or remote inputs."""
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal as D, localcontext, ROUND_DOWN, ROUND_HALF_EVEN
from pathlib import Path


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
REFERENCE = LAB / "teams/adaptive_cross"
NAMES = ("SPY","QQQ","BTC","ETH")
USD = D("40000")
DAY = timedelta(days=1)
CENT = D("0.01")
UNIT = D("0.00000001")


def need(ok, what):
    if not ok:
        raise ValueError(what)


def checked(path, sha):
    buf = path.read_bytes()
    need(hashlib.sha256(buf).hexdigest()==sha, path.name)
    return buf.decode("utf-8-sig")


def positive(v):
    value = D(v)
    need(value.is_finite() and value>0,"bad price or volume")
    return value


def calendar_month(i):
    return date(2020+i//12,1+i%12,1)


def archive():
    checked(HERE.parents[1] / "Contract.md","86863a3206a1aa22c52338ce551f9964416c5ff2e24af299668bd7ae7d32ceb2")
    checked(HERE.parent / "Plan.md","34cf5742bceaf37e8caa5f8c9b5c48c91969c53a7b26f6d30bb72177b8cb60a5")
    receipt = json.loads(checked(REFERENCE / "Sources.json",
                                "3a882ce4341ff80c5b19c8712c6551148de4b01f5310f79fe74483f103902a42"))
    for ref in ("Plan.md","../one_portfolio/Plan.md","../daily_verifier/Review.md"):
        checked(REFERENCE/ref,receipt["reference"][ref])
    # Lock all local archives before parsing any observation.
    inputs = {key:checked(REFERENCE/key,digest) for key,digest in receipt["inputs"].items()}
    sessions = defaultdict(list)
    stocks = {}
    for row in csv.DictReader(io.StringIO(inputs["../../multi_asset/Adjusted.csv"])):
        day = date.fromisoformat(row["Date"])
        need(day.weekday()<5 and day not in stocks,"bad US session")
        stocks[day] = tuple(positive(row[k]) for k in NAMES[:2])
        sessions[day.year,day.month].append(day)
    need(list(stocks)==sorted(stocks) and len(stocks)==2902,"incomplete calendar")
    need(date(2025,1,9) not in stocks and date(2026,5,25) not in stocks
         and date(2021,12,31) in stocks,"calendar exceptions")
    coins = []
    for symbol in NAMES[2:]:
        rows = csv.DictReader(io.StringIO(inputs["../../three_places/prices/"+symbol+".csv"]))
        aux = csv.DictReader(io.StringIO(inputs["../../three_places/support/"+symbol+".csv"]))
        bars = {}
        day = date(2019,11,1)
        for row,support in zip(rows,aux,strict=True):
            need(date.fromisoformat(row["date"])==day, "UTC calendar gap")
            start = (day-date(1970,1,1)).days*86_400_000
            need(int(support["open_ms"])==start and int(support["close_ms"])==start+86_399_999,
                 "wrong UTC day")
            need(int(support["trades"])>0,"unsupported trading day")
            op,hi,lo,cl = (positive(row[k]) for k in ("open","high","low","close"))
            need(lo <= min(op,cl) <= max(op,cl) <= hi, "price out of bounds")
            bars[day] = op,cl,positive(support["volume"])
            day += DAY
        need(day==date(2026,12,1), "truncated coin series")
        coins.append(bars)
    return sessions, stocks, tuple(coins)


def schedule(market, index):
    sessions,stocks,coins = market
    begin = calendar_month(index)
    end = calendar_month(index+1)-DAY
    dates = sessions[begin.year,begin.month]
    last = begin-DAY
    prev = calendar_month(index-1)-DAY
    before, signal = [sessions[d.year,d.month][-1] for d in (prev,last)]
    need(before<=prev<signal<=last<dates[0]<dates[4]<dates[-1]<=end,"clock violation")
    marks = stocks[signal]+tuple(coin[last][1] for coin in coins)
    return dict(month=begin.isoformat()[:7],dates=dates,begin=begin,end=end,
                previous=stocks[before],marks=marks)


def winner(previous, current):
    # Positive denominators allow cross multiplication, including declining months.
    return int(current[1]*previous[0] > current[0]*previous[1])


def allocation(policy, omitted, selected):
    if policy=="Rotate":
        weights = (8,0,1,1) if selected==0 else (0,8,1,1)
    elif policy=="Split":
        weights = (4,4,1,1)
    else:
        raise ValueError("unknown policy")
    return tuple(0 if name in omitted else w for name,w in zip(NAMES,weights,strict=True))


def floor(amount, step):
    return amount.quantize(step,rounding=ROUND_DOWN)


def price_costs(cost):
    need(cost in {"Base","Stress"},"unknown friction")
    stock,coin = (D(".0005"),D(".002")) if cost=="Base" else (D(".002"),D(".005"))
    return ((1,stock),(1,stock),(0,coin),(0,coin))


class Ledger:
    def __init__(self,cost):
        self.tariff = price_costs(cost)
        self.cash, self.pending = USD,D(0)
        self.units = [D(0)]*4
        self.paid = [D(0)]*4
        # Signed net flow for each instrument equals realized profit upon full exit.
        self.flow = [D(0)]*4
        self.fees = D(0)
        self.count = Counter()

    def settle(self):
        self.cash += self.pending
        self.pending = D(0)

    def value(self,marks,net=False):
        wealth = self.cash + self.pending
        for i,u in enumerate(self.units):
            if u:
                gross = u*marks[i]
                flat,rate = self.tariff[i]
                wealth += gross-(flat+rate*gross if net else 0)
        return wealth

    def orders(self,weights,marks):
        need(self.pending==0, "prior sales outstanding")
        total = self.value(marks)
        offers, budgets = [D(0)]*4,[D(0)]*4
        for i,weight in enumerate(weights):
            difference = total*weight/10 - self.units[i]*marks[i]
            if weight==0:
                offers[i] = self.units[i]
            elif difference <= -10:
                offers[i] = floor(-difference/marks[i],UNIT)
            elif difference >= 10:
                budgets[i] = difference
            need(not offers[i] or not budgets[i],"simultaneous directions")
        return offers,budgets

    def sell(self,i,quantity,price,available):
        if not quantity:
            return
        need(0<quantity<=self.units[i] and price>0,"invalid disposal")
        gross = price*quantity
        if i>=2:
            need(gross>=5 and quantity<=available/100,"unsupported coin sale")
        fixed,rate = self.tariff[i]
        charge = fixed + gross*rate
        credit = gross-charge
        need(credit>0,"nonpositive proceeds")
        self.pending += credit
        self.flow[i] += credit
        self.fees += charge
        old = self.units[i]
        self.units[i] -= quantity
        self.paid[i] = self.paid[i]*self.units[i]/old
        self.count["sales"] += 1
        self.count["closures"] += int(self.units[i]==0)

    def buy(self,i,budget,price,available):
        need(self.pending==0 and price>0,"funding or price problem")
        limit = floor(min(budget,self.cash),CENT)
        if limit < 10:
            return
        fixed,rate = self.tariff[i]
        quantity = floor((limit-fixed)/(price*(1+rate)),UNIT)
        gross = quantity*price
        if i>=2 and (gross<5 or quantity>available/100):
            self.count["refused"] += 1
            return
        charge = fixed+gross*rate
        debit = gross+charge
        need(quantity>0 and debit<=limit<=self.cash,"overspend")
        self.fees += charge
        self.cash -= debit
        self.flow[i] -= debit
        self.units[i] += quantity
        self.paid[i] += debit
        self.count["buys"] += 1


def execution(market,day,end=False):
    sessions,stocks,coins = market
    equity_day = sessions[day.year,day.month][-1] if end else day
    trade_day,idx = (day,1) if end else (day+DAY,0)
    prices = stocks[equity_day]+tuple(series[trade_day][idx] for series in coins)
    volume = (None,None)+tuple(series[day-DAY][2] for series in coins)
    return prices,volume


def simulate(market,schedule_rows,policy,omission,cost):
    bank = Ledger(cost)
    data = []
    last = high = USD
    for t,m in enumerate(schedule_rows):
        bank.count.clear()
        selected = winner(m["previous"],m["marks"])
        weights = allocation(policy,omission,selected)
        offers,budgets = bank.orders(weights,m["marks"])
        first,fifth = m["dates"][0],m["dates"][4]
        if t:
            quotes,volume = execution(market,first)
            for i in range(4):
                bank.sell(i,offers[i],quotes[i],volume[i])
            # No commitment can use the receivable during the wait.
            need(first+DAY<fifth, "sale before settlement")
            bank.settle()
        else:
            need(not any(offers),"unexpected first sale")
        buy_day = fifth if t else first
        quotes,volume = execution(market,buy_day)
        for i in (0,1):
            bank.buy(i,budgets[i],quotes[i],None)
        ceiling = bank.value(quotes)/10
        for i in (2,3):
            budget = min(budgets[i],ceiling-bank.units[i]*quotes[i])
            bank.buy(i,budget,quotes[i],volume[i])
        marks,volume = execution(market,m["end"],end=True)
        liquid = bank.value(marks,net=True)
        if t==len(schedule_rows)-1:
            for i in range(4):
                bank.sell(i,bank.units[i],marks[i],volume[i])
            bank.settle()
            need(abs(bank.cash-liquid)<D("1e-30") and not any(bank.units),"final cash")
            liquid = bank.cash
        basis = sum(bank.paid)
        realized = sum(bank.flow)+basis
        need(abs(bank.cash-USD-(realized-basis))<D("1e-30"), "conservation")
        high = max(high,liquid)
        data.append(dict(month=m["month"],winner=NAMES[selected],liquid=liquid,change=liquid-last,
                         cash=bank.cash,basis=basis,realized=realized,fees=bank.fees,
                         drawdown=(high-liquid)/high,buys=bank.count["buys"],sales=bank.count["sales"],
                         closures=bank.count["closures"],refused=bank.count["refused"]))
        last = liquid
    return data,dict(zip(NAMES,bank.flow,strict=True))


def reconstruct():
    market = archive()
    periods = [schedule(market,n) for n in range(78)]
    cases = {}
    policies = {"Rotate":(),"Split":(),"NoCoins":("BTC","ETH")}
    policies.update({"No"+name:(name,) for name in NAMES})
    with localcontext() as ctx:
        ctx.prec,ctx.rounding = 50,ROUND_HALF_EVEN
        for span,start in (("Long",0),("Late",48)):
            for cost in ("Base","Stress"):
                for policy,omission in policies.items():
                    plan = policy if not omission else "Rotate"
                    data,profits = simulate(market,periods[start:],plan,omission,cost)
                    need(all(profits[n]==0 for n in omission),"inactive slot used")
                    need(abs(sum(profits.values())+USD-data[-1]["liquid"]) < D("1e-30"),"net identity")
                    cases[span,policy,cost] = data,profits
    need(len(cases)==28 and sum(len(x[0]) for x in cases.values())==1512, "missing months")
    return cases


def synthetic():
    prices = (D(90),D(180),D(40),D(20))
    need(winner((100,200),prices)==0, "tie rule")
    need(winner((100,195),prices)==1, "less negative wins")
    need(allocation("Rotate",("QQQ",),1)==(0,0,1,1), "removal reallocates")
    need(allocation("Split",(),0)==allocation("Split",(),1)==(4,4,1,1),"split sensitivity")
    cheap = Ledger("Base")
    dear = Ledger("Stress")
    for book in cheap,dear:
        book.cash = D("8")
        book.buy(0,D(10),D(1),None)
        need(not any(book.units) and book.cash==8, "small account funded")
        book.cash = USD
        book.buy(0,D("9.99999"),D(90),None)
        need(not any(book.units),"below $10 purchased")
        book.buy(0,D("10.009"),D(90),None)
        need(D("9.99")<=USD-book.cash<=10 and book.units[0]>0,"cent budget")
        offers,budgets = book.orders((0,8,1,1),prices)
        need(offers[0]==book.units[0] and budgets[0]==0, "small position not closed")
        book.sell(0,offers[0],D("90"),None)
        need(book.pending>0 and book.count["closures"]==1,"no sale receivable")
        try:
            book.buy(1,D(10),D(180),None)
        except ValueError:
            pass
        else:
            raise AssertionError("pending proceeds spent")
        book.settle()
    need(dear.cash < cheap.cash < USD, "fees")
    test = Ledger("Base")
    test.buy(2,D("100"),prices[2],D("1"))
    need(test.count["refused"]==1 and test.cash==USD,"unsupported buy accepted")
    test.units[2] = D(1)
    for price,volume in ((D("4.999"),D("100")),(D("5"),D("99.999"))):
        try:
            test.sell(2,D(1),price,volume)
        except ValueError:
            pass
        else:
            raise AssertionError("unsupported sale accepted")
    test.sell(2,D(1),D(5),D(100))
    need(test.pending==D("4.99"),"equality at coin thresholds")
    friday = date(2024,5,31)
    fake = ({(2024,5):[friday]},{friday:prices[:2]},(
        {friday-DAY:(0,0,1),friday:(0,10,9),friday+DAY:(20,999,3)},
        {friday-DAY:(0,0,2),friday:(0,30,9),friday+DAY:(40,999,3)}))
    regular,support = execution(fake,friday)
    terminal,terminal_support = execution(fake,friday,True)
    need(regular[2:]==(20,40) and terminal[2:]==(10,30) and
         support[2:]==terminal_support[2:]==(1,2), "open, close or support clock")


def compare_months(cases):
    totals = {key+(r["month"],):r for key,(history,flows) in cases.items() for r in history}
    cents = ("liquid","change","cash","basis","realized","fees")
    exact = ("winner","buys","sales","closures","refused")
    comparisons = Counter()
    with (HERE.parent/"Months.csv").open(encoding="utf-8-sig",newline="") as source:
        for row in csv.DictReader(source):
            key = tuple(row[f] for f in ("span","policy","cost","month"))
            need(key in totals,("duplicate or extra month",key))
            expected = totals.pop(key)
            for f in exact:
                need(row[f]==str(expected[f]),(key,f))
                comparisons["discrete"] += 1
            for f in cents:
                difference = abs(expected[f]-D(row[f]))
                need(difference<=D("0.000000000000500001"),(key,f,str(difference)))
                comparisons["money"] += 1
    need(not totals,"missing month")
    return dict(comparisons)


def compare_attribution(cases):
    # Final ownership is zero. Net sale proceeds less all-in debits for a given
    # name must equal its realized contribution even when average bases differ.
    flows = Counter()
    line_pnl = Counter()
    count = Counter()
    with (HERE.parent/"Trades.csv").open(encoding="utf-8-sig",newline="") as source:
        for row in csv.DictReader(source):
            case = tuple(row[f] for f in ("span","policy","cost"))
            need(case in cases and row["name"] in NAMES and row["leg"] in {"Buy","Sell","End"},
                 "unrecognized order")
            key = case+(row["name"],)
            gross = D(row["gross"])
            flows[key] += (-gross if row["leg"]=="Buy" else gross) - D(row["charge"])
            line_pnl[key] += D(row["realized"])
            count[key] += 1
    checks = 0
    for case,(data,by_name) in cases.items():
        need(sum(count[case+(name,)] for name in NAMES)==sum(m["buys"]+m["sales"] for m in data),
             ("completed order count",case))
        for asset,net in by_name.items():
            key = case+(asset,)
            # Two displayed amounts rounded to 12 places per trade.
            tolerance = D("1e-12")*count[key]+D("1e-24")
            need(abs(flows[key]-net)<=tolerance and abs(line_pnl[key]-net)<=tolerance,
                 ("net contribution",key))
            checks += 1
    return checks


def run():
    with localcontext() as ctx:
        ctx.prec,ctx.rounding = 50,ROUND_HALF_EVEN
        synthetic()
        cases = reconstruct()
        checked(HERE.parent/"Months.csv","6bda8d04b48163d116b19fbb6af173dacc3bd99dce1cebe258d3cef55853aaa0")
        checked(HERE.parent/"Trades.csv","83dba19161484b5cfc09c2a46bdb0c47370a0228897bb5ded4f3163c985b1102")
        counts = compare_months(cases)
        counts["attribution"] = compare_attribution(cases)
        counts.update(accounts=len(cases),months=sum(len(data) for data,flows in cases.values()))
        counts.update(orders=sum(r["sales"]+r["buys"] for data,_ in cases.values() for r in data),
                      refused=sum(r["refused"] for data,_ in cases.values() for r in data))
        leaders = {}
        for scope in ("Long","Late"):
            for cost in ("Base","Stress"):
                data,dollars = cases[scope,"Rotate",cost]
                leader = max(NAMES,key=dollars.get)
                removed,zeroed = cases[scope,"No"+leader,cost]
                need(zeroed[leader]==0 and all(a["winner"]==b["winner"]
                     for a,b in zip(data,removed,strict=True)), "unfixed removal")
                leaders[scope+"|"+cost] = dict(winner=leader,net=format(dollars[leader],".2f"),
                    end=format(data[-1]["liquid"],".2f"),omitted_end=format(removed[-1]["liquid"],".2f"),
                    net_less_best=format(data[-1]["liquid"]-USD-max(D(0),max(r["change"] for r in data)),".2f"))
        return dict(counts=counts,leaders=leaders)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
