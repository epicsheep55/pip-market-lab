"""Post-score readback. No new decisions or simulated market activity."""
from collections import defaultdict
import csv
from datetime import date, timedelta
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT.parent.parent/"three_places"
PRIMARY = "ea7e7dc869f3cc1d7d852cf6c985ac242240f4a4938c216560b19fa56758fafb"
PANEL = "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"


def check(value):
    if not value:
        raise ValueError("Readback disagreement")


def digest(data):
    return sha256(data).hexdigest()


def verified(path, key):
    check(path == path.resolve() and path.is_file())
    data = path.read_bytes()
    check(digest(data) == key)
    return data


def records(data):
    return list(csv.DictReader(io.StringIO(data.decode())))


def save(name, rows):
    path = ROOT / name
    check(path.parent == ROOT and path.resolve() == path)
    if isinstance(rows, list):
        out = io.StringIO(newline="")
        writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        data = out.getvalue().encode()
    else:
        data = (json.dumps(rows, sort_keys=True, indent=2)+"\n").encode()
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
    check(path.read_bytes() == data)
    return digest(data)


def run():
    receipt = json.loads(verified(ROOT/"Computed.json", PRIMARY))
    inputs = {k: verified(ROOT/k, v) for k, v in receipt["files"].items()}
    source = json.loads(verified(SOURCE/"Source.json", PANEL))
    prices = {}
    for name, key in source["sources"].items():
        if name.startswith("prices/"):
            prices[Path(name).stem] = {date.fromisoformat(row["date"]): Fraction(row["close"])
                 for row in records(verified(SOURCE/name, key))}
    check(len(prices) == 12)

    def scenario(row):
        return row["window"], row["cost"], row["mode"]

    totals = {scenario(item): item for item in json.loads(inputs["Accounts.json"])}
    sales = defaultdict(list)
    for r in records(inputs["Sales.csv"]):
        sales[scenario(r)].append(r)
    contributions = []
    for (w,c,m), a in totals.items():
        if m == "Cash":
            continue
        for name in sorted(prices):
            saved = [r for r in sales[w,c,m] if r["ticker"] == name]
            gross = sum(int(r["gross"]) for r in saved)
            net = sum(int(r["net"]) for r in saved)
            charges = sum(int(r["costs"]) for r in saved)
            check(net == a["per_asset"].get(name, 0) == gross-charges)
            check(len(saved) == a["count_by_asset"].get(name, 0))
            contributions.append(dict(window=w, cost=c, mode=m, ticker=name, sales=len(saved),
                   gross=gross, costs=charges, net=net,
                   difference_vs_keep=net-totals[w,c,"Keep"]["per_asset"].get(name, 0)))
        check(sum(r["net"] for r in contributions[-12:]) == a["net"])

    delayed = []
    for r in records(inputs["Paired.csv"]):
        if r["mode"] != "Absolute" or r["group"] != "later":
            continue
        d = date.fromisoformat(r["keep_exit"])
        start, end = d-timedelta(days=30), d-timedelta(days=2)
        returns = {s: x[end]/x[start]-1 for s,x in prices.items()}
        bench = sum(returns[t] for t in ("BTC","ETH","BNB"))/3
        symbol = r["ticker"]
        rank = sorted(returns, key=lambda t: (-returns[t], t)).index(symbol)+1
        check(d.weekday() == 0 and returns[symbol] > 0 and rank > 5)
        check(r["candidate_exit"] > r["keep_exit"])
        found = {}
        for mode in ("Keep","Absolute"):
            item, = [x for x in sales[r["window"],r["cost"],mode]
                     if x["entry"] == r["entry"] and x["ticker"] == symbol]
            found[mode] = item
        check(found["Keep"]["reason"] == "rank" and found["Absolute"]["first_below5"] == str(d))
        check(int(found["Absolute"]["net"])-int(found["Keep"]["net"]) == int(r["delta"]))
        delayed.append(dict(window=r["window"], cost=r["cost"], ticker=symbol, entry=r["entry"],
               keep_exit=str(d), absolute_exit=r["candidate_exit"], start=str(start), end=str(end),
               rank=rank, own_pct=f"{float(returns[symbol]*100):.6f}", reference_pct=f"{float(bench*100):.6f}",
               keep_net=int(r["keep_net"]), absolute_net=int(r["candidate_net"]), difference=int(r["delta"])))
    examples = {}
    for window in ("early","later"):
        rows = [r for r in delayed if r["cost"] == "standard" and r["window"] == window]
        largest = max(rows,key=lambda x: abs(x["difference"]))
        difference = sum(x["difference"] for x in rows)
        examples[window] = dict(largest_absolute_effect=largest, paired_later_count=len(rows),
                                difference=difference, other_difference=difference-largest["difference"])

    denials = records(inputs["Declined.csv"])
    caps = {}
    for m in ("Keep", "Absolute", "Relative"):
        rejected = [r for r in denials if scenario(r) == ("later","stress",m)]
        first = rejected[0]
        stressed = sales["later","stress",m]
        ordinary = sales["later","standard",m]
        earlier = [r for r in ordinary if r["exit"] < first["date"]]
        keys = lambda rows: [(r["entry"],r["ticker"],r["exit"],r["reason"]) for r in rows]
        check(keys(stressed) == keys(earlier))
        check(all(x["entry"] >= first["date"] for x in ordinary[len(earlier):]))
        check(int(first["free"]) == int(first["settled"]) == int(stressed[-1]["cash"]))
        threshold = int(first["required"])*10
        check(int(first["settled"]) < threshold)
        caps[m] = dict(first=first["date"], last_sale=stressed[-1]["exit"], threshold=threshold,
            available=int(first["free"]), shortfall=threshold-int(first["settled"]),
            shared_sales=len(earlier), later_standard_sales=len(ordinary)-len(earlier),
            requests=len(rejected), distinct_days=len({r["date"] for r in rejected}))

    data = {"primary":PRIMARY,"source":PANEL,"scope":digest((ROOT/"Readback.md").read_bytes()),
            "method":digest(Path(__file__).read_bytes()), "units":"integer microdollars",
            "examples":examples, "higher_cost_limits":caps,
            "names":save("Contributions.csv", contributions),"delays":save("Longer.csv", delayed)}
    print(save("Readback.json",data),len(contributions),len(delayed))


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    run()
