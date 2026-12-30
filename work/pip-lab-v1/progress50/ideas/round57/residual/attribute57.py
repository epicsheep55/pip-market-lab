"""PIP-419. Reconcile fixed D+1 ledgers and compare the two recorded fees."""
import csv
from decimal import Decimal as D, Inexact, localcontext
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parent / "round49/residual"
PLAN = "f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139"
assert sha256((prior / "attribute49.py").read_bytes()).hexdigest() == (
    "9ff36be6be35d5d3544705373fb8daf6768f5a237937f3c92bef43ba8f4f72e0")
sys.path.insert(0, str(prior))
import attribute49 as fixed

SIDE = D(".0002")
ROUND = SIDE * 2
METRICS = "sales gross cost margin cost_to_gross top top_to_margin".split()
BRIDGE = ["strategy", "window", "feed"] + [
    f"{level}_{m}" for level in ("base", "extra") for m in METRICS
] + ("same_size resized lost added direct_fixed_delta resized_delta lost_delta "
     "added_delta gross_delta cost_delta margin_delta").split()


def ratio(amount, divisor):
    return str(Fraction(amount) / Fraction(divisor)) if divisor > 0 else ""


def inspect(account, book, side):
    """Check dollar identities using the published fills. Gross uses unadjusted prices."""
    assert account["missing"] == account["unresolved"] == "0"
    totals = fixed.fixed.totals(book)
    assert len(book) == int(account["sales"])
    assert totals["cash"] == D(account["cash"])
    assert totals["no_asset"] == D(account["no_asset"]) and totals["top"] == account["top"]
    gross = D(0)
    for trade in book.values():
        q, buy, sell, debit, credit, g = (D(trade[k]) for k in
                                         ("units", "buy", "sell", "debit", "credit", "gross"))
        assert q > 0 and debit == q * buy * D("1.001") + side
        assert credit == q * sell * D(".999") - side
        assert g >= credit - debit + 2 * side
        gross += g
    margin = totals["cash"] - 8
    cost = gross - margin
    assert gross == D(account["gross"]) and cost == D(account["cost"])
    return [len(book), gross, cost, margin, ratio(cost, gross), totals["top"],
            ratio(totals["top_net"], margin)]


def bridge(base_account, base, extra_account, extra):
    """Attribute extra minus base. Count the extra case's fixed fees exactly once."""
    a = inspect(base_account, base, D(0))
    b = inspect(extra_account, extra, SIDE)
    common = base.keys() & extra.keys()
    lost, added = base.keys() - common, extra.keys() - common
    resized = 0
    size_effect = D(0)
    for t in sorted(common):
        old, new = base[t], extra[t]
        for field in ("symbol", "entry", "exit", "reason"):
            assert old[field] == new[field], (t, field)
        for field in ("buy", "sell"):
            assert D(old[field]) == D(new[field]), (t, field)
        q0, q1 = D(old["units"]), D(new["units"])
        n0, n1 = D(old["net"]), D(new["net"]) + ROUND
        assert q0 * D(new["gross"]) == q1 * D(old["gross"])
        assert q0 * n1 == q1 * n0
        if q0 != q1:
            resized += 1
            size_effect += n1 - n0
        else:
            assert n1 == n0
    direct = -ROUND * len(extra)
    lost_effect = -sum((D(base[t]["net"]) for t in lost), D(0))
    added_effect = sum((D(extra[t]["net"]) + ROUND for t in added), D(0))
    gross, cost, net = (b[j] - a[j] for j in (1, 2, 3))
    assert gross - cost == net == direct + size_effect + lost_effect + added_effect
    return [*a, *b, len(common) - resized, resized, len(lost), len(added),
            direct, size_effect, lost_effect, added_effect, gross, cost, net]


def tables(daily, previous, current):
    with localcontext() as ctx:
        ctx.prec = 96
        ctx.traps[Inexact] = True
        output = fixed.tables(daily, current, False) | fixed.tables(previous, current, True)
        repeated, fees = [fixed.OVERLAP], [BRIDGE]
        for name, data in (("daily", daily), ("PIP-388", previous), ("PIP-419", current)):
            accounts, books = data[:2]
            for feed, fee in product(("kucoin", "binance"), ("0", "200")):
                row = fixed.overlap(books["full", feed, fee], books["restart", feed, fee],
                                    "2026-08-01T00:00Z")
                repeated.append([name, feed, fee, *row])
            if name != "daily":
                for window, feed in product(("full", "restart"), ("kucoin", "binance")):
                    x, y = (window, feed, "0"), (window, feed, "200")
                    row = bridge(accounts[x][""], books[x], accounts[y][""], books[y])
                    fees.append([name, window, feed, *row])
        output["Repeated.csv"], output["FeeBridge.csv"] = repeated, fees
        assert len(output) == 10 and all(len(r) == len(t[0]) for t in output.values() for r in t)
        return output


def report(pin):
    fixed.fixed.checked(release / "Plan.md", PLAN)
    current = fixed.load(release, pin)
    daily = fixed.load(release.parents[1] / "source")
    previous = fixed.load(release.parent / "round47", fixed.R47)
    output = tables(daily, previous, current)
    assert not any((here / name).exists() for name in output)
    for name, rows in output.items():
        path = here / name
        with path.open("x", encoding="ascii", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows(rows)
        print(name, len(rows) - 1, sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    assert len(sys.argv) == 3 and sys.argv[1] == "--release"
    report(sys.argv[2])
