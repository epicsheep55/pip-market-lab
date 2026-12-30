"""PIP-278 D1, hypothetical cash settlement, no data reads except protocol hashes."""
import csv
from dataclasses import dataclass
from pathlib import Path
from hashlib import sha256
import json
import sys

BASE = Path(__file__).resolve().parent
RATE = 4000   # cents per hour
TARGET = 400000
SETUP = 12
CAP = 80
CASES = ("base", "two_wins", "no_wins", "first_unpaid", "double_work",
         "delay", "combined", "overhead", "no_access")


@dataclass(frozen=True)
class Offer:
    channel: str
    attempts: int
    base_wins: int
    listed: tuple
    fee_percent: int
    minutes_per_attempt: int
    hours_per_win: int

    def time(self, wins, shock=False):
        entry_minutes = self.minutes_per_attempt
        if self.channel == "contests" and shock:
            entry_minutes *= 2
        delivery_minutes = 60 * self.hours_per_win * (2 if shock else 1)
        hours, rem = divmod(self.attempts * entry_minutes + wins * delivery_minutes, 60)
        assert rem == 0
        return 4 + hours, entry_minutes, delivery_minutes

    def keep_units(self):
        return (100 - self.fee_percent) * 98  # basis points after 2% collection cost

    def collect(self, dollars):
        keep, rem = divmod(100 * dollars * self.keep_units(), 10000)
        assert rem == 0
        return keep


OFFERS = (Offer("managed", 20, 4, (300, 750, 1500), 20, 30, 6),
          Offer("contests", 10, 1, (150, 500, 1500), 10, 180, 2))


def timeline(terms, dollars, case):
    # Each line is a cohort of attempted work. Settlements always lag useful work.
    wins = {"two_wins": 2, "no_wins": 0, "no_access": 0}.get(case, terms.base_wins)
    lag = 2 if case in ("delay", "combined") else 1
    loss = int(case in ("first_unpaid", "combined") and wins > 0)
    effort, entry, delivery = terms.time(wins, case in ("double_work", "combined"))
    payout = terms.collect(dollars)
    queue = {}
    cash, economic, pending = 0, 0, 0
    for month in range(17):
        active = month > 0 and case != "no_access"
        attempts = terms.attempts if active else 0
        completed, unpaid = (wins, loss) if active else (0, 0)
        failed = attempts - completed
        worked = SETUP if month == 0 else effort if active else 0
        expenses = RATE if active and case == "overhead" else 0
        due = queue.pop(month, 0)
        queue[month + lag] = completed - unpaid
        pending += completed - unpaid - due
        assert pending == sum(queue.values())
        owner_before = cash - expenses
        surplus_before = economic - expenses - RATE * worked
        gross_settled = due * dollars * 100
        received = due * payout
        net = received - expenses
        surplus = net - RATE * worked
        cash += net
        economic += surplus
        assert cash == owner_before + received and economic == surplus_before + received
        yield dict(channel=terms.channel, dollars=dollars, case=case, month=month,
                   attempts=attempts, wins=completed, failed=failed, bad_units=unpaid,
                   settled_units=due, pending_units=pending, lost_cents=unpaid * payout,
                   pending_cents=pending * payout, gross_won_cents=completed * dollars * 100,
                   gross_settled_cents=gross_settled, friction_cents=gross_settled - received,
                   receipts_cents=received, outlay_cents=expenses, owner_cents=net, hours=worked,
                   failed_minutes=failed * entry, unpaid_minutes=unpaid * (entry + delivery),
                   administration_hours=4 if active else 0, surplus_cents=surplus,
                   overloads=int(worked > CAP), owner_balance_cents=cash,
                   surplus_balance_cents=economic, owner_before_cents=owner_before,
                   surplus_before_cents=surplus_before)


