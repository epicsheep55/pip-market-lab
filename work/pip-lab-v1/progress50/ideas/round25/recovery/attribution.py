"""Reconcile archived matched daily and capped results. No price or rule imports."""
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
NEW = HERE.parent
OLD = NEW.parents[1] / "source"
assert __debug__
seal = (NEW / "Agreement.json").read_bytes()
assert hashlib.sha256(seal).hexdigest() == "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9"
agreement = json.loads(seal)
pins = {
    OLD: {"Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
          "Reviews.csv": "cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
          "Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2"},
    NEW: agreement["files"],
}


def records(folder, kind):
    name = kind + ".csv"
    content = (folder / name).read_bytes()
    assert hashlib.sha256(content).hexdigest() == pins[folder][name]
    by_case = defaultdict(dict)
    for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
        if folder == OLD and (row["mode"] != "daily" or row["signal"] != row["execution"]):
            continue
        case = row["window"], row.get("feed", row.get("signal")), row["micro"]
        k = row.get("decision"), row.get("symbol")
        assert k not in by_case[case]
        by_case[case][k] = row
    assert set(by_case) == {tuple(k.split("|")) for k in agreement["comparisons"]}
    return by_case


def split(out, prefix, amounts):
    gains = [n for n in amounts if n > 0]
    losses = [n for n in amounts if n < 0]
    for suffix, val in (("count", len(amounts)), ("wins", len(gains)), ("losses", len(losses)),
                        ("positive", sum(gains, D(0))), ("negative", sum(losses, D(0))),
                        ("net", sum(amounts, D(0)))):
        out[prefix + "_" + suffix] = val


def validate(a, r, sales):
    assert {k for k, row in r.items() if row["status"] == "bought"} == set(sales)
    assert int(a["sales"]) == len(sales) and int(a["unresolved"]) == int(a["missing"]) == 0
    net = {k: D(s["net"]) for k, s in sales.items()}
    gross = sum(D(s["gross"]) for s in sales.values())
    assert gross == D(a["gross"])
    assert sum(net.values()) == D(a["cash"]) - 8 == gross - D(a["cost"])
    return net


old, new = [[records(folder, kind) for kind in ("Accounts", "Reviews", "Sales")] for folder in (OLD, NEW)]
results = []
for k in old[0]:
    a, b = (source[0][k][None, None] for source in (old, new))
    x, y = (source[1][k] for source in (old, new))
    assert x.keys() == y.keys() and D(a["cash"]) == D(b["control"])
    check = agreement["comparisons"]["|".join(k)]
    assert Counter(t["status"] for t in y.values()) == check["counts"]
    first, second = validate(a, x, old[2][k]), validate(b, y, new[2][k])
    common = first.keys() & second.keys()
    assert len(common) == check["common_daily_lots"]
    out = dict(zip(("window", "feed", "micro"), k))
    split(out, "old_only", [first[i] for i in first.keys() - common])
    split(out, "new_only", [second[i] for i in second.keys() - common])
    split(out, "common_change", [second[i] - first[i] for i in common])
    out.update(common_old_net=sum(first[i] for i in common), common_new_net=sum(second[i] for i in common),
               gross_change=D(b["gross"]) - D(a["gross"]), cost_saving=D(a["cost"]) - D(b["cost"]),
               net_change=D(b["cash"]) - D(a["cash"]))
    assert out["common_new_net"] - out["common_old_net"] == out["common_change_net"]
    assert out["new_only_net"] - out["old_only_net"] + out["common_change_net"] == out["net_change"]
    assert out["gross_change"] + out["cost_saving"] == out["net_change"]
    results.append({f: format(n, "f") if isinstance(n, D) else n for f, n in out.items()})
assert len(results) == 8
buf = io.StringIO(newline="")
writer = csv.DictWriter(buf, fieldnames=list(results[0]), lineterminator="\n")
writer.writeheader()
writer.writerows(results)
output = HERE / "Attribution.csv"
payload = buf.getvalue().encode("ascii")
if not output.exists():
    with output.open("xb") as f:
        f.write(payload)
assert output.read_bytes() == payload
print(buf.getvalue(), hashlib.sha256(payload).hexdigest())
