"""PIP-464 event omission using published cash and booked nets only."""
import csv
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAIN = HERE.parents[1]
LAB = HERE.parents[3]
OLD = LAB/"relay128/ideas"
SCOPE = "ae680c588f2c47f45cfa6b4a66458747cb9f07a4c32bf7db341af3912eabb442"
RUN = "a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562"
RELEASE = "9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974"
AGREED = "25e4f1f8bbd04bcdcb528f83896e6827d6711aeeff094ee59815e9cecf4b5e9f"
EVENT = "2025-10-08T18:00Z"
FEEDS = ("kucoin","binance")
CASES = tuple(product(("full","restart"),FEEDS,FEEDS,("0","200")))


def read(file,pin):
    data = file.read_bytes()
    if sha256(data).hexdigest()!=pin:
        raise ValueError(f"Signature failed for {file.name}")
    return data


def rows(root,pins,name):
    return csv.DictReader(StringIO(read(root/name,pins[name]).decode("ascii")))


def amounts(cash, trades, k):
    """Subtract the single recorded event. Reconcile to a separate sum of all remaining nets."""
    w,s,e,m = k
    target = [r for r in trades if r["decision"]==EVENT]
    assert len(target)==int(w=="full")
    assert len(trades)==len({r["decision"] for r in trades})==int(cash["sales"])
    assert int(cash["missing"])==int(cash["unresolved"])==0
    if target:
        r = target[0]
        assert r["symbol"]=="ZEC" and r["entry"]=="2025-10-08T19:00Z"
        if s!=e:
            assert r["hours"]=="72"
    else:
        assert all(r["decision"]>="2026-08-01T00:00Z" for r in trades)
    before = D(cash["cash"])
    omitted = D(target[0]["net"]) if target else D(0)
    remaining = sum((F(r["net"]) for r in trades if r["decision"]!=EVENT),F(8))
    assert F(before-omitted)==remaining
    return before,omitted,remaining


def render():
    if not __debug__:
        raise RuntimeError("Assertions required")
    read(MAIN/"event/Scope.md",SCOPE)
    run = json.loads(read(MAIN/"Run.json",RUN))
    prior = json.loads(read(OLD/"Result.json",RELEASE))
    independent = json.loads(read(LAB/"live33/challenge/Agreement.json",AGREED))
    assert independent["complete"] and independent["matched"]==16
    assert independent["all_durations_matched"] and independent["all_purchase_terms_matched"]
    assert RUN in json.dumps(independent["inputs"])
    assert all(not d["missing"] and not d["unresolved"] for d in (run,prior,independent))
    confirmed = [r for r in rows(OLD,prior["files"],"breadth/Schedule.csv") if r["decision"]==EVENT]
    assert sorted((r["feed"],r["symbol"],r["hours"]) for r in confirmed)==sorted((f,"ZEC","72") for f in FEEDS)
    cash, books = {}, {k:[] for k in CASES}
    for r in rows(MAIN,run["files"],"Results.csv"):
        key = r["window"],r["signal"],r["execution"],r["micro"]
        assert key not in cash
        cash[key] = r
    assert set(cash)==set(CASES)
    for r in rows(OLD,prior["files"],"Accounts.csv"):
        original = cash[r["window"],r["feed"],r["feed"],r["micro"]]
        assert D(original["cash"])==D(r["cash"]) and original["sales"]==r["sales"]
    for r in rows(MAIN,run["files"],"Sales.csv"):
        assert r["signal"]!=r["execution"]
        books[r["window"],r["signal"],r["execution"],r["micro"]].append(r)
    for r in rows(OLD,prior["files"],"Sales.csv"):
        books[r["window"],r["feed"],r["feed"],r["micro"]].append(r)
    stream = StringIO(newline="")
    out = csv.writer(stream,lineterminator="\n")
    out.writerow("signal micro before kucoin_net binance_net delta share remaining positive restart_count".split())
    with localcontext() as ctx:
        ctx.prec = 60
        data = {k:amounts(cash[k],books[k],k) for k in CASES}
        for s,m in product(FEEDS,("0","200")):
            k,b = (data["full",s,e,m] for e in FEEDS)
            before,delta = k[0]-b[0], k[1]-b[1]
            remaining = before-delta
            assert F(remaining)==k[2]-b[2]
            share = format(delta/before,".12f") if before else ""
            absent = sum(r["decision"]==EVENT for e in FEEDS for r in books["restart",s,e,m])
            assert not absent
            values = [before,k[1],b[1],delta,remaining]
            exact = [format(x,".12f") for x in values]
            assert values==list(map(D,exact))
            out.writerow([s,m,*exact[:4],share,exact[-1],int(remaining>0),absent])
    return stream.getvalue().encode("ascii")


def verify():
    if render()!=(HERE/"Event.csv").read_bytes():
        raise ValueError("Event subtraction does not match the records")
    print("Four full cash differences verified against fixed-sale sums. No event in either restart ledger.")


if __name__=="__main__":
    verify()
