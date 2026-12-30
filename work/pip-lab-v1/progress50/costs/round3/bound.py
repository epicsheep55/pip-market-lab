"""Base-charge arithmetic on two frozen closed ledgers. No strategy runs."""
import csv
from decimal import Decimal as D
from hashlib import file_digest
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = [
    ("Sales.csv", "span", "all", "settled",
     "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925"),
    ("transfer/Sales.csv", "period", "early", "closed",
     "b0b6ecceba31fa2cdeefca60629721338690fbbcb1b4e845b187c2ccb8040f8a"),
]
RULES = ("original", "robustness/omit_jump", "costs/impulse")


def read_source(filename, field, period, balance, digest):
    path = ROOT / filename
    with path.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == digest
    ledgers = {rule: [] for rule in RULES}
    cash = dict.fromkeys(RULES, D(8))
    prior = dict.fromkeys(RULES, "")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            rule = row["rule"]
            if row[field] != period or row["micro"] != "0" or rule not in ledgers:
                continue
            assert prior[rule] < row["decision"] < row["entry"] <= row["exit"]
            prior[rule] = row["exit"]
            gross, net = D(row["gross"]), D(row["net"])
            assert D(row["credit"]) - D(row["debit"]) == net <= gross
            cash[rule] += net
            assert cash[rule] == D(row[balance])
            ledgers[rule].append((row["symbol"], net, gross))
    return ledgers


def results():
    for source in SOURCES:
        period = source[2]
        for rule, sales in read_source(*source).items():
            gains = {}
            for coin, net, _ in sales:
                gains[coin] = gains.get(coin, D(0)) + net
            leader = min(gains, key=lambda coin: (-gains[coin], coin))
            assert gains[leader] > 0
            for omitted in ([leader] if period == "all" else [leader, None]):
                kept = [s for s in sales if s[0] != omitted]
                net = sum(s[1] for s in kept)
                gross = sum(s[2] for s in kept)
                expense = sum(s[2] - s[1] for s in kept)
                assert net == gross - expense == sum(gains.values()) - gains.get(omitted, D(0))
                possible = gross >= 0
                yield dict(period=period, rule=rule, sales=len(sales), leader=leader,
                           leader_net_usd=gains[leader], omitted=omitted or "none", kept=len(kept),
                           net_usd=net, gross_usd=gross, expense_usd=expense,
                           break_even_expense_usd=gross if possible else "impossible",
                           cut_pct=round(100 * (expense - gross) / expense, 6) if possible else "impossible",
                           zero_expense_cash_usd=8 + gross, recorded_net_cash_usd=8 + net)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    rows = list(results())
    assert len(rows) == 9 and len({(r["period"], r["rule"]) for r in rows}) == 6
    with (HERE / "Bounds.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(sum(r["sales"] for r in rows if r["omitted"] != "none"),
          "closed records across six base ledgers,", len(rows), "calculations")
