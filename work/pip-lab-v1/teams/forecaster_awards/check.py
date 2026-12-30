"""Local PIP-288 calculation. Python 3.12, standard library, no network or account."""
import csv
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
TARGET = 4_000 * 12 * 100
PLANS = {
    "Plan.md": "06c910c8f6e31bc2d32985efdc1932f32488f17516603bd8b15c35ccab2cbc88",
    "Plan-seasonal.md": "4edbcdb0612b9aa37197794767b2db746a997974372d0681b7e276ced9407e5b",
}
SAMPLES = {
    "launched_2025": (["25Q1", "25Q2", "25Fall"], "2025-12-31"),
    "first_seasonal_cycle": (["25Fall", "26Spring", "26Summer"], "2026-08-31"),
}
# Absolute dollars per month, and hours per month valued separately.
BUDGET = {"gross": (0, 0), "base": (100, 10), "stress": (300, 20)}


def sha(path):
    return sha256((HERE / path).read_bytes()).hexdigest()


def read_csv(path):
    with (HERE / path).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def cents(amount):
    n = Decimal(amount) * 100
    assert n == int(n)
    return int(n)


def usd(amount, divisor=1):
    n = Decimal(amount) / (100 * divisor)
    return str(n.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def scenarios(gross):
    result = {}
    for tag, (monthly, hours) in BUDGET.items():
        operating = 12 * monthly * 100
        time = hours * 12 * 25 * 100
        left = gross - operating
        result[tag] = dict(
            operating=usd(operating), annual_hours=12 * hours, time_value=usd(time),
            before_tax_after_operating=usd(left), monthly_after_operating=usd(left, 12),
            after_time=usd(left-time), monthly_after_time=usd(left-time, 12),
            after_time_gap_to_target=usd(TARGET-left+time),
        )
    return result


def calculate():
    assert sys.version_info[:2] == (3, 12)
    assert all(sha(k) == v for k, v in PLANS.items())
    editions = {row["edition"]: row for row in read_csv("editions.csv")}
    assert list(editions) == ["25Q1", "25Q2", "25Fall", "26Spring", "26Summer"]
    prizes = {e: {} for e in editions}
    for row in read_csv("awards.csv"):
        e, label = row["edition"], row["display_name"]
        assert label == label.strip() and label and label not in prizes[e]
        amount = cents(row["usd"])
        assert amount > 0
        prizes[e][label] = amount

    result = dict(currency="USD", confirmed_personal_receipts=None, annual_goal=usd(TARGET),
                  editions={}, panels={}, no_prize=scenarios(0))
    gaps = {}
    for e, record in editions.items():
        opened, closed, winners = (date.fromisoformat(record[k]) for k in
                                   ("launch", "closed", "winner_marker"))
        assert opened < closed < winners
        amounts = prizes[e]
        assert list(amounts.values()) == sorted(amounts.values(), reverse=True)
        pool = cents(record["pool_usd"])
        gaps[e] = pool - sum(amounts.values())
        top = next(iter(amounts))
        months = 3 if e in ("25Q1", "25Q2") else 4
        # Additional sensitivity. Counts of positive rows above assumed costs are
        # neither estimates of actual profits nor probabilities of success.
        thresholds = {}
        for name in ("base", "stress"):
            cash, hours = BUDGET[name]
            thresholds[name] = {
                "above_cash": sum(a > months * cash * 100 for a in amounts.values()),
                "above_cash_and_time": sum(a > months * (cash + hours * 25) * 100
                                           for a in amounts.values())
            }
        result["editions"][e] = dict(
            launch=opened.isoformat(), closed=closed.isoformat(),
            winners_marker=winners.isoformat(), close_to_marker_days=(winners-closed).days,
            analysis_bots=int(record["analysis_bots"]), positive_rows=len(amounts),
            pool=usd(pool), listed=usd(sum(amounts.values())), unexplained=usd(gaps[e]),
            top_label=top, top_usd=usd(amounts[top]), pace_hurdle=usd(400000 * months),
            top_gap_to_pace=usd(400000 * months - amounts[top]), thresholds=thresholds,
        )
    for name, (keys, cutoff) in SAMPLES.items():
        labels = sorted(set().union(*(prizes[e] for e in keys)))
        books = {s: [prizes[e].get(s, 0) for e in keys] for s in labels}
        ordered = sorted(labels, key=lambda s: (-sum(books[s]), s))
        best = ordered[0]
        best_annual = sum(books[best])
        maxima = sum(max(prizes[e].values()) for e in keys)
        upside = sum(max(gaps[e], 0) for e in keys)
        earlier = [i for i, e in enumerate(keys) if editions[e]["winner_marker"] <= cutoff]
        counts = [sum(a > 0 for a in row) for row in books.values()]
        result["panels"][name] = dict(
            editions=keys, nominal_window_end=cutoff, award_rows=sum(counts),
            labels=len(labels), repeats=sum(n > 1 for n in counts),
            all_three=sum(n == len(keys) for n in counts),
            best_same_label=best, individual_prizes=[usd(x) for x in books[best]],
            best_gross=usd(best_annual), best_budget=scenarios(best_annual),
            removing_largest=usd(best_annual - max(books[best])),
            best_announced_by_nominal_end=usd(sum(books[best][i] for i in earlier)),
            dates_counted=[editions[keys[i]]["winner_marker"] for i in earlier],
            cross_winner_gross=usd(maxima), cross_winner_budget=scenarios(maxima),
            unexplained_positive_balance=usd(upside),
            cross_plus_all_positive_balances=usd(maxima + upside),
            gap_if_all_positive_balances_added=usd(TARGET - maxima - upside),
            top_five={s: usd(sum(books[s])) for s in ordered[:5]},
        )

    result["sensitivity_only"] = {
        "if_two_distinct_preseen_labels_combined": usd(
            prizes["25Fall"]["Preseen-Atlas"] + prizes["26Spring"]["Preseen-Atlas"]
            + prizes["26Summer"]["preseen"]),
        "summer_laertes": {
            f"{rate}_per_question": {
                "estimated_cost": usd(324 * rate * 100),
                "after_estimated_cost": usd(prizes["26Summer"]["laertes"] - 324 * rate * 100)
            } for rate in (3, 5)
        },
    }
    result["checksums"] = {path: sha(path) for path in
                           [*PLANS, "awards.csv", "editions.csv", "check.py"]}
    return result


if __name__ == "__main__":
    output = json.dumps(calculate(), indent=2, ensure_ascii=False) + "\n"
    dest = HERE / "results.json"
    if sys.argv[1:] == ["--write"]:
        dest.write_text(output, encoding="utf-8", newline="\n")
    elif sys.argv[1:]:
        raise SystemExit("Run with no arguments to verify or --write for the initial receipt.")
    assert dest.read_text(encoding="utf-8") == output
    print("Verified five editions and both overlapping comparisons. No cash receipts inferred.")

