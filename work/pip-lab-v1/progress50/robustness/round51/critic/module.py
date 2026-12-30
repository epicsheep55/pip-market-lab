"""PIP-404. Independent exact calculations from the sealed transaction archive."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from math import lcm
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "ideas/round47"
RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
AGREEMENT = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
SCALE = 10**12
START = {"full": datetime(2025,8,1,tzinfo=UTC), "restart": datetime(2026,8,1,tzinfo=UTC)}
END = datetime(2026,12,1,tzinfo=UTC)
FEEDS = ("kucoin","binance")
FEES = ("0","200")
HOUR = timedelta(hours=1)


def require(condition, why):
    if not condition:
        raise ValueError(why)


def scaled(text):
    v = Decimal(text)
    require(v.is_finite(), "Unpriced payment")
    a,b = v.as_integer_ratio()
    amount, remainder = divmod(a*SCALE,b)
    require(not remainder, "Excess precision")
    return amount


def dollars(amount, divisor=1):
    # Median of an even number of trillionths may require a thirteenth place.
    whole, part = divmod(abs(amount), SCALE*divisor)
    return ("-" if amount<0 else "") + f"{whole}.{part*(10//divisor):013d}".rstrip("0").rstrip(".")


def checked(file, expected):
    path = BASE/file
    with path.open("rb") as inp:
        digest = sha256()
        for chunk in iter(lambda:inp.read(65536),b""):
            digest.update(chunk)
    require(digest.hexdigest() == expected, f"Changed {file}")
    return path


def utc_hour(text):
    t = datetime.fromisoformat(text)
    require(t.strftime("%Y-%m-%dT%H:00Z")==text and not t.minute, "Invalid UTC timestamp")
    return t


def reconstruct(key, ledger, rows):
    window, _, fee = key
    require(len(rows)==int(ledger["sales"]) and not ledger["problem"] and
            ledger["unresolved"]==ledger["missing"]=="0" and scaled(ledger["outstanding_debit"])==0,
            "Incomplete account")
    cash, busy = 8*SCALE, START[window]-HOUR
    sales = {}
    gross = 0
    for r in rows:
        decision, entry, exit_at = [utc_hour(r[f]) for f in ("decision","entry","exit")]
        require(busy<decision and decision.hour%6==0 and decision+HOUR==entry<=exit_at<END,
                "Wrong trade order")
        require((r["reason"]=="time" and exit_at==entry+24*HOUR) or
                (r["reason"]=="stop" and exit_at<entry+24*HOUR), "Invalid exit")
        busy = exit_at
        q,buy,sell,debit,credit,cap = [scaled(r[k]) for k in ("units","buy","sell","debit","credit","cap")]
        fixed = int(fee)*10**6
        require(min(q,buy,sell,credit)>0 and 0<debit<=cap<=62*SCALE//100 and 10*cap<=cash,
                "Unfunded or invalid payment")
        require(q*buy*1001==(debit-fixed)*1000*SCALE and
                q*sell*999==(credit+fixed)*1000*SCALE,"Cost discrepancy")
        gain = credit-debit
        cash += gain
        gross += scaled(r["gross"])
        require(gain==scaled(r["net"]) and cash==scaled(r["settled"]), "Sale arithmetic")
        k = r["entry"],r["symbol"],r["exit"]
        require(k not in sales, "Repeated sale")
        sales[k] = gain
    require(cash==scaled(ledger["cash"])==scaled(ledger["remaining_cash"]) and
            gross==scaled(ledger["gross"]) and gross-scaled(ledger["cost"])==cash-8*SCALE and
            sum(g>0 for g in sales.values())==int(ledger["positive"]), "Account disagreement")
    return sales


def load():
    release = json.loads(checked("Release.json",RELEASE).read_text(encoding="ascii"))
    agree = json.loads(checked("Agreement.json",AGREEMENT).read_text(encoding="ascii"))
    require(release["agreement"]==release["files"]["Agreement.json"]==AGREEMENT,"Release mismatch")
    require(agree["verified"]==release["verified"],"Row counts changed")
    grouped = {k:[] for k in product(START, FEEDS, FEES)}
    accounts = {}
    for name in ("Accounts","Sales"):
        file = name+".csv"
        pin = agree["files"][file]
        require(release["files"][file]==pin, "Manifest conflict")
        seen = 0
        with checked(file,pin).open(encoding="ascii",newline="") as src:
            for row in csv.DictReader(src,strict=True):
                k = row["window"],row["feed"],row["micro"]
                require(k in grouped, "Unknown account")
                if name=="Accounts":
                    require(k not in accounts, "Repeated account")
                    accounts[k]=row
                else:
                    grouped[k].append(row)
                seen += 1
        require(seen == agree["verified"][name], "Missing records")
    require(grouped.keys()==accounts.keys(), "Missing account")
    result = {k:reconstruct(k,accounts[k],rows) for k,rows in grouped.items()}
    # Entries, terms and outcomes repeat. A restart has its own running balance.
    repeats = 0
    def original(r):
        return {k:v for k,v in r.items() if k not in ("window","settled")}
    for feed,fee in product(FEEDS,FEES):
        earlier = [original(r) for r in grouped["full",feed,fee] if utc_hour(r["entry"])>=START["restart"]]
        reset = [original(r) for r in grouped["restart",feed,fee]]
        require(reset==earlier, "Reset purchase discrepancy")
        repeats += len(reset)
    require(repeats == release["restart_reused_sales"]==96, "Wrong reused count")
    return result


def daily(sales):
    # Maintain signed totals even for negative or exactly flat dates.
    by_date = Counter()
    for (entry, _, _),gain in sales.items():
        by_date[entry[:10]] += gain
    return by_date


def erase(gain, contributions):
    """Return first count erasing a gain and its remaining net. None means infeasible."""
    if gain<=0:
        return 0, gain
    keys = sorted((k for k in contributions if contributions[k]>0),key=lambda k:(-contributions[k],k))
    left = gain
    for n,key in enumerate(keys,1):
        left -= contributions[key]
        if left <= 0:
            return n,left
    return None,None


def cell(sales):
    ordered = sorted(sales.values())
    n = len(ordered)
    median = dollars(ordered[(n-1)//2]+ordered[n//2],2) if n else None
    total = sum(ordered)
    a,b = erase(total,sales)
    c,d = erase(total,daily(sales))
    require(a is not None and c is not None,"Inconsistent unrestricted threshold")
    return [n,dollars(total),median,a,c,dollars(b),dollars(d)]


def bounds(books, common):
    """Predeclared prefix only. Positive coverage bounds the signed loss of gains."""
    dates = (set.intersection if common else set.union)(*(set(b) for b in books))
    gains = [sum(b.values()) for b in books]
    signed = {d:[b.get(d,0) for b in books] for d in dates}
    singles = sum(all(x>=g for x,g in zip(values,gains)) for values in signed.values())
    if all(g<=0 for g in gains):
        return [singles,0,0]
    if singles:
        return [singles,1,1]
    floor_count = 0
    for b, g in zip(books,gains):
        need,_ = erase(g,{d:b.get(d,0) for d in dates})
        if need is None:
            return [singles,None,None]
        floor_count = max(floor_count,need)
    # Integer LCM has the same ordering as the rational coverage sum,
    # without rounding or adding the dollar gains across settings.
    positive = [i for i,g in enumerate(gains) if g>0]
    denominator = lcm(*(gains[i] for i in positive))
    target = len(positive)*denominator
    weight = {d:sum(min(gains[i],max(0,values[i]))*(denominator//gains[i])
                  for i in positive) for d,values in signed.items()}
    left = gains.copy()
    covered = 0
    lower = upper = None
    for j,day in enumerate(sorted(dates,key=lambda d:(-weight[d],d)),1):
        covered += weight[day]
        if lower is None and covered>=target:
            lower = max(floor_count,j)
        left = [x-y for x,y in zip(left,signed[day])]
        if max(left)<=0:
            upper = j
            break
    if upper is not None:
        require(lower is not None and lower<=upper, "Inconsistent joint bounds")
    return [singles,lower,upper]


def analyze(cases):
    histories = load()
    cells = {"|".join(k):cell(sales) for k,sales in histories.items()}
    joint = {}
    for window, label in product(START, (*FEES,"all")):
        panels = [daily(sales) for (start,feed,fee),sales in histories.items()
                  if window==start and label in (fee,"all")]
        joint[window+"|"+label] = {"union":bounds(panels,False),"common":bounds(panels,True)}
    return dict(cells=cells,joint=joint)
