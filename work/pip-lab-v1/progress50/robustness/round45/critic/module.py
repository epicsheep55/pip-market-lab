"""Rebuild the nine fixed histories from their original receipts. No new pricing."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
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
PANELS = tuple(product(("kucoin","binance"),("0","200")))
START = {"full": datetime(2025,8,1,tzinfo=UTC), "restart": datetime(2026,8,1,tzinfo=UTC)}
END = datetime(2026,12,1,tzinfo=UTC)
HOUR = timedelta(hours=1)
UNIT = 10**12


def require(ok, error):
    if not ok:
        raise ValueError(error)


def verified(path, pin):
    with path.open("rb") as stream:
        digest = sha256()
        for data in iter(lambda:stream.read(65536), b""):
            digest.update(data)
    require(digest.hexdigest() == pin, path.name)
    return path


def as_json(path, pin):
    return json.loads(verified(path,pin).read_text(encoding="utf8"))


def integer(text):
    val = Decimal(text)
    require(val.is_finite(), "Non-finite payment")
    a,b = val.as_integer_ratio()
    n,remainder = divmod(a*UNIT,b)
    require(not remainder, "Inexact settlement")
    return n


def money(amount):
    a,b = divmod(abs(amount),UNIT)
    return ("-" if amount < 0 else "") + f"{a}.{b:012d}"


def hour(text):
    stamp = datetime.fromisoformat(text)
    require(stamp.strftime("%Y-%m-%dT%H:00Z")==text and stamp.minute==0, "Non-UTC hour")
    return stamp


def confirm(key, account, rows):
    rule, window, feed, micro = key
    require(len(rows) == int(account["sales"]) and account["missing"] == account["unresolved"] == "0",
            "Incomplete account")
    require(not account.get("problem") and integer(account.get("outstanding_debit","0"))==0,
            "Unresolved debit")
    cash, previous, outcomes = 8*UNIT, START[window]-HOUR, []
    for row in rows:
        decision, entry, sale = (hour(row[k]) for k in ("decision","entry","exit"))
        require(previous < decision and decision.hour % 6 == 0 and entry == decision+HOUR
                and entry <= sale < END, "Missing, repeated or invalid appointment")
        previous = sale
        symbol = row["symbol"]
        require(symbol in {"BNB","BTC","ETH","SOL","TAO","XRP","ZEC"}, "Invalid asset")
        debit, credit, cap = (integer(row[k]) for k in ("debit","credit","cap"))
        require(credit > 0 and 0 < debit <= cap <= 62*UNIT//100 and 10*cap <= cash,
                "Unpriced or unfinanced trade")
        q,buy,sell = (integer(row[k]) for k in ("units","buy","sell"))
        fixed = int(micro)*10**6
        require(min(q,buy,sell)>0 and q*buy>=42*UNIT*UNIT//100, "Unexpected lot")
        require(q*buy*1001 == (debit-fixed)*1000*UNIT and
                q*sell*999 == (credit+fixed)*1000*UNIT, "Settlement terms mismatch")
        gain = credit - debit
        cash += gain
        require(integer(row["net"]) == gain and integer(row["settled"]) == cash, "Settlement mismatch")
        outcomes.append((entry.date().isoformat(), symbol, gain))
    require(cash == integer(account["cash"]) == integer(account.get("remaining_cash",account["cash"])),
            "Incorrect account total")
    require(cash-8*UNIT == integer(account["gross"])-integer(account["cost"]), "Cost mismatch")
    require(8*UNIT + sum(g for _,s,g in outcomes if s!="ZEC") == integer(account["no_zec"]),
            "ZEC gain mismatch")
    return outcomes


def archive():
    pins = as_json(BASE/"ops/Ninth.json",NINTH)["inputs"]
    records = {}
    for rule,pin in PINS.items():
        path = "source" if rule=="daily" else "ideas/round"+rule[1:]
        receipt = as_json(BASE/path/"Agreement.json",pin)
        if rule == "daily":
            receipt = as_json(BASE/path/"Receipt.json",receipt["primary"])
        accounts = {}
        groups = {(rule,w,*panel):[] for w in START for panel in PANELS}
        for file in ("Accounts.csv","Sales.csv"):
            digest = receipt["files"][file]
            require(pins.get(path+"/"+file,digest) == digest, "Ninth review digest conflict")
            with verified(BASE/path/file,digest).open(encoding="ascii",newline="") as stream:
                for row in csv.DictReader(stream,strict=True):
                    if rule=="daily" and (row["mode"]!="daily" or row["signal"]!=row["execution"]):
                        continue
                    feed = row["signal"] if rule=="daily" else row["feed"]
                    key = rule,row["window"],feed,row["micro"]
                    require(key in groups,"Unknown case")
                    if file=="Accounts.csv":
                        require(key not in accounts,"Duplicate account")
                        accounts[key]=row
                    else:
                        groups[key].append(row)
        require(groups.keys()==accounts.keys(), "Missing account")
        for key,rows in groups.items():
            records[key]=confirm(key,accounts[key],rows)
    return records


def contributions(outcomes):
    signed = Counter()
    for day, symbol, amount in outcomes:
        if symbol=="ZEC":
            signed[day] += amount
    return signed


def dates(votes):
    # Negative balances stay negative. Missing observations alone receive zero.
    order = []
    for date, numbers in votes.items():
        require(len(numbers)==9,"Wrong rule count")
        median = sorted(numbers)[4]
        breadth = sum(v>0 for v in numbers)
        if breadth >= 2:
            order.append((date, median, breadth))
    if not order:
        return {"date":"", "broadest":""}
    winners = [x for x in order if x[1] > 0]
    return dict(date=min(winners,key=lambda t:(-t[1],-t[2],t[0]))[0] if winners else "",
                broadest=min(order,key=lambda t:(-t[2],-t[1],t[0]))[0])


def rankings(cases):
    signed = {(rule,feed,micro):contributions(cases[rule,"full",feed,micro])
              for rule in PINS for feed,micro in PANELS}
    calendar = {date for ledger in signed.values() for date in ledger}
    columns = {panel:{date:tuple(signed[rule,*panel][date] for rule in PINS) for date in calendar}
               for panel in PANELS}
    # The weakest contribution must be computed separately for each rule,
    # before the cross-rule median is taken.
    minimum = {date:[min(x) for x in zip(*(columns[p][date] for p in PANELS),strict=True)]
               for date in calendar}
    chosen = {"|".join(panel):dates(columns[panel]) for panel in PANELS}
    chosen["global"] = dates(minimum)
    return chosen


def analyze(cases):
    recorded = archive()
    chosen = rankings(recorded)
    common = chosen["global"]["date"]
    accounts = {}
    n = full = 0
    for key, outcomes in recorded.items():
        n += len(outcomes)
        if key[1] != "full":
            continue
        full += len(outcomes)
        cash = 8*UNIT+sum(x for _,_,x in outcomes)
        zec = contributions(outcomes)
        retained = 8*UNIT+sum(x for d,s,x in outcomes if s!="ZEC" or d!=common)
        require(cash-retained==zec[common], "Omission did not reconcile")
        accounts["|".join(key)] = dict(cash=money(cash),zec=money(sum(zec.values())),
                                       without_common=money(retained))
    require(len(accounts)==36 and len(recorded)==72, "Coverage")
    return dict(dates=chosen,cases=accounts,n=n,full_n=full)
