"""Refund arithmetic on two retained ledgers. No repricing, resizing or reselection."""
import csv
import sys
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_FLOOR, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parents[1] / "evidence"
ZERO = D(0)


def read(folder, name, key, value):
    with (folder / name).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row[key] == value and row["micro"] in ("0", "200"):
                yield (row["period"], int(row["micro"])), row


def minimum_effect(t):
    # Rounded buy >= 1.001 * entry reference, sell <= .999 * exit reference.
    # For a stop the exit reference is min(open, .85 * rounded buy). This
    # changes neither inequality. Do not reverse any stop or infer a raw price.
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.rounding = ROUND_FLOOR
        return (t["purchase"] / 1001 + t["sale"] / 999).quantize(D("1e-12"))


def ledger(rows, a, micro):
    by_symbol = defaultdict(Counter)
    f = D(micro) / 1_000_000
    cash = D(8)
    for r in rows:
        q, b, s, debit, credit, net, settled = (
            D(r[field]) for field in "units buy sell debit credit net settled".split()
        )
        assert min(q, b, s) > 0 and r["reason"] in ("stop", "time")
        if r["reason"] == "stop":
            assert s <= D(".85") * b * D(".999")
        purchase, sale = q * b, q * s
        buy_fee, sell_fee = debit - purchase - f, sale - credit - f
        assert buy_fee == purchase / 1000 and sell_fee == sale / 1000
        assert credit - debit == net and cash + net == settled
        cash = settled
        by_symbol[r["symbol"]].update(
            sales=1, stops=int(r["reason"] == "stop"), purchase=purchase, sale=sale,
            paid=debit, received=credit, net=net, commission=buy_fee + sell_fee, fixed=2*f,
        )
    total = Counter()
    for symbol, t in by_symbol.items():
        total.update(t)
        assert t["sales"] == int(a[symbol + "_sales"]) and t["net"] == D(a[symbol + "_net"])
    for k in ("sales", "stops", "paid", "received", "commission", "fixed"):
        assert total[k] == D(a[k])
    assert total["purchase"] == D(a["principal"]) and cash == D(a["cash"])
    assert int(a["missing"]) == int(a["unresolved"]) == 0
    assert total["commission"] + total["fixed"] == D(a["fees"])
    assert D(a["fees"]) + D(a["adverse_ticks"]) == D(a["expenses"])
    assert D(a["adverse_ticks"]) >= minimum_effect(total)
    top = max(sorted(by_symbol), key=lambda s: by_symbol[s]["net"])
    assert top == a["best_asset"] and by_symbol[top]["net"] == D(a["asset_net"])
    assert cash - by_symbol[top]["net"] == D(a["no_asset"])
    return total, top, by_symbol


def refund(period, micro, scope, a, total, remove="", omitted=None):
    retained = total.copy()
    price = D(a["adverse_ticks"])
    if remove:
        retained.subtract(omitted)  # Keep negative contributions to net.
        lo = minimum_effect(retained)
        hi = price - minimum_effect(omitted)
        assert D(8) + retained["net"] == D(a["no_asset"])
    else:
        lo = hi = price
    assert ZERO <= lo <= hi <= price
    net = retained["net"]
    fees = retained["commission"] + retained["fixed"]
    explicit = net + fees
    assert explicit == retained["sale"] - retained["purchase"]
    low, high = explicit + lo, explicit + hi
    if not remove:
        assert low == high == net + D(a["expenses"])
    else:
        # Stress both extremes without relying on the 0.1% price model.
        assert explicit <= low <= high <= explicit + price
        assert explicit > 0 or explicit + price < 0
    return dict(period=period, micro=micro, scope=scope, dropped=remove,
                sales=retained["sales"], stops=retained["stops"], net=net,
                commission=retained["commission"], fixed=retained["fixed"], fees=fees,
                net_after_fees=explicit, price_effect_low=lo, price_effect_high=hi,
                net_after_all_low=low, net_after_all_high=high, actual_loss=max(ZERO,-net),
                loss_after_fees=max(ZERO,-explicit), loss_after_all_low=max(ZERO,-high),
                loss_after_all_high=max(ZERO,-low), all_cost_status="bounded" if remove else "exact")


def run():
    assert sys.version_info[:2] == (3, 12)
    results = []
    for source, key, value, periods in (
        ("round7", "strategy", "plurality", ("early", "later", "recent")),
        ("round10", "omitted", "ZEC", ("early", "later")),
    ):
        folder = EVIDENCE / source / "calculator"
        accounts = {}
        rows = defaultdict(list)
        for k, a in read(folder, "Accounts.csv", key, value):
            assert k not in accounts
            accounts[k] = a
        for k, row in read(folder, "Sales.csv", key, value):
            rows[k].append(row)
        assert set(accounts) == set(rows) == {(p, m) for p in periods for m in (0, 200)}
        for (p, m), a in accounts.items():
            total, top, by_symbol = ledger(rows[p, m], a, m)
            if source == "round7":
                results.append(refund(p, m, "plurality", a, total))
                results.append(refund(p, m, "drop_best_net", a, total, top, by_symbol[top]))
            else:
                assert "ZEC" not in by_symbol
                results.append(refund(p, m, "ZEC_unavailable", a, total))
    assert len(results) == 16
    with (HERE / "Refund.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print("Verified", sum(r["sales"] for r in results if not r["dropped"]),
          "sale rows across 10 accounts. Wrote 10 exact and 6 bounded comparisons.")


if __name__ == "__main__":
    run()
