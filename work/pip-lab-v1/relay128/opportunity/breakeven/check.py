"""PIP-442. Exact fee break-even on fixed, settled PIP-433 histories only."""
import csv
import hashlib
import io
import itertools
import json
import sys
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
INPUT = "progress50/ideas/round61/Durations.csv"
DIGEST = "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc"
RATE = Q(1, 1000)
START = Q(8)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def usd(x):
    # Reject a rounded or repeating amount. These ledgers have terminating totals.
    p = x * 10**15
    require(p.denominator == 1, f"precision mismatch for {x}")
    whole, fraction = divmod(abs(int(p)), 10**15)
    return ("-" if p < 0 else "") + f"{whole}.{fraction:015}".rstrip("0").rstrip(".")


def threshold(cash, fees):
    require(fees > 0, "expected positive fee pool")
    root = (START - cash) / fees
    require(cash + root * fees == START, "equality failure")
    if root < 0:
        return dict(at_least_8_min="0", exactly_8=None, gain_interval="[0,1]",
                    gain_min_whole_bp=0, status="already_above")
    if root > 1:
        return dict(at_least_8_min=None, exactly_8=None, gain_interval="empty",
                    gain_min_whole_bp=None, status="still_below",
                    uncapped_ratio=str(root))
    first_bp = int(root * 10000) + 1
    require(cash + fees * Q(first_bp-1, 10000) <= START <
            cash + fees * Q(first_bp, 10000), "strict boundary")
    return dict(at_least_8_min=str(root), exactly_8=str(root),
                gain_interval=f"({root},1]" if root < 1 else "empty",
                gain_min_whole_bp=first_bp if first_bp <= 10000 else None,
                status="recoverable" if root < 1 else "tie_only")


def evaluate(row):
    n, micro, hours = (int(row[k]) for k in ("sales", "micro", "hours"))
    require(n > 0 and row["strategy"] == {24:"PIP-388", 48:"PIP-433", 72:"PIP-426"}[hours],
            "unexpected history")
    d, pnl, cash, fixed, gross, cost = (Q(row[k]) for k in
                                       ("debit", "net", "cash", "fixed", "gross", "cost"))
    f = Q(n*micro, 10**6)
    require(fixed == 2*f and cash == START + pnl and gross - pnl == cost, "ledger mismatch")
    # Sum the linear charge equations before inverting them. Each side has n fees.
    buy = (d - f)/(1 + RATE)
    sell = (d + pnl + f)/(1 - RATE)
    fees = RATE*(buy + sell) + fixed
    require(0 < fees <= cost and buy > 0 and sell > 0, "invalid fee pool")
    require(cash + fees == START + sell - buy, "full refund mismatch")
    return dict(window=row["window"], feed=row["feed"], micro=micro, hours=hours,
                sales=n, cash=usd(cash), explicit_fees=usd(fees),
                full_rebate_cash=usd(cash+fees),
                remaining_loss=usd(max(Q(0), START-cash-fees)),
                **threshold(cash, fees))


def result():
    source = (LAB / INPUT).read_bytes()
    require(hashlib.sha256(source).hexdigest() == DIGEST, "changed input")
    rows = [evaluate(row) for row in csv.DictReader(io.StringIO(source.decode("utf-8-sig")))]
    keys = {(r["window"], r["feed"], r["micro"], r["hours"]) for r in rows}
    expected = set(itertools.product(("full","restart"), ("kucoin","binance"),
                                     (0,200), (24,48,72)))
    require(len(rows) == len(keys) and keys == expected, "incomplete grid")
    counts = {s: sum(r["status"] == s for r in rows)
              for s in ("already_above", "recoverable", "tie_only", "still_below")}
    return {
        "source": INPUT, "sha256": DIGEST,
        "method": [
            "USD. Fixed completed sales only. No change to sizes, prices, schedule, stops or exits.",
            "D = aggregate debit, N = net gain, f = sales times fixed charge per side, r = 1/1000.",
            "Buy principal B = (D-f)/(1+r). Sale value S = (D+N+f)/(1-r).",
            "Fee pool F = r*(B+S)+2*f. Price adjustments and tick effects remain in B and S.",
            "Rebate x in [0,1] at settlement gives cash 8+N+x*F. Equality occurs at -N/F.",
            "Null means infeasible in [0,1]. An open interval has no smallest strict gain fraction.",
            "gain_min_whole_bp uses increments of 1/10000 of F only to show a strict crossing.",
            "An uncapped ratio above one is a diagnostic of insufficiency. No subsidy is assumed.",
            "Reaching $8 does not establish other pass conditions, new evidence or trade authority."
        ], "counts": counts, "histories": rows
    }


def verify():
    require(sys.version_info[:2] == (3,12), "use Python 3.12")
    require(threshold(Q(7), Q(2))["gain_min_whole_bp"] == 5001, "exact tie")
    require(threshold(Q(8), Q(2))["gain_min_whole_bp"] == 1, "start tie")
    require(threshold(Q(7), Q(1))["gain_interval"] == "empty", "endpoint tie")
    require(threshold(Q(7), Q(1,2))["uncapped_ratio"] == "2", "infeasible")
    expected = result()
    saved = json.loads((HERE / "Result.json").read_text(encoding="utf-8"))
    require(json.dumps(saved, sort_keys=True) == json.dumps(expected, sort_keys=True),
            "Result.json mismatch")
    return expected["counts"]


if __name__ == "__main__":
    print(verify())
