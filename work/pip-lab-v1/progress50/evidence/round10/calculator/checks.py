"""Synthetic ballot boundaries and reconciliation from the exported cash ledger."""
import json
from collections import Counter, defaultdict
from decimal import Decimal as D

from derive import HERE, choice, digest, load_csv, summarize


def fixtures():
    cases = [
        ((), (), ""),
        (("TAO",), (), ""),
        (("TAO", "TAO"), (), "TAO"),
        (("TAO", "TAO", "BTC", "BTC"), (), ""),
        (("TAO", "TAO", "BTC", "BTC"), ("TAO",), "BTC"),
        (("TAO", "TAO", "BTC"), ("TAO",), ""),
        (("TAO", "TAO", "TAO", "BTC", "BTC"), ("TAO",), "BTC"),
        (("TAO", "TAO", "ZEC", "ZEC", "BTC", "BTC"), ("TAO", "ZEC"), "BTC"),
        (("TAO", "TAO", "TAO", "BTC", "BTC", "ETH", "ETH"), ("TAO",), ""),
        (("TAO", "TAO", "TAO", "BTC", "BTC"), ("BTC",), "TAO"),
    ]
    for raw, omitted, expected in cases:
        assert choice(raw + ("",) * (9 - len(raw)), set(omitted)) == expected
    example = summarize("early", "TAO", ["TAO", "TAO", "", "SOL"], ["BTC", "", "BTC", "SOL"], "")
    assert (example["changed"], example["new_from_tie"], example["lost"], example["alternate"],
            example["abstained"]) == (3, 1, 2, 1, 1)
    return len(cases)


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    tests = fixtures()
    for record in ("Frozen.json", "Receipt.json"):
        receipt = json.loads((HERE / record).read_bytes())
        assert all(digest(HERE / path) == pin for path, pin in receipt["outputs"].items())
    assert digest(HERE / "price.py") == receipt["price_sha256"]
    choices = {(r["period"], r["omitted"], r["decision_utc"]): r["symbol"] for r in load_csv(HERE / "Choices.csv")}
    ref = {(r["period"], r["micro"]): r for r in load_csv(HERE / "Controls.csv")}
    sales = defaultdict(list)
    for t in load_csv(HERE / "Sales.csv"):
        assert t["symbol"] == choices[t["period"], t["omitted"], t["decision"]]
        assert t["symbol"] not in t["omitted"].split("+")
        sales[t["period"], t["omitted"], t["micro"]].append(t)
    accounts = load_csv(HERE / "Accounts.csv")
    assert len(sales) == len(accounts) == 32
    for r in accounts:
        p, omitted, fee = r["period"], r["omitted"], r["micro"]
        prior = ref[p, fee]
        assert r["usual"] == prior["weekly"] and r["passive"] == prior["passive"]
        balance = peak = D(8)
        best = loss = D(0)
        last_exit = ""
        ticker = Counter()
        records = sales[p, omitted, fee]
        for t in records:
            assert last_exit < t["decision"] < t["entry"] <= t["exit"]
            last_exit = t["exit"]
            q, buy, sell, charge = D(t["units"]), D(t["buy"]), D(t["sell"]), D(fee) / 1000000
            debit = q * buy * D("1.001") + charge
            credit = q * sell * D(".999") - charge
            assert q * buy >= D(".42") and debit <= min(D(".62"), balance / 10)
            assert debit == D(t["debit"]) and credit == D(t["credit"])
            balance += credit - debit
            assert balance == D(t["settled"])
            peak = max(peak, balance)
            loss = max(loss, peak - balance)
            best = max(best, credit - debit)
            ticker[t["symbol"]] += credit - debit
        assert len(records) == int(r["sales"]) and balance == D(r["cash"])
        assert D(r["no_best"]) == balance - best and D(r["no_asset"]) == balance - max([D(0), *ticker.values()])
        assert loss == D(r["drawdown"])
    info = dict(synthetic_panels=tests, classification_checked=True, accounts_reconciled=len(accounts),
                ledger_rows_checked=sum(map(len, sales.values())), checks_sha256=digest(HERE / "checks.py"))
    (HERE / "Audit.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
