"""A necessary first-payment test. No simulations, withdrawals or new market data."""
import csv
import io
import json
import sys
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGIN = HERE.parents[2] / "pulse33"


def read(file, pin):
    raw = file.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError(file.name)
    return raw.decode("utf8")


def cents(amount):
    return format(amount, ".2f")


def summary():
    if sys.version_info[:2] != (3, 12):
        raise ValueError("Python 3.12 required")
    ledger = list(csv.DictReader(io.StringIO(read(HERE / "Cases.csv",
        "205a78dfade3cf3931aff68a033a6bcbc152e2d57eb02bcaf13539590a5f1e41"))))
    stock = json.loads(read(ORIGIN / "ideas/critic/Check.json",
        "b205cfd98b6709edf50c44d517828c8541013b929464d47eff94010415a0e403"))["cases"]
    crypto = list(csv.DictReader(io.StringIO(read(ORIGIN / "robustness/Months.csv",
        "6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71"))))
    data = []
    for r in ledger:
        key = r["period"], r["fee"], r["rule"]
        if r["market"] == "crypto":
            sample, = [x for x in crypto if D(x["budget_usd"]) == 40000 and
                       x["month"] == r["start"] and (x["span"], x["cost"], x["strategy"]) == key]
            value = D(sample["liquidation_usd"])
            if value != D(40000) + D(sample["change_usd"]):
                raise ValueError("first change")
            cash = sample["cash_usd"]
            positions = int(sample["open_positions"])
        else:
            case, = [x for x in stock if x["capital"] == 40000 and
                     (x["period"], x["cost"], x["rule"]) == key]
            sample = case["monthly"][0]
            if sample["month"] != r["start"]:
                raise ValueError("stock dates")
            value = D(sample["closing"])
            cash = str(value) if key[2] == "cash" else None
            positions = 0 if key[2] == "cash" else None
        data.append(dict(market=r["market"], cost=r["fee"], rule=r["rule"], period=r["period"],
                         month=r["start"], value_usd=str(value), cash_usd=cash,
                         open_positions=positions, shortfall_usd=cents(44000 - value)))
    if len(data) != 34 or len({(x["market"], x["cost"], x["rule"], x["period"]) for x in data}) != 34:
        raise ValueError("scenario coverage")
    maxima = []
    for market, cost in sorted({(r["market"], r["cost"]) for r in data}):
        group = [r for r in data if (r["market"], r["cost"]) == (market, cost)]
        invested = [r for r in group if r["rule"].lower() != "cash"]
        best = max(D(r["value_usd"]) for r in group)
        invested_best = max(D(r["value_usd"]) for r in invested)
        maxima.append(dict(market=market, cost=cost, cases=len(group), maximum_usd=cents(best),
             shortfall_usd=cents(44000 - best), winners=[r["rule"] for r in group if D(r["value_usd"]) == best],
             invested_maximum_usd=cents(invested_best), invested_shortfall_usd=cents(44000 - invested_best),
             invested_winners=[r["rule"] for r in invested if D(r["value_usd"]) == invested_best]))
    return dict(cases=len(data), at_least_44000=sum(D(r["value_usd"]) >= 44000 for r in data),
                maxima=maxima, rows=data, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest())


if __name__ == "__main__":
    result = summary()
    content = (json.dumps(result, indent=2) + "\n").encode("ascii")
    out = HERE / "First.json"
    if not out.exists():
        with out.open("xb") as stream:
            stream.write(content)
    elif out.read_bytes() != content:
        raise ValueError("different First.json, keep original")
    print(json.dumps(result["maxima"], indent=2))
