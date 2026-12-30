"""Read the four frozen files only. No price simulation or new nominations."""
import csv
import hashlib
import json
import sys
from decimal import Decimal as D, getcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
SERIES = ("original", "robustness/omit_jump", "costs/impulse")
SPANS = ("all", "recent")
CHARGES = (0, 200, 310, 3100)
KEYS = [(rule, span, fee) for rule in SERIES for span in SPANS for fee in CHARGES]
getcontext().prec = 60


def stream(name):
    with (BASE / name).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def emit(name, rows):
    with (HERE / name).open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def load():
    hashes = {}
    for name in ("Screen.json", "Accounts.csv", "Sales.csv", "Pairs.csv"):
        with (BASE / name).open("rb") as f:
            hashes[name] = hashlib.file_digest(f, "sha256").hexdigest()
    screen = json.loads((BASE / "Screen.json").read_text(encoding="utf-8-sig"))
    assert hashes["Screen.json"] == "6cb3ac9db5a2fd5c2bc17a130658b637c8f54af98f36f14558e00ac4038ebf30"
    assert hashes["Pairs.csv"] == "da53d1ee8c58ceabf12866d04863879d021c8616131b33c59da7ba7e0cf76441"
    assert hashes["Accounts.csv"] == screen["accounts"]
    assert hashes["Sales.csv"] == screen["trades"]
    assert not screen["passed"]
    for rule in SERIES[1:]:
        record = screen["checks"][rule]
        assert not record["qualified"]
        for fee in ("0", "200"):
            assert [k for k, v in record["conditions"][fee].items() if not v] == ["no_asset"]
    pairs = list(stream("Pairs.csv"))
    assert len(pairs) == 300 == len({tuple(sorted((r["a"], r["b"]))) for r in pairs})
    near = [r for r in pairs if 100 * int(r["same_nonempty"]) >= 95 * int(r["union"])]
    assert len(near) == 1 and {near[0]["a"], near[0]["b"]} == {"costs/range_room", "original"}
    accounts, sales = {}, {k: {} for k in KEYS}
    getkey = lambda r: (r["rule"], r["span"], int(r["micro"]))
    for row in stream("Accounts.csv"):
        key = getkey(row)
        if key in sales:
            assert key not in accounts
            accounts[key] = row
    assert set(accounts) == set(sales)
    balances = dict.fromkeys(KEYS, D(8))
    last_exit = dict.fromkeys(KEYS, "")
    for row in stream("Sales.csv"):
        key = getkey(row)
        if key not in sales:
            continue
        event = row["symbol"], row["entry"]
        assert event not in sales[key]
        assert last_exit[key] < row["decision"] < row["entry"] <= row["exit"]
        last_exit[key] = row["exit"]
        units, buy, sell, gross, debit, credit, net = (
            D(row[name]) for name in "units buy sell gross debit credit net".split())
        f = D(key[2]) / 1_000_000
        assert debit == buy * units * D("1.001") + f
        assert credit == sell * units * D("0.999") - f
        price = gross - (sell - buy) * units
        percentage = (buy + sell) * units / 1000
        assert net == credit - debit == gross - price - percentage - 2 * f
        balances[key] += net
        assert balances[key] == D(row["settled"])
        sales[key][event] = dict(gross=gross, price=price, percentage=percentage,
                                fixed=2 * f, net=net, units=units, exit=row["exit"])
    for key, events in sales.items():
        a = accounts[key]
        assert len(events) == int(a["sales"]) and int(a["unresolved"]) == int(a["missing"]) == 0
        assert balances[key] == D(a["cash"]) == D(8) + D(a["total_net"])
        assert sum(x["gross"] for x in events.values()) == D(a["gross"])
        assert D(a["gross"]) - D(a["cost"]) == D(a["total_net"])
        top = max(x["net"] for x in events.values())
        by_asset = {}
        for (symbol, _), x in events.items():
            by_asset[symbol] = by_asset.get(symbol, D(0)) + x["net"]
        assert balances[key] - top == D(a["no_best"])
        assert balances[key] - max(D(0), max(by_asset.values())) == D(a["no_asset"])
        if key[0] in SERIES[1:] and key[1] == "all":
            assert max(by_asset, key=by_asset.get) == "ZEC"
    print(len(sales), "accounts reconciled from", sum(map(len, sales.values())), "settled sale rows")
    return accounts, sales, {"source_sha256": hashes, "overlap_at_least_95_percent": near}


def compare(accounts, sales):
    bridge, groups = [], []
    for name in SERIES[1:]:
        for span in SPANS:
            for fee in CHARGES:
                k0, k1 = ("original", span, fee), (name, span, fee)
                a, b = accounts[k0], accounts[k1]
                orig, other = sales[k0], sales[k1]
                shared = orig.keys() & other.keys()
                assert all(orig[e] == other[e] for e in shared)
                dropped = orig.keys() - other.keys()
                added = other.keys() - orig.keys()
                key = {"candidate": name, "span": span, "micro": fee}
                components = []
                for label, removed, inserted in (("shared", shared, shared),
                                                   ("dropped", dropped, set()),
                                                   ("added", set(), added)):
                    def delta(field):
                        return sum((other[e][field] for e in inserted), D(0)) - sum(
                            (orig[e][field] for e in removed), D(0))
                    parts = {"gross_change": delta("gross"), "price_saved": -delta("price"),
                             "percentage_saved": -delta("percentage"), "fixed_saved": -delta("fixed")}
                    assert sum(parts.values()) == delta("net")
                    components.append(parts)
                    groups.append(dict(**key, group=label, count=len(removed | inserted),
                                       **parts, net_change=delta("net")))
                totals = {col: sum(c[col] for c in components) for col in components[0]}
                improvement = D(b["cash"]) - D(a["cash"])
                assert improvement == sum(totals.values())
                assert totals["gross_change"] == D(b["gross"]) - D(a["gross"])
                assert improvement - totals["gross_change"] == D(a["cost"]) - D(b["cost"])
                assert totals["fixed_saved"] == D(2 * fee * (len(orig) - len(other))) / 1_000_000
                count_only = D(a["total_net"]) * len(other) / len(orig)
                same_count = D(b["total_net"]) * len(orig) / len(other)
                bridge.append(dict(**key, original_n=len(orig), candidate_n=len(other),
                                   shared=len(shared), dropped=len(dropped), added=len(added),
                                   shared_resized=sum(orig[e]["units"] != other[e]["units"] for e in shared),
                                   shared_changed_exit=sum(orig[e]["exit"] != other[e]["exit"] for e in shared),
                                   shared_gross=components[0]["gross_change"],
                                   dropped_gross=components[1]["gross_change"],
                                   added_gross=components[2]["gross_change"], **totals,
                                   net_change=improvement, original_cash=a["cash"], candidate_cash=b["cash"],
                                   candidate_no_best=b["no_best"], candidate_no_asset=b["no_asset"],
                                   count_only_cash=round(8 + count_only, 12),
                                   count_effect=round(count_only - D(a["total_net"]), 12),
                                   candidate_mean_at_original_count_cash=round(8 + same_count, 12)))
    assert len(bridge) == 16 and len(groups) == 48
    emit("Bridge.csv", bridge)
    emit("Groups.csv", groups)
    print("16 comparisons, 48 groups. Gross plus all savings matches every cash change exactly.")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    accounts, sales, receipt = load()
    compare(accounts, sales)
    (HERE / "Inputs.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