def aggregate(rows, first, last):
    # Include launch time in first-year and cumulative sums, never as a 13th month.
    selected = rows[0 if first == 1 else first:last + 1]
    months = last - first + 1
    amounts = {key: sum(x[key] for x in selected) for key in (
        "attempts", "wins", "failed", "bad_units", "settled_units", "gross_won_cents",
        "gross_settled_cents", "friction_cents", "receipts_cents", "outlay_cents",
        "owner_cents", "hours", "failed_minutes", "unpaid_minutes", "lost_cents",
        "administration_hours", "surplus_cents", "overloads")}
    for key in ("owner", "surplus"):
        values = [x[key + "_cents"] for x in rows[first:last + 1]]
        amounts[key + "_loss_months"] = sum(n < 0 for n in values)
        amounts[key + "_worst_cents"] = min(values)
        amounts[key + "_goal_months"] = sum(n >= TARGET for n in values)
        amounts[key + "_average_pass"] = int(amounts[key + "_cents"] >= TARGET * months)
        amounts[key + "_average_usd"] = round(amounts[key + "_cents"] / 100 / months, 4)
        amounts[key + "_funding_to_end_cents"] = max(0, -min(x[key + "_before_cents"] for x in rows[:last+1]))
    return dict(first=first, last=last, pending_cents=selected[-1]["pending_cents"],
                pending_units=selected[-1]["pending_units"], **amounts)


def hurdle(offer, months, price):
    # Mature month uses an established pipeline. Year one starts empty.
    monthly_hours = offer.time(offer.base_wins)[0]
    paid_cohorts = months if months == 1 else months - 1
    launch_time = SETUP if months > 1 else 0
    necessary = TARGET * months + RATE * (launch_time + months * monthly_hours)
    divisor = paid_cohorts * offer.base_wins * offer.keep_units()
    price_cents = (necessary * 10000 + divisor - 1) // divisor
    assert (price_cents - 1) * divisor < necessary * 10000 <= price_cents * divisor
    time_limit = (CAP - offer.time(0)[0]) // offer.hours_per_win
    result = dict(channel=offer.channel, months=months, dollars=price,
                  base_wins=offer.base_wins, required_price_cents=price_cents,
                  time_capacity=time_limit, attempt_cap=offer.attempts,
                  effective_capacity=min(time_limit, offer.attempts),
                  feasible=0, selected_wins=None, monthly_hours=None,
                  surplus_cents=None, lose_one_cents=None)
    for won in range(1, offer.attempts+1):
        workload = offer.time(won)[0]
        receipts = offer.collect(price) * paid_cohorts * won
        profit = receipts - (months * workload + launch_time) * RATE
        if profit >= TARGET * months:
            result.update(feasible=int(workload <= CAP), selected_wins=won,
                          monthly_hours=workload, surplus_cents=profit,
                          lose_one_cents=profit - paid_cohorts * offer.collect(price))
            break
    return result


def save_csv(name, rows):
    with (BASE / name).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    ledger, totals, bounds = [], [], []
    for terms in OFFERS:
        for price in terms.listed:
            for case in CASES:
                rows = list(timeline(terms, price, case))
                ledger.extend(rows)
                for first, last in ((1,12), (13,16), (1,16)):
                    metrics = aggregate(rows, first, last)
                    totals.append(dict(channel=terms.channel, dollars=price, case=case, **metrics))
            for n in (1, 12):
                bounds.append(hurdle(terms, n, price))
    assert (len(ledger), len(totals), len(bounds)) == (918, 162, 12)
    save_csv("Ledger.csv", ledger)
    save_csv("Periods.csv", totals)
    save_csv("Hurdles.csv", bounds)
    checks = {name: sha256((BASE / name).read_bytes()).hexdigest()
              for name in ("Protocol.md", "Scoring.md", "model.py", "Ledger.csv", "Periods.csv", "Hurdles.csv")}
    receipt = {"study": "PIP-278 D1", "utc_day": "2026-12-29", "python": sys.version.split()[0],
               "sha256": checks, "cases": len(ledger)//17, "year1_target_hits": sum(
                   x["last"] == 12 and x["surplus_average_pass"] for x in totals),
               "months_above_capacity": sum(x["overloads"] for x in ledger),
               "units": "USD cents unless dollars or usd specified, integer hours and minutes",
               "measured_payments": 0, "observed_conversions": None}
    (BASE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(receipt)


if __name__ == "__main__":
    main()
