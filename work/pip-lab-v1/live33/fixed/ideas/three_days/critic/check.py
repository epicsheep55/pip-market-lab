"""Hourly integer observer. Reads only the immutable plan and two published CSVs."""
from collections import defaultdict
from csv import DictReader
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
from itertools import accumulate, product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[4] / "progress50/ideas/round59"
UNIT = 10**18
HOUR = timedelta(hours=1)
END = datetime(2026,12,1)


def exact(s):
    v = Fraction(s)*UNIT
    if v.denominator != 1:
        raise ValueError("precision")
    return v.numerator


def usd(v):
    integral, decimals = divmod(abs(v),UNIT)
    return ("-" if v<0 else "") + f"{integral}.{decimals:018d}".rstrip("0").rstrip(".")


def posted(s):
    return datetime.strptime(s,"%Y-%m-%dT%H:00Z")


def load(name, pin):
    data = (SOURCE/name).read_bytes()
    if sha256(data).hexdigest()!=pin:
        raise ValueError(name)
    return list(DictReader(data.decode("utf-8-sig").splitlines()))


def case(row, sales):
    start = datetime(2025 if row["window"]=="full" else 2026,8,1)
    n = (END-start)//HOUR
    changes, count, occupied, enclosed = ([0]*(n+1) for _ in range(4))
    last = -1
    r = 8*UNIT
    for s in sales:
        buy = (posted(s["entry"])-start)//HOUR
        sell = (posted(s["exit"])-start)//HOUR
        assert last < buy <= sell < n and buy>=0
        debit, credit = exact(s["debit"]), exact(s["credit"])
        assert 0<debit<=r and credit>=0 and credit-debit==exact(s["net"])
        r += credit-debit
        assert r==exact(s["settled"])
        changes[sell] += credit-debit
        count[sell] += 1
        for hour in range(buy,sell):
            occupied[hour]=debit
        # Enclosure is inclusive for entry at the left edge and exit at the right.
        for t in range(max(0,sell-72),min(buy,n-72)+1):
            enclosed[t]+=1
        last=sell
    assert len(sales)==int(row["sales"]) and r==exact(row["cash"])==exact(row["remaining_cash"])
    assert exact(row["outstanding_debit"])==int(row["missing"])==int(row["unresolved"])==0
    balances=[8*UNIT+x for x in accumulate(changes)]
    counts=list(accumulate(count))
    starts=range(n-72+1)
    gains=[balances[t+72]-balances[t] for t in starts]
    totals=[counts[t+72]-counts[t] for t in starts]
    best=gains.index(max(gains))
    peak=balances.index(max(balances))
    stamp=lambda t:(start+t*HOUR).strftime("%Y-%m-%dT%H:00Z")
    output=dict(window=row["window"],feed=row["feed"],micro=int(row["micro"]),
                starts=len(starts),sales=len(sales),closing=usd(r),
                peak=usd(balances[peak]),peak_at=stamp(peak),max_sales=max(totals),
                max_enclosed=max(enclosed),hit_3=max(gains)>=3*UNIT,
                hit_11=balances[peak]>=11*UNIT)
    for name,t in (("first",0),("best",best)):
        output[name] = dict(start=stamp(t),end=stamp(t+72),net=usd(gains[t]),
                            sales=totals[t],enclosed=enclosed[t],
                            r_start=usd(balances[t]),r_end=usd(balances[t+72]),
                            debit_start=usd(occupied[t]),debit_end=usd(occupied[t+72]),
                            free_start=usd(balances[t]-occupied[t]),free_end=usd(balances[t+72]-occupied[t+72]))
    return output


def check():
    assert sha256((HERE.parent/"Plan.md").read_bytes()).hexdigest()=="4dc126ecdecdab615b4a9e5163c373cef9c7f21611de94b0ad870875bfed5334"
    accounts=load("Accounts.csv","b7fdef82dd4f5fae0d9d08c4c98c3e5af2f09daadea77a166509b78408210a74")
    sales=load("Sales.csv","09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f")
    key=lambda row:(row["window"],row["feed"],row["micro"])
    grouped=defaultdict(list)
    for s in sales:
        grouped[key(s)].append(s)
    assert len(accounts)==8 and {key(a) for a in accounts}==set(grouped)==set(product(
        ("full","restart"),("kucoin","binance"),("0","200")))
    return [case(a,grouped[key(a)]) for a in accounts]


if __name__=="__main__":
    print(json.dumps(check(),indent=2))
