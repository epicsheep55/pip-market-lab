"""PIP-367. Matched historical case counts from the six archived account tables only."""
from csv import DictReader
from decimal import Decimal, localcontext
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re

BASE = Path(__file__).resolve().parents[2]
PINS = {
    25:"3138847117b2c0884c161f7ea4f75a41b44797e9d19db65cc09adff1748d0494",
    27:"7cafb61e64e98dcaec7a4e3071d8c88c11c8766149f4c6de1af98e48bca6ed87",
    29:"42effa372b3de7a5a32959b4e7c5c155897461485eb52af26fd07bfacdfbbd24",
    31:"49a71b6b1f2921d76a078c023802d0a5de619a5b9188da02ee719db767835765",
    35:"e841b7f75f29a25753185d97f92c326c835d2bfc44de5439dd6a64da94c99b20",
    37:"d10e536304ffd6b29bc22f831af7ddab77cf10b53122022e7eac164a025d016c",
}
SOURCES = {f"ideas/round{n}/Accounts.csv":digest for n,digest in PINS.items()}
KEYS = ("cash","passive","control","no_best","no_asset","sales","extra")
FEES = ("0","200")
FEEDS = ("kucoin","binance")
WINDOWS = ("full","restart")
FIELDS = set(("window feed micro sales cash passive no_best no_asset top missing unresolved control "
              "positive stops gross cost drawdown refused_close refused_open no_zec "
              "outstanding_debit remaining_cash problem").split())
MONEY = "cash passive no_best no_asset control gross cost drawdown no_zec remaining_cash".split()
WHOLE = "sales positive stops refused_close refused_open".split()
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,40})(?:[.][0-9]{1,60})?")


def _require(condition,reason):
    if not condition:
        raise ValueError(reason)


def _case(row):
    _require(type(row) is dict and set(row) in (FIELDS,FIELDS|{"budget"})
             and all(type(v) is str for v in row.values()), "Invalid account fields")
    _require(row["window"] in WINDOWS and row["feed"] in FEEDS and row["micro"] in FEES, "Unexpected case")
    _require(row["missing"] == row["unresolved"] == row["outstanding_debit"] == "0"
             and row["problem"] == "", "Incomplete settlement")
    _require(all(re.fullmatch(r"0|[1-9][0-9]{0,10}",row[key]) for key in WHOLE+(
        ["budget"] if "budget" in row else [])), "Invalid count")
    _require(all(NUMBER.fullmatch(row[k]) for k in MONEY), "Nondecimal or malformed amount")
    value = {k:Decimal(row[k]) for k in MONEY}
    cash = value["cash"]
    sales = int(row["sales"])
    _require(max(int(row["positive"]),int(row["stops"])) <= sales, "Contradictory sale totals")
    _require(value["cost"] >= Decimal(row["micro"])*2*sales/1_000_000 and value["drawdown"] >= 0,
             "Missing or negative cost")
    _require(cash == value["remaining_cash"] == 8 + value["gross"] - value["cost"],
             "Cash or booked costs disagree")
    _require(cash >= max(value["no_best"],value["no_asset"]), "Unexpected removal increase")
    return dict(cash=cash>8,passive=cash>value["passive"],control=cash>value["control"],
                no_best=value["no_best"]>8,no_asset=value["no_asset"]>8,sales=sales>=100,
                extra=cash>8 and row["micro"]=="200")


def counts(rows):
    """Score a complete four-case window with no pooling, tolerance or pre-rounding."""
    _require(type(rows) is list and len(rows)==4,"Exactly four accounts required")
    with localcontext() as ctx:
        ctx.prec = 160
        results = [_case(row) for row in rows]
    _require(len({r["window"] for r in rows})==1 and len({tuple(sorted(r)) for r in rows})==1,
             "Inconsistent windows or trial formats")
    _require({(r["feed"],r["micro"]) for r in rows} == {(v,f) for v in FEEDS for f in FEES},
             "Repeated or omitted account")
    return {k:sum(result[k] for result in results) for k in KEYS}


def _rows(n):
    path = BASE/f"ideas/round{n}/Accounts.csv"
    _require(path.resolve()==path and path.is_file() and path.stat().st_size<=65536,"Missing or moved source")
    data = path.read_bytes()
    _require(sha256(data).hexdigest()==PINS[n],"Archived account table changed")
    table = DictReader(StringIO(data.decode("utf8")),strict=True)
    fields = table.fieldnames
    _require(fields and len(set(fields))==len(fields) and set(fields)==(FIELDS|({"budget"} if n==25 else set())),
             "Repeated or changed heading")
    rows = list(table)
    _require(len(rows)==8,"Unexpected number of accounts")
    return rows


def assess():
    scores, benchmarks = {}, {}
    for number in PINS:
        rows = _rows(number)
        scores[str(number)] = {w:counts([r for r in rows if r["window"]==w]) for w in WINDOWS}
        for r in rows:
            key = "|".join(r[k] for k in ("window","feed","micro"))
            value = {k:r[k] for k in ("passive","control")}
            _require(benchmarks.setdefault(key,value)==value,"Benchmark differs for the same case")
    _require(len(benchmarks)==8,"Incomplete benchmark table")
    return scores,dict(sorted(benchmarks.items()))
