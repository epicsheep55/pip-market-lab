"""Explain the two complete size-versus-usual comparisons, without ranking or replay."""
import csv
from decimal import Decimal as D
from hashlib import file_digest
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "affordable"
HASHES = {
    "Agreement.json": "cd066df113e49e0ca83a446bb04c6f1569ded1e688869cc6cafcaa34f01a44b1",
    "Accounts.csv": "6eab9454af28a1ca664acbca2efe88099c93dd4845c4224a22a318dbf612fd11",
    "Sales.csv": "61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0",
}
PERIODS = ["early", "later"]
FEES = [0, 200, 310, 3100]
RULES = ["usual", "size"]


def records(filename):
    with (STUDY / filename).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            p, m, s = row["period"], int(row["micro"]), row["strategy"]
            if p in PERIODS and m in FEES and s in RULES:
                yield (p, m, s), row


def prepare():
    for name, digest in HASHES.items():
        with (STUDY / name).open("rb") as f:
            assert file_digest(f, "sha256").hexdigest() == digest
    agreement = json.loads((STUDY / "Agreement.json").read_text(encoding="utf-8"))
    assert agreement["match"] and agreement["accounts"] == 48 and agreement["sales"] == 4569
    summaries = dict(records("Accounts.csv"))
    assert len(summaries) == 16
    ledgers = {key: {} for key in summaries}
    cash = dict.fromkeys(summaries, D(8))
    for key, row in records("Sales.csv"):
        identity = row["entry"], row["symbol"]
        assert identity not in ledgers[key]
        q, buy, sale, net, gross = [D(row[k]) for k in ("units", "buy", "sell", "net", "gross")]
        f = D(key[1]) / 10**6
        assert D(row["debit"]) == q * buy * D("1.001") + f
        assert D(row["credit"]) == q * sale * D("0.999") - f
        price = gross - q * (sale - buy)
        fee = q * (buy + sale) / 1000
        assert net == gross - price - fee - 2 * f
        cash[key] += net
        assert cash[key] == D(row["settled"])
        ledgers[key][identity] = dict(net=net, gross=gross, price=price, fee=fee,
                                      fixed=2*f, principal=q*buy, units=q, exit=row["exit"],
                                      buy=buy, sale=sale, decision=row["decision"])
    for key, ledger in ledgers.items():
        a = summaries[key]
        assert len(ledger) == int(a["sales"]) and int(a["missing"]) == int(a["unresolved"]) == 0
        assert cash[key] == D(a["cash"]) == 8 + D(a["total_net"])
        assert sum(x["gross"] for x in ledger.values()) == D(a["gross"])
        assert D(a["gross"]) - D(a["total_net"]) == D(a["cost"])
    print(len(ledgers), "ledgers,", sum(len(v) for v in ledgers.values()), "settled sale rows")
    return summaries, ledgers


def compare(summaries, ledgers):
    for period in PERIODS:
        for micro in FEES:
            a, b = [ledgers[period, micro, rule] for rule in RULES]
            kept = a.keys() & b.keys()
            displaced = a.keys() - b.keys()
            added = b.keys() - a.keys()
            assert all(a[k] == b[k] for k in kept)
            def change(field):
                return sum(b[k][field] for k in added) - sum(a[k][field] for k in displaced)
            gross, price, prop, fixed = [change(k) for k in ("gross", "price", "fee", "fixed")]
            net = change("net")
            assert gross - price - prop - fixed == net == D(summaries[period, micro, "size"]["delta"])
            assert fixed == D(2 * micro * (len(b) - len(a))) / 10**6
            result = dict(period=period, micro=micro, usual_n=len(a), size_n=len(b),
                          retained=len(kept), displaced=len(displaced), added=len(added),
                          displaced_net=sum(a[k]["net"] for k in displaced),
                          added_net=sum(b[k]["net"] for k in added),
                          extra_principal=change("principal"), gross_change=gross, extra_price_tick=price,
                          extra_percentage=prop, extra_nonfixed=price+prop, extra_fixed=fixed, net_change=net)
            for rule, book in zip(RULES, (a, b)):
                totals = {}
                for (_, symbol), sale in book.items():
                    totals[symbol] = totals.get(symbol, D(0)) + sale["net"]
                top = max(totals, key=totals.get)
                assert totals[top] > 0 and list(totals.values()).count(totals[top]) == 1
                gross_all = sum(r["gross"] for r in book.values())
                no_top = [r for (_, symbol), r in book.items() if symbol != top]
                assert 8 + sum(r["net"] for r in no_top) == D(summaries[period, micro, rule]["no_asset"])
                result[rule + "_top"] = top
                result[rule + "_free_cash"] = 8 + gross_all
                result[rule + "_free_no_top"] = 8 + sum(r["gross"] for r in no_top)
            yield result


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12)
    rows = list(compare(*prepare()))
    with (HERE / "Deltas.csv").open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=rows[0])
        out.writeheader()
        out.writerows(rows)
    print(len(rows), "comparisons, exact net agreement")
