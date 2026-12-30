"""Offline identities and adversarial cases for the PIP-302 reviewer."""
from decimal import Decimal as D, getcontext
from hashlib import sha256
from pathlib import Path
import json
import math

getcontext().prec = 60
HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
REF = TEAM.parents[1] / "three_places" / "Reference.json"
ZERO = D(0)


def need(test, reason):
    if not test:
        raise ValueError(reason)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def spot_floor():
    data = json.loads(REF.read_text(encoding="utf-8-sig"))
    row, = (r for r in data["market"] if r["symbol"] == "BTCUSDT")
    rule, = (r for r in row["notional"] if r["filterType"] == "NOTIONAL")
    need(rule["applyMinToMarket"] is True, "market order flag")
    floor = D(rule["minNotional"])
    need(floor == 5 and floor > D(8) / 2, "check reference minimum")
    return dict(asof=row["asof"], lower_USDT=floor, benchmark_USDT=D(4),
                price_minutes=rule["avgPriceMins"], sha256=digest(REF))


def positive_cap(rates):
    return math.prod((1 + max(r, ZERO) / 2 for r in rates), start=D(1))


def distribution(factors, seed=D(40000), due=D(4000)):
    # Store the deficit to be earned back before a due-date payment.
    reserve = ZERO
    paid = ZERO
    rows = []
    for factor in factors:
        growth = (seed + reserve) * (factor - 1)
        reserve += growth
        check = min(due, max(reserve, ZERO))
        paid += check
        reserve -= check
        need(check == 0 or reserve >= 0, "principal used for payout")
        rows.append(dict(out=check, cumulative=paid, remaining=seed + reserve,
                         after_final_deficit=max(ZERO, paid + min(reserve, ZERO))))
    return rows


def self_check():
    need(positive_cap([D("-0.17"), D(0)]) == 1, "perfect omission")
    need(positive_cap([D("0.2"), D("0.2")]) == D("1.21"), "capital carries")
    a = distribution([D("0.8"), D("1.2"), D("1.1"), D("0.8")], D(100), D(10))
    need([row["out"] for row in a] == [0, 0, D("5.6"), 0], "recover losses first")
    need(a[-1]["after_final_deficit"] == 0, "later loss can erase income")
    b = distribution([D("1.25"), D("1"), D("0.90")], D(100), D(10))
    need([row["out"] for row in b] == [10, 10, 0], "payment can use a past gain")
    need(b[-1]["after_final_deficit"] == D("14.5"), "end-of-path shortfall")
    return spot_floor()


if __name__ == "__main__":
    print(json.dumps(self_check(), default=str))
