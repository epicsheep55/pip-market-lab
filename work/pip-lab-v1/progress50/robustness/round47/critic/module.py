"""PIP-391. Reconstruct settlement and cash events directly from sealed ledgers."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from hashlib import sha256
from itertools import product
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
NINTH = "9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9"
PINS = {
    "daily": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    "r25": "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9",
    "r27": "c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba",
    "r29": "705053a7a98842c46a4532e211da7062e65015ad9686dd2d83cb8294236ebb59",
    "r31": "e63a4682ce34b9d833bced1189816d45ab240040754350e3887d680069588a0b",
    "r35": "e5577d6b2cec657d6e68a120893e173d52da9f8692044e4a18317848bef96b4e",
    "r37": "f9728dae50503932f71c8ac3534af270e93c66e10ea161ebbbdfe207fef9543c",
    "r41": "f565d9c2234225dfd3540a27a8df23d6a22676b796b4ae880ee8342d6f70e11c",
    "r43": "8d0ad37336e3dad80ca6a93e9b0de677ae20a9bc36eb1a67e2474c7fb27e0027",
}
MONTHS = {
    "round43": "61f4e60625ca4e7aaa1a63b7e59308fa4fa7bc48805b3fd6eb3dba0b29a046fc",
    "round44": "702b2eb69a5fec50a1377ba4dc9461b43729bb890b1efb46337d398f36954962",
}
H = timedelta(hours=1)
BOUNDARIES = tuple(datetime(y,m,1,tzinfo=UTC) for y,m in
                   ((2025,8),(2025,12),(2026,4),(2026,8),(2026,12)))
START = {"full":BOUNDARIES[0],"restart":BOUNDARIES[-2]}
END = BOUNDARIES[-1]
PANELS = tuple(product(("kucoin","binance"),("0","200")))
UNIT = 10**12


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def number(text):
    x = Decimal(text)
    require(x.is_finite(), "Missing recorded payment")
    a,b = x.as_integer_ratio()
    amount, remainder = divmod(a*UNIT,b)
    require(not remainder, "Settlement precision")
    return amount


def money(amount):
    a,b = divmod(abs(amount),UNIT)
    return ("-" if amount < 0 else "") + f"{a}.{b:012d}"


def verified(path, expected):
    digest = sha256()
    with path.open("rb") as src:
        for block in iter(lambda:src.read(65536), b""):
            digest.update(block)
    require(digest.hexdigest() == expected, path.name)
    return path


def utc(text):
    t = datetime.fromisoformat(text)
    require(t.strftime("%Y-%m-%dT%H:00Z") == text and t.minute == 0, "Non-UTC hour")
    return t


def prior_months():
    data = {}
    for run,pin in MONTHS.items():
        path = BASE / "robustness" / run / "Months.csv"
        with verified(path,pin).open(encoding="ascii",newline="") as stream:
            for row in csv.DictReader(stream,strict=True):
                k = row.get("rule","r43"), row["window"], row["feed"], row["micro"], row["month"]
                require(k not in data and row.get("complete","1") == "1", "Earlier month is incomplete")
                data[k] = (int(row["sales"]), number(row["net"]))
    require(len(data)==720, "Missing earlier months")
    return data


def load_rule(rule, months):
    daily = rule=="daily"
    path = BASE/("source" if daily else "ideas/round"+rule[1:])
    manifest = json.loads(verified(path/"Agreement.json",PINS[rule]).read_text())
    if daily:
        manifest = json.loads(verified(path/"Receipt.json",manifest["primary"]).read_text())
    def rows(filename):
        with verified(path/filename,manifest["files"][filename]).open(encoding="ascii",newline="") as f:
            for r in csv.DictReader(f,strict=True):
                if daily and (r["mode"]!="daily" or r["signal"]!=r["execution"]):
                    continue
                k = r["window"], r["signal"] if daily else r["feed"], r["micro"]
                require(k in keys, "Unexpected account identity")
                yield k,r
    keys = {(w,*p) for w in START for p in PANELS}
    accounts = list(rows("Accounts.csv"))
    require(len(accounts)==8 and set(dict(accounts))==keys,"Missing or repeated account")
    reviews = {k:START[k[0]] for k in keys}
    bought = {k:[] for k in keys}
    for key,r in rows("Reviews.csv"):
        require(r["decision"]==reviews[key].strftime("%Y-%m-%dT%H:00Z") and
                r["status"] in ("blank","close","open","busy","late","budget","bought"), "Review coverage")
        reviews[key] += 6*H
        if r["status"]=="bought":
            bought[key].append((r["decision"],r["symbol"]))
    require(all(t==END for t in reviews.values()),"Incomplete reviews")
    sales = {k:[] for k in keys}
    for key,r in rows("Sales.csv"):
        sales[key].append(r)
    ledgers = {}
    for key,account in accounts:
        ledger = reconcile(key,account,sales[key],bought[key])
        counts = Counter()
        nets = Counter()
        for _,t,_,debit,credit in ledger:
            month = t.strftime("%Y-%m")
            counts[month] += 1
            nets[month] += credit-debit
        for m in sorted({(START[key[0]]+i*24*H).strftime("%Y-%m") for i in range((END-START[key[0]]).days)}):
            require(months[rule,*key,m] == (counts[m],nets[m]), "Monthly record mismatch")
        ledgers[key] = ledger
    return ledgers


def reconcile(key,account,sales,bought):
    window, _, micro = key
    require(len(sales)==len(bought)==int(account["sales"]) and
            account["missing"]==account["unresolved"]=="0" and
            not account.get("problem") and number(account.get("outstanding_debit","0"))==0,
            "Missing sale or unresolved debit")
    previous = START[window]-H
    balance = 8*UNIT
    events = []
    fixed = int(micro)*10**6
    for r, identity in zip(sales,bought,strict=True):
        require((r["decision"],r["symbol"])==identity,"Unexpected purchase")
        review, entry, sale = [utc(r[field]) for field in ("decision","entry","exit")]
        require(previous < review and entry == review+H and entry <= sale < END, "Invalid chronology")
        previous = sale
        units,buy,sell,debit,credit,cap = [number(r[k]) for k in ("units","buy","sell","debit","credit","cap")]
        require(min(units,buy,sell,credit)>0 and 0<debit<=cap<=62*UNIT//100 and 10*cap<=balance,
                "Invalid funded terms")
        require(units*buy*1001 == (debit-fixed)*1000*UNIT and
                units*sell*999 == (credit+fixed)*1000*UNIT, "Recorded payment arithmetic")
        net = credit-debit
        balance += net
        require(number(r["net"])==net and number(r["settled"])==balance, "Unreconciled settlement")
        events.append((entry,sale,r["symbol"],debit,credit))
    require(number(account["cash"]) == balance == number(account.get("remaining_cash",account["cash"])),
            "Closing cash mismatch")
    require(balance-8*UNIT==number(account["gross"])-number(account["cost"]),"Unreconciled costs")
    return events


def leader(full):
    by_coin = Counter()
    for _,_,asset,debit,credit in full:
        by_coin[asset] += credit-debit
    return min((s for s,v in by_coin.items() if v>0),key=lambda s:(-by_coin[s],s),default="")


def bucket(ledger,left,right,top):
    due = lambda t:sum(d for entry,exit_at,_,d,_ in ledger if entry<t<=exit_at)
    sales = [(s,c-d) for _,t,s,d,c in ledger if left<=t<right]
    net = sum(g for _,g in sales)
    incoming = sum(c for _,t,_,_,c in ledger if left<=t<right)
    spending = sum(d for t,_,_,d,_ in ledger if left<=t<right)
    flow = incoming-spending
    require(flow == net+due(left)-due(right), "Balance at boundary")
    return dict(n=len(sales), net=money(net),no_coin=money(sum(g for s,g in sales if s!=top)),flow=money(flow))


def compare(full,restart):
    top = leader(full)
    blocks = {k:bucket(full,BOUNDARIES[i],BOUNDARIES[i+1],top) for i,k in enumerate("ABCD")}
    blocks["R"] = bucket(restart,BOUNDARIES[-2],END,top)
    prior = sum(number(blocks[k]["net"]) for k in "ABC")
    delta = number(blocks["D"]["net"])-number(blocks["R"]["net"])
    net = lambda rows:sum(c-d for _,_,_,d,c in rows)
    end_delta = net(full)-net(restart)
    require(end_delta == prior+delta and sum(blocks[k]["n"] for k in "ABCD")==len(full)
            and blocks["R"]["n"]==len(restart), "Restart reconciliation")
    return dict(top=top,blocks=blocks,prior=money(prior),delta=money(delta),end_delta=money(end_delta))


def analyze(cases):
    verified(BASE/"ops"/"Ninth.json", NINTH)
    months = prior_months()
    results = {}
    for rule in PINS:
        histories = load_rule(rule, months)
        for feed,micro in PANELS:
            results["|".join((rule,feed,micro))] = compare(histories["full",feed,micro],
                                                         histories["restart",feed,micro])
    require(len(results)==36, "Missing full/restart pair")
    return results
