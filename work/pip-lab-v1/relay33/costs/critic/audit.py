"""PIP-450. Exact audit of the recorded sale legs without price or order replay."""
import csv
from fractions import Fraction as F
from itertools import product
from pathlib import Path


def _sum(records):
    totals, prior = {}, {}
    for row in records:
        key = row["window"], row["feed"], int(row["micro"])
        t = totals.setdefault(key, dict(gross=F(0), cost=F(0), cash=F(8), sales=0,
                                        commissions=F(0), fixed=F(0), drag=F(0)))
        assert prior.get(key, "") < row["entry"] <= row["exit"], ("order or duplicate", key)
        prior[key] = row["exit"]
        qty, buy, sell, debit, credit, net, gross, settled = (
            F(row[name]) for name in "units buy sell debit credit net gross settled".split())
        assert min(qty, buy, sell) > 0
        purchased, sold = qty * buy, qty * sell
        fixed_leg = F(key[2], 1_000_000)
        assert debit - purchased == purchased / 1000 + fixed_leg, ("buy charge", key)
        assert sold - credit == sold / 1000 + fixed_leg, ("sale charge", key)
        booked = credit - debit
        assert booked == net and t["cash"] + booked == settled, ("settlement", key)
        # Only the reference gross is supplied. Drag is the remaining difference
        # from the two recorded adjusted amounts, never a second debit.
        commissions = (purchased + sold) / 1000
        drag = gross - (sold - purchased)
        cost = gross - booked
        assert drag >= 0 and cost == commissions + 2 * fixed_leg + drag
        t["sales"] += 1
        t["cash"] += booked
        t["gross"] += gross
        t["cost"] += cost
        t["commissions"] += commissions
        t["fixed"] += 2 * fixed_leg
        t["drag"] += drag
    for (window, feed, charge), t in totals.items():
        assert t["cash"] == 8 + t["gross"] - t["cost"]
        assert t["cost"] == t["commissions"] + t["fixed"] + t["drag"]
        assert t["fixed"] == F(charge * t["sales"], 500_000)
    return totals


def audit(path_to_csv: Path) -> dict:
    with path_to_csv.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        assert len(set(reader.fieldnames)) == len(reader.fieldnames)
        accounts = _sum(reader)
    assert accounts.keys() == set(product(("full", "restart"), ("kucoin", "binance"), (0, 200)))
    assert sum(t["sales"] for t in accounts.values()) == 564
    for window, charge in product(("full", "restart"), (0, 200)):
        k, b = (accounts[window, feed, charge] for feed in ("kucoin", "binance"))
        assert k["cash"] - b["cash"] == k["gross"] - b["gross"] + b["cost"] - k["cost"]
    return accounts


def tests():
    row = dict(window="full", feed="a", micro=200, entry="a", exit="b", units="1",
               buy=".5", sell=".51", debit=".5007", credit=".50929", net=".00859",
               gross=".0112", settled="8.00859")
    expected = dict(gross=F(".0112"), cash=F("8.00859"), cost=F(".00261"),
                    sales=1, commissions=F(".00101"), fixed=F(".0004"), drag=F(".0012"))
    assert _sum([row])["full", "a", 200] == expected
    # Two otherwise identical sales make the signed effect of extra fees explicit.
    free = row | dict(micro=0, debit=".5005", credit=".50949", net=".00899", settled="8.00899")
    baseline = _sum([free])["full", "a", 0]
    assert expected["cash"] - baseline["cash"] == baseline["cost"] - expected["cost"] == F("-.0004")
    mutations = [
        [row, row], [row | dict(settled="8.008591")], [row | dict(net=".00858")],
        [row | dict(gross=".00999")],
        [row | dict(debit=".5009", net=".00839", settled="8.00839")],
        [row | dict(credit=".50909", net=".00839", settled="8.00839")],
        [row | dict(credit=".50809", net=".00739", settled="8.00739")],
    ]
    for changed in mutations:
        try:
            _sum(changed)
        except AssertionError:
            continue
        raise AssertionError("Accepted an altered charge or cash movement")
    return 2 + len(mutations)
