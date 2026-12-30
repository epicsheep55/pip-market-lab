"""D6. Public fixed-price award fees accrue at acceptance. No external access."""
import csv
import json
from pathlib import Path
from hashlib import sha256
from math import ceil
from fractions import Fraction

ROOT = Path(__file__).resolve().parent
ATTEMPTS = 6
MONTHS = 16
SETUP = 12
CENTS_HOUR = 4000


def run(dollars, wins, first_bad):
    price = dollars * 100
    fee = max(500, price // 10)
    assert price % 10 == 0
    unpaid = min(wins, int(first_bad))
    cash, net = 0, -SETUP * CENTS_HOUR
    pending = 0
    for m in range(1, MONTHS + 1):
        hours = ATTEMPTS // 2 + 4 + 6 * wins
        charge = fee * wins
        new_cash_before = cash - charge
        paid = pending
        gross = paid * price
        withdrawal = 100 if gross else 0
        assert not gross or gross - withdrawal >= 5000
        pending = wins - unpaid
        owner = gross - withdrawal - charge
        surplus = owner - hours * CENTS_HOUR
        cash += owner
        net += surplus
        assert (m * wins == m * unpaid + (m-1)*(wins-unpaid) + pending)
        yield dict(dollars=dollars, wins=wins, loss_case=int(first_bad), month=m, attempts=ATTEMPTS,
                   failures=ATTEMPTS-wins, lost=unpaid, collected=paid,
                   pending_units=pending, pending_gross_cents=pending*price,
                   pending_fee_already_charged_cents=pending*fee,
                   gross_received_cents=gross, acceptance_fee_cents=charge,
                   withdrawal_fee_cents=withdrawal, net_cash_cents=owner,
                   hours=hours, surplus_cents=surplus, cash_before_cents=new_cash_before,
                   cash_balance_cents=cash, economic_balance_cents=net)


def summarize(rows):
    out = {k:rows[0][k] for k in ("dollars", "wins", "loss_case")}
    for start, end, tag in ((1,12,"y1"), (13,16,"late"), (1,16,"all")):
        selected = rows[start-1:end]
        result = {k:sum(row[k] for row in selected) for k in (
            "attempts", "failures", "lost", "collected", "gross_received_cents",
            "acceptance_fee_cents", "withdrawal_fee_cents", "net_cash_cents", "hours", "surplus_cents")}
        if start == 1:
            result["hours"] += SETUP
            result["surplus_cents"] -= SETUP * CENTS_HOUR
        result.update({k:selected[-1][k] for k in (
            "pending_gross_cents", "pending_fee_already_charged_cents", "pending_units")})
        result.update(negative_months=sum(x["surplus_cents"]<0 for x in selected),
                      target_months=sum(x["surplus_cents"]>=400000 for x in selected),
                      funding_through_end_cents=max(0, -min(x["cash_before_cents"] for x in rows[:end])),
                      worst_month_cents=min(x["surplus_cents"] for x in selected),
                      overloaded=sum(x["hours"]>80 for x in selected))
        assert result["net_cash_cents"] - CENTS_HOUR * result["hours"] == result["surplus_cents"]
        out[tag] = result
    assert out["all"]["surplus_cents"] == rows[-1]["economic_balance_cents"]
    assert out["y1"]["surplus_cents"] == rows[11]["economic_balance_cents"]
    return out


def full_win_cutoff(n, missed):
    # Linear 10% schedule holds above the $5 fee minimum. Price counted in cents.
    win = ATTEMPTS
    k = n - int(n > 1)
    hours = n * (7 + 6 * win) + (SETUP if n > 1 else 0)
    target = 400000 * n + CENTS_HOUR * hours + 100 * k
    multiplier = (win - missed) * k - Fraction(win * n, 10)
    cents = ceil(target / multiplier)
    assert (cents-1) * multiplier < target <= cents * multiplier and cents >= 5000
    return cents


def main():
    summaries, lines = [], []
    for price in (300, 750, 1500):
        for loss in (False, True):
            for win in range(7):
                rows = list(run(price, win, loss))
                lines.extend(rows)
                summaries.append(summarize(rows))
    assert len(lines) == 672 and len(summaries) == 42
    with (ROOT / "Exchange.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lines[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(lines)
    thresholds = [dict(months=n, missed=missed, six_win_price_cents=full_win_cutoff(n,missed))
                  for n in (1,12) for missed in (0,1)]
    break_even = ((300 * 6 * .9 - 1) / 40 - 7)
    receipt = dict(study="PIP-278 D6", as_of_utc="2026-12-29",
                   denominator="Totals use USD cents, monthly wins and whole units. Setup included once.",
                   threshold_method="No rounding of intermediate fee percentages.",
                   sha256={name:sha256((ROOT / name).read_bytes()).hexdigest() for name in
                           ("ExchangePlan.md", "exchange.py", "Exchange.csv")},
                   six_wins_at_300_max_delivery_hours_total=break_even,
                   cutoffs=thresholds, scenarios=summaries)
    (ROOT / "Exchange.json").write_text(json.dumps(receipt, indent=2)+"\n", encoding="utf-8")
    print("Thresholds",thresholds)
    print("Delivery for break-even",break_even,break_even/6)
    for r in summaries:
        if r["wins"] == 6 or (r["dollars"] == 1500 and r["wins"] in (4,5)):
            t = r["y1"]
            print(r["dollars"],r["wins"],r["loss_case"],t["net_cash_cents"]/100,
                  t["surplus_cents"]/100,r["late"]["surplus_cents"]/400,
                  r["all"]["surplus_cents"]/100,t["funding_through_end_cents"]/100)


if __name__ == "__main__":
    main()
