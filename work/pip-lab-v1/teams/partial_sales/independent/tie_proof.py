"""Identify the unchanged value behind every date flag in the first comparison."""
import csv
import json
from market import D, HERE, days_by_month, digest
from rebuild import KEY, write_csv


def original_table():
    first = json.loads((HERE / "Discrepancy.json").read_text(encoding="utf-8"))
    required = first["tables"]["Months"]["lead_sha256"]
    for path in HERE.parent.rglob("Months.csv"):
        if digest(path) == required:
            return path
    raise FileNotFoundError(f"Original lead Months.csv with SHA-256 {required} needed")


def main():
    prices = days_by_month()
    first = json.loads((HERE / "Discrepancy.json").read_text(encoding="utf-8"))
    after = json.loads((HERE / "Intermediate.json").read_text(encoding="utf-8"))
    assert first["tables"]["Months"]["mismatches"] == {"min_daily_day": 133}
    assert after["tables"]["Months"]["mismatches"] == {"min_daily_day": 9}
    assert first["tables"]["Accounts"]["mismatches"] == {"drawdown_high": 18}
    identify = lambda r: tuple(r[name] for name in (*KEY, "n"))
    with (HERE / "tied_quote_check" / "TiedDays.csv").open(newline="") as stream:
        repeated = {identify(r): r for r in csv.DictReader(stream)}
    entry = {tuple(r["key"]): r for r in after["tables"]["Months"]["examples"]}
    assert len(entry) == 9 and len(repeated) == 124 and not (set(entry) & set(repeated))
    initial_table = original_table()
    cases = []
    with initial_table.open(newline="", encoding="utf-8-sig") as stream:
        previous = {}
        for row in csv.DictReader(stream):
            key = identify(row)
            old = previous.get(key[:-1])
            previous[key[:-1]] = row
            if key not in repeated and key not in entry:
                continue
            days = prices[row["month"]]
            if key in repeated:
                tied = repeated[key]
                earlier, later = tied["first"], tied["chained"]
                series = {d: values[row["fund"]] for d, values in days}
                assert series[earlier] == series[later] == min(series.values())
                assert earlier == min(d for d, price in series.items() if price == series[later])
                assert not any(earlier < date <= later for date in (row["buy_date"], row["sale_date"]))
                assert int(row["n"]) in (40, 41) and row["fund"] == "IEF"
                assert row["min_daily_day"] == earlier
                residual = D(tied["absolute_residual"])
                kind = "unchanged holding at identical quote"
                flagged = "independent"
            else:
                earlier, later = entry[key]["rebuilt"], entry[key]["observed"]
                assert earlier == days[0][0] and later == row["buy_date"] == days[3][0]
                assert row["cost"] == "zero" and row["policy"] == "full" and D(row["fees"]) == 0
                assert row["min_daily_day"] == later and int(row["buys"]) == 1
                assert D(old["invested_close"]) == 0 and D(old["cash_close"]) == D(row["opening"])
                assert D(row["opening"]) == D(row["buy_gross"])
                residual = D(row["opening"]) - D(row["min_daily_value"])
                assert 0 < residual <= D("0.00000000006")
                # With no fee the entire opening cash buys at the fourth close.
                # No subsequent quote can be lower. IEF repeats that quote on
                # 6 February 2026, which cannot move the first minimum later.
                assert all(q[row["fund"]] >= days[3][1][row["fund"]] for _, q in days[4:])
                kind = "uninvested cash and its zero-fee purchase"
                flagged = "lead"
            cases.append(dict(**{k: row[k] for k in (*KEY, "n", "month")}, earliest=earlier,
                              later=later, reason=kind, originally_later=flagged,
                              arithmetic_residual=str(residual), exact_cash_difference=0))
    assert len(cases) == 133
    write_csv("DateProof.csv", cases)
    proof = dict(original_table_sha256=digest(initial_table), original_date_flags=len(cases),
                 opening_label_flags=18, equal_quote_cases=len(repeated), cash_reentry_cases=len(entry),
                 largest_equal_quote_residual=str(max(D(t["absolute_residual"]) for t in repeated.values())),
                 largest_reentry_residual=str(max(D(t["arithmetic_residual"]) for t in cases if t["originally_later"] == "lead")),
                 sha256={f: digest(HERE/f) for f in ("DateProof.csv", "tie_proof.py", "Discrepancy.json",
                                                    "Intermediate.json", "tied_quote_check/TiedDays.csv")})
    (HERE / "DateProof.json").write_text(json.dumps(proof, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    main()
