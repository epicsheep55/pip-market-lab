"""PIP-402. Read closed PIP-388 tables only. No identifiers leave the audit."""
import csv
from decimal import Decimal as D, localcontext
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "ideas/round47"
PINS = {
    "Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    "Sales.csv": "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7",
    "Accounts.csv": "d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
}


def _read(name):
    path = BASE / name
    if path.resolve(strict=True) != path:
        raise ValueError("redirected source")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != PINS[name]:
        raise ValueError("unreviewed table")
    return raw.decode("utf-8")


def _leaders(values):
    largest = max(values)
    return [i for i, v in enumerate(values, 1) if v == largest]


def check():
    if not __debug__:
        raise ValueError("assertions required")
    release = json.loads(_read("Release.json"))
    assert release["historical"] is True and release["accepted_for_live_use"] is False
    assert release["new_quote_pairs"] == 0
    for name in ("Sales.csv", "Accounts.csv"):
        assert release["files"][name] == PINS[name]
    text = _read("Sales.csv")
    sales = list(csv.DictReader(StringIO(text), strict=True))
    accounts = list(csv.DictReader(StringIO(_read("Accounts.csv")), strict=True))
    assert len(sales) == len(text.splitlines()) - 1 == release["verified"]["Sales"] == 678
    assert len(accounts) == release["verified"]["Accounts"] == 8
    with localcontext(prec=60):
        net = [D(x["credit"]) - D(x["debit"]) for x in sales]
        gross = [D(x["gross"]) for x in sales]
        assert all(v == D(x["net"]) for x, v in zip(sales, net, strict=True))
        assert _leaders(net) == _leaders(list(map(abs, net))) == [22]
        assert _leaders(gross) == [22, 170]
        assert _leaders([x.quantize(D(".01")) for x in net]) == [22, 170]
        ratios = [Fraction(v) / Fraction(x["debit"]) for v, x in zip(net, sales, strict=True)]
        assert _leaders(ratios) == [22]
        winner, second = sales[21], sales[169]
        assert sorted(net, reverse=True)[:2] == [net[21], net[169]]
        assert net[21] == D(".3558598890") and net[169] == D(".3554598890")
        assert gross[21] == D(".3590466") and net[21] - net[169] == D(".0004")
        assert (winner["micro"], second["micro"]) == ("0", "200")
        assert D(second["debit"]) - D(winner["debit"]) == D(winner["credit"]) - D(second["credit"]) == D(".0002")
        event = ("feed", "symbol", "decision", "entry", "exit", "units", "buy", "sell")
        assert [i for i, x in enumerate(sales, 1) if all(x[k] == winner[k] for k in event)] == [22, 170]
        account_key = release["key"]
        assert account_key == ["window", "feed", "micro"]
        for account in accounts:
            group = [v for x, v in zip(sales, net, strict=True) if all(x[k] == account[k] for k in account_key)]
            assert len(group) == int(account["sales"]) and account["missing"] == account["unresolved"] == "0"
            assert D(account["cash"]) - D(account["no_best"]) == max(group)
        return {
            "source": "ideas/round47/Sales.csv", "sha256": PINS["Sales.csv"],
            "historical_sale_rows": len(sales), "account_groups_reconciled": len(accounts),
            "ordinal_basis": "1-based data records, header excluded",
            "winner_ordinal": 22, "csv_line": 23, "debit": winner["debit"], "credit": winner["credit"],
            "net": winner["net"], "gross": winner["gross"], "modeled_cost": str(gross[21] - net[21]),
            "maximum_net_ordinals": _leaders(net), "maximum_absolute_net_ordinals": _leaders(list(map(abs, net))),
            "maximum_net_over_debit_ordinals": _leaders(ratios),
            "maximum_gross_ordinals": _leaders(gross), "rounded_cent_leaders": [22, 170],
            "second_ordinal": 170, "second_net": second["net"], "same_market_event": True,
            "extra_per_side": "0.0002", "exact_difference": "0.0004",
            "interpretation": "One historical event priced under two charge settings. No independent repeat.",
            "live_approval": False,
        }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
