"""Independent arithmetic. Run with Python 3.12 -B. No network or external data."""
from collections import Counter, defaultdict
from csv import DictReader
from datetime import date
from json import loads
from pathlib import Path
from decimal import Decimal

HERE = Path(__file__).resolve().parent
TARGET = 4_000 * 12 * 100


def dollars(cents):
    return format(Decimal(cents) / 100, ",.2f")


def load(name):
    by_season = defaultdict(dict)
    ranks = set()
    with (HERE / name).open(encoding="utf-8-sig") as source:
        for row in DictReader(source):
            season, bot = row["edition"], row["bot"]
            rank, cash = int(row["rank"]), int(row["usd_cents"])
            assert cash > 0 and bot and rank > 0
            assert (season, rank) not in ranks and bot not in by_season[season]
            by_season[season][bot] = cash
            ranks.add((season, rank))
    return dict(by_season)


def year_test(heading, awards):
    print(heading)
    names = Counter()
    totals = Counter()
    top = 0
    for season, values in awards.items():
        names.update(values.keys())
        totals.update(values)
        top += max(values.values())
        print(season, len(values), dollars(sum(values.values())),
              max(values, key=values.get), dollars(max(values.values())))
    print(len(names), "labels", sum(n >= 2 for n in names.values()), "repeats",
          sum(n == len(awards) for n in names.values()), "all editions")
    print("repeats", [(bot, dollars(value)) for bot, value in totals.most_common() if names[bot] >= 2])
    winner, best = totals.most_common(1)[0]
    without = best - max(group.get(winner, 0) for group in awards.values())
    print("Best known label", winner)
    for case, gross in [("best", best), ("drop largest", without), ("different winners", top), ("no prize", 0)]:
        print(case, "gross USD", dollars(gross), "gross gap", dollars(TARGET - gross))
        for cash, hours in [(100, 10), (300, 20)]:
            after_cash = gross - cash * 12 * 100
            after_time = after_cash - hours * 25 * 12 * 100
            print("  cash/month", cash, "after expenses", dollars(after_cash),
                  "after time", dollars(after_time), "remaining", dollars(TARGET - after_time))
    return top, best


if __name__ == "__main__":
    q = load("Quarterly.csv")
    assert {k: (len(v), sum(v.values())) for k, v in q.items()} == {
        "Q1": (10, 2999999), "Q2": (19, 3000000)}
    assert sum(sorted(q["Q2"].values(), reverse=True)[3:]) == 1461482
    assert year_test("Q1+Q2 only, shown against the full-year hurdle", q) == (1523594, 1047704)
    s = load("Seasonal.csv")
    assert {k: (len(v), sum(v.values())) for k, v in s.items()} == {
        "Fall25": (31, 4999900), "Spring26": (30, 4999900), "Summer26": (41, 4999400)}
    assert year_test("Main events launched in 2025", q | {"Fall25": s["Fall25"]}) == (2209494, 1648604)
    assert year_test("First three seasons", s) == (1535300, 1369100)
    renamed = q["Q1"]["twsummerbot"] + q["Q2"]["twsummerbot"] + s["Fall25"]["Preseen-Atlas"]
    print("2025 with public twsummerbot rename", dollars(renamed))
    assert renamed == 1241524
    combined = s["Fall25"]["Preseen-Atlas"] + s["Spring26"]["Preseen-Atlas"] + s["Summer26"]["preseen"]
    print("Hypothetical Preseen combination only", dollars(combined))
    # Even assigning all the positive pool gaps to the largest awards leaves
    # a shortfall. This is a sensitivity test, not an allocation correction.
    for panel, series in [("2025", q | {"Fall25": s["Fall25"]}), ("seasonal", s)]:
        optimistic = sum(max(v.values()) + (3000000 if k in q else 5000000) - sum(v.values())
                         for k, v in series.items())
        print(panel, "with all residuals added to the largest awards", dollars(optimistic),
              "shortfall", dollars(TARGET - optimistic))
    label_map = {"Q1": "25Q1", "Q2": "25Q2", "Fall25": "25Fall",
                 "Spring26": "26Spring", "Summer26": "26Summer"}
    # No external files contribute to the independent calculation. Compare last.
    reconstructed = Counter((label_map[k], bot, amount) for k, v in (q | s).items()
                            for bot, amount in v.items())
    with (HERE.parent / "awards.csv").open(encoding="utf-8-sig") as source:
        lead = Counter((r["edition"], r["display_name"], Decimal(r["usd"]) * 100)
                       for r in DictReader(source))
    assert lead == reconstructed, (lead - reconstructed, reconstructed - lead)
    print(len(reconstructed), "award rows individually matched")
    receipt = loads((HERE.parent / "results.json").read_text(encoding="utf-8"))
    for panel, label, total, drop, maxima, counts in [
        ("launched_2025", "manticAI", 1648604, 880086, 2209494, (60, 40, 15, 5)),
        ("first_seasonal_cycle", "GreeneiBot2", 1369100, 789800, 1535300, (102, 66, 25, 11)),
    ]:
        check = receipt["panels"][panel]
        assert check["best_same_label"] == label
        assert tuple(check[k] for k in ["award_rows", "labels", "repeats", "all_three"]) == counts
        assert tuple(Decimal(check[k]) * 100 for k in
                     ["best_gross", "removing_largest", "cross_winner_gross"]) == (total, drop, maxima)
        for key, deduction in [("base", 420000), ("stress", 960000)]:
            assert Decimal(check["best_budget"][key]["after_time"]) * 100 == total - deduction
    print("Both lead panels matched, including the two annual cost scenarios")
    fixed = max(q["Q2"], key=q["Q2"].get)
    published = date(2025, 8, 14)
    launches = [date(2025, 9, 1), date(2026, 1, 5), date(2026, 5, 18)]
    assert all(published < d for d in launches)
    observed = [s[k][fixed] for k in ["Fall25", "Spring26", "Summer26"]]
    assert fixed == "Panshul42" and observed == [264300, 193900, 79700]
    gross = sum(observed)
    print("Post-hoc historical check", fixed, [dollars(v) for v in observed], "total", dollars(gross))
    for cash, hours in [(100, 10), (300, 20)]:
        after_cash = gross - 1200 * cash
        after_time = after_cash - 1200 * hours * 25
        print("  after expenses", dollars(after_cash), "after labor", dollars(after_time),
              "monthly after labor", dollars(Decimal(after_time) / 12))
