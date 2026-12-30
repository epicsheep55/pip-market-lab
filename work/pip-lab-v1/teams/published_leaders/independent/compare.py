"""Independent comparison of supplied exhibits. Never loads the primary code."""
import json
import runpy
import sys
from collections import Counter
from datetime import date
from fractions import Fraction as Q
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
core = runpy.run_path(str(HERE / "review.py"))
check, sha, table, keyed = (core[n] for n in ("check", "sha", "table", "keyed"))
year_end, proceeds, counts = (core[n] for n in ("year_end", "proceeds", "counts"))
YEARS, FEES = core["YEARS"], core["FEES"]
TESTED = Counter()
ERROR = []


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def compare(actual, expected, label, digits=6):
    if expected is None or isinstance(expected, str):
        check(actual == (expected or ""), (label, actual, expected))
        TESTED["text_or_blank"] += 1
    elif isinstance(expected, int):
        check(Q(actual) == expected, (label, actual, expected))
        TESTED["integer"] += 1
    else:
        gap = abs(Q(actual) - expected)
        check(gap <= Q(1, 2 * 10**digits), (label, actual, float(expected)))
        TESTED["rounded_number"] += 1
        ERROR.append(gap)


def verify_register(register):
    numerals = Counter()
    prior = {(int(s["selection"]), s["ticker"])
             for s in table(BASE.parent / "company_price_source" / "Slots.csv")}
    published = {(int(s["year"]), s["ticker"]): s
                 for s in table(BASE.parent / "company_price_source" / "PublicChecks.csv")}
    records = keyed(table(BASE / "Register.csv"), ["signal_year", "rank"])
    check(len(records) == 50, "Register count")
    for folder in core["BLOCKS"]:
        choices, outcomes = (keyed(table(BASE / folder / file), ["signal_year", "rank"])
                             for file in ("Selections.csv", "Outcomes.csv"))
        for key, choice in choices.items():
            year = int(key[0]) + 1
            ticker, series = register[year][int(key[1]) - 1]
            result = records[key]
            fact = outcomes[key]
            expected = {f: choice[f] for f in ("issuer", "published", "as_of", "search_pass")}
            expected.update(year=year, ticker=ticker, article=choice["url"],
                            entry=str(year_end(year - 1)), exit=str(year_end(year)),
                            block=folder, outcome=fact["source"], method=fact["method"])
            numerals[fact["method"]] += 1
            if ticker:
                overlap = (year, ticker) in prior
                challenged = (year, ticker) in {(2017, "CSC"), (2018, "FSLR")}
                expected.update(also_previous=int(overlap), membership_challenged=int(challenged))
                numerals["overlap"] += overlap
            if series:
                lo, mid, hi = [100 * (r - 1) for r in series]
                expected.update(pct=mid, low_pct=lo, high_pct=hi)
                old = published.get((year, ticker))
                if old:
                    expected["previous_external"] = old["external_pct"]
                    expected["previous_local"] = old["archive_pct"]
                    expected["difference_pp"] = mid - Q(old["external_pct"])
                    gap = max(Q(0), Q(old["source_lower"]) - hi, lo - Q(old["source_upper"]),
                              Q(old["archive_pct"]) - hi, lo - Q(old["archive_pct"]))
                    check(gap <= Q(1, 4), (year, ticker, gap))
                    expected["excess_gap_pp"] = gap
                    numerals["source_comparisons"] += 1
            for f in result.keys() - {"signal_year", "rank"}:
                compare(result[f], expected.get(f), (key, f))
    return numerals


def revised_position(cash, multiple, rate):
    cost_in = (1 + rate * cash) / (1 + rate)
    gross = (cash - cost_in) * multiple
    cost_out = 1 + gross * rate
    net = proceeds(cash, multiple, rate)
    check(net == gross - cost_out, "Position mismatch")
    return dict(invested=cash - cost_in, entry_fee=cost_in, gross=gross,
                exit_fee=cost_out, net=net, gain=net - cash)


def verify_positions(register, cost, rate, positions):
    gains = []
    for year, basket in register.items():
        for i, (ticker, fs) in enumerate(basket):
            key = (str(year), cost, str(i + 1))
            reported = positions[key]
            expected = dict(ticker=ticker, reserved=Q(8000))
            if fs:
                expected.update(revised_position(Q(8000), fs[1], rate))
                gains.append(expected["gain"])
            for field in reported.keys() - {"year", "cost", "rank"}:
                compare(reported[field], expected.get(field), (key, field))
    return gains


def verify_accounts(register, market, cost, rate, carry):
    independent = core["reconstruction"](register, market, rate, carry)
    label = "Carry.csv" if carry else "Fresh.csv"
    result = keyed(table(BASE / label), ["year", "cost"])
    check(len(result) == 20, "Account count")
    for y, row in independent.items():
        key = (str(y), cost)
        if row["basket"] is not None:
            prior = independent.get(y - 1, {}).get("basket") if carry else None
            opened = Q(40000) if prior is None else prior
            elapsed = int((row["goal"] - 40000) / 48000)
            charges = [revised_position(opened / 5, fs[1], rate) for _, fs in register[y]]
            row.update(open=opened, elapsed=elapsed, span_begin=y + 1 - elapsed,
                       annual_gain=row["basket"] - opened,
                       annual_average=(row["basket"] - opened) / 12,
                       cumulative_average=(row["basket"] - 40000) / (12 * elapsed),
                       fees=sum(p["entry_fee"] + p["exit_fee"] for p in charges),
                       hit=int(row["basket"] >= row["goal"]))
        for field in result[key].keys() - {"year", "cost"}:
            compare(result[key][field], row.get(field), (label, key, field))
    return independent


def pair_status(fresh, withhold):
    rows = {y: (dict(r, basket=None, high=None) if y in withhold else r)
            for y, r in fresh.items()}
    basic = counts(rows)
    possible = [[y - 1, y] for y in YEARS[1:] if all(
        rows[j]["high"] is None or rows[j]["high"] >= rows[j]["goal"] for j in [y - 1, y])]
    result = dict(full_pairs=basic["observed_pairs"], hit_pairs=basic["observed_repeat_hits"],
                  max_pairs_if_all_gaps_hit=basic["max_repeat_pairs_if_all_unknowns_hit"],
                  missing_years=len(rows) - basic["complete"],
                  pairs_ruled_out_even_with_favorable_rounding=len(rows) - 1 - len(possible))
    return result, possible


def verify_summary(summary, fresh, carried, gains):
    def select(rows, test):
        return [y for y, r in rows.items() if r["basket"] is not None and test(r)]
    valid = select(fresh, lambda r: True)
    annual = [fresh[y]["basket"] for y in valid]
    predicted = dict(completed_positions=len(gains), losing_positions=sum(x < 0 for x in gains),
                     years_priced=len(valid), year_gaps=sorted(set(YEARS) - set(valid)),
                     losing_years=select(fresh, lambda r: r["basket"] < 40000),
                     beat_index=select(fresh, lambda r: r["basket"] > r["index"]),
                     after_omission_beat_index=select(fresh, lambda r: r["without_best"] > r["index"]),
                     hits=select(fresh, lambda r: r["hit"]),
                     higher_bound_hits=select(fresh, lambda r: r["high"] >= 88000),
                     continuing_annual_gains_at_least_48000=select(carried, lambda r: r["annual_gain"] >= 48000),
                     cumulative_pace_reached=select(carried, lambda r: r["hit"]),
                     fresh_pairs=pair_status(fresh, set())[0],
                     membership_challenged_pairs=pair_status(fresh, {2017, 2018})[0])
    for name, answer in predicted.items():
        check(answer == summary[name], (name, answer, summary[name]))
    compare(summary["median"], median(annual), "median")
    endpoints = [y for y in valid if y + 1 not in valid]
    check([x["year"] for x in summary["contiguous_period_ends"]] == endpoints, endpoints)
    for row in summary["contiguous_period_ends"]:
        for k, v in carried[row["year"]].items():
            compare(row[k], v, ("carry summary", k))
    for tag, selector in [("strongest", max), ("weakest", min)]:
        winner = selector(valid, key=lambda y: fresh[y]["basket"])
        check(summary[tag]["year"] == winner, tag)
        for k, v in fresh[winner].items():
            compare(summary[tag][k], v, (tag, k))
    return {
        "priced_years": valid,
        "losses": predicted["losing_years"],
        "higher_rounding_limit_hits": predicted["higher_bound_hits"],
        "continuing_years_with_48000_gain": predicted["continuing_annual_gains_at_least_48000"],
        "scenarios": {key: {"possible_pairs": pair_status(fresh, missing)[1],
                            **pair_status(fresh, missing)[0]}
                      for key, missing in {"articles": set(), "omit_membership_conflicts": {2017, 2018},
                                           "omit_bank": {2022}, "omit_2023_article": {2024},
                                           "omit_all_three_questions": {2017, 2018, 2022, 2024}}.items()},
    }


def bank_countercheck(raw, rate, register):
    for year, qty, value, amount in raw["marks_year_count_value_implied"]:
        check(abs(Q(qty) * Q(amount) - value) <= Q(1, 2), "Reported fund position")
        check(Q(amount) == (Q("323.47") if year == 2021 else Q("115.22")), "UBS marks")
    def wealth(initial, epsilon=Q(0)):
        shares = 1 / (initial - epsilon)
        total = Q(0)
        for ex, paid, amount, close in raw["payments_ex_paid_usd_close"]:
            check(year_end(2021) < date.fromisoformat(ex) < date.fromisoformat(paid)
                  <= year_end(2022), "Bank dividend date")
            total += Q(amount)
            shares += shares * Q(amount) / (Q(close) - epsilon)
        check(total == Q("2.24"), "Bank payments")
        return shares * (Q("115.22") + epsilon)
    alt = wealth(Q("318.91"))
    normal = wealth(Q("323.47"))
    facts = dict(annual_pct=normal, low_pct=wealth(Q("323.47"), -Q("0.005")),
                 high_pct=wealth(Q("323.47"), Q("0.005")), conflict_pct=alt,
                 price_only_pct=Q("115.22") / Q("323.47"),
                 simple_cash_pct=Q("117.46") / Q("323.47"))
    for k, v in facts.items():
        compare(raw[k], 100 * (v - 1), k, 8)
    checks = next(r for r in raw["separate_direct_checks"] if Q(r["per_side_rate"]) == rate)
    disputed = proceeds(Q(8000), alt, rate)
    main = proceeds(Q(8000), normal, rate)
    idle = proceeds(Q(8000), facts["price_only_pct"], rate)
    idle += revised_position(Q(8000), Q(1), rate)["invested"] * Q("2.24") / Q("323.47")
    for name, value in [("reinvested_proceeds", main), ("alternate_opening_mark_proceeds", disputed),
                        ("alternate_change", disputed - main), ("paid_cash_held_idle_proceeds", idle)]:
        compare(checks[name], value, name)
    others = sum(proceeds(Q(8000), fs[1], rate) for t, fs in register[2022] if t != "SBNY")
    needed = 88000 - others
    return {"other_four_proceeds": round(float(others), 6),
            "needed_from_bank_if_unpriced": round(float(needed), 6),
            "exact_reinvested_basket": round(float(others + main), 6),
            "alternate_opening_basket": round(float(others + disputed), 6),
            "held_cash_basket": round(float(others + idle), 6)}


def attribution(register, carry, cost, rate):
    rows = keyed(table(BASE / "Attribution.csv"), ("year", "cost"))
    check(len(rows) == 20, "Attribution rows")
    answers = {}
    for year, row in carry.items():
        record = rows[str(year), cost]
        r = register[year]
        if row["basket"] is None:
            check(all(not record[k] for k in set(record) - {"year", "cost"}), "Unpriced attribution")
            continue
        opening = row["open"]
        # Attribution starts from the six-decimal Carry opening, not the unrounded path.
        slot = round(opening, 6) / 5
        profits = [(proceeds(slot, fs[1], rate) - slot, ticker) for ticker, fs in r]
        best, leader = min(profits, key=lambda p: (-p[0], p[1]))
        no_top = sum(g for g, ticker in profits if ticker != leader)
        central = sum(8000 * fs[1] for ticker, fs in r)
        generous = sum(8000 * fs[2] for ticker, fs in r)
        check(abs(best + no_top - row["annual_gain"]) < Q(1, 1000000), "Rounding difference")
        expected = dict(opening=opening, gain=row["annual_gain"], top=leader, top_net_gain=best,
                        gain_without_top_this_year=no_top, fresh_no_charges=central,
                        fresh_no_charges_high=generous)
        for field, amount in expected.items():
            compare(record[field], amount, (year, cost, field))
        def profit(amount):
            return sum(proceeds(amount / 5, fs[1], rate) for ticker, fs in r) - amount
        required = record["opening_needed_for_48000"]
        if required:
            cents = Q(required)
            check(profit(cents - Q("0.01")) < 48000 <= profit(cents), (year, cost, required))
        else:
            check(profit(Q(40000)) <= profit(Q(20000)) < 0, (year, cost, required))
        answers[year] = dict(top=leader, top_gain=round(float(best), 6),
                             other_four_net_gains=round(float(no_top), 6),
                             no_fees_best_rounding=round(float(generous), 6))
    return answers


def main():
    check(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    start = read(HERE / "Start.json")
    check(start["review_core"].lower() == sha(HERE / "review.py"), "Changed calculations")
    check(start["review_plan"].lower() == sha(HERE / "Plan.md"), "Changed scope")
    check(core["artificial"]() == start["test"], "Test report")
    register, market, hashes = core["read_register"]()
    for filename in ["Register.csv", "Fresh.csv", "Carry.csv", "Positions.csv", "Summary.json",
                     "Attribution.csv", "Attribution.md", "Bank.json",
                     "../company_price_source/Slots.csv", "../company_price_source/PublicChecks.csv"]:
        hashes[filename] = sha(BASE / filename)
    primary = read(BASE / "Summary.json")
    numerals = verify_register(register)
    check({k: numerals[k] for k in ["annual", "graph", "ratio", "missing"]} == primary["method_counts"],
          "Method totals")
    for k in ["overlap", "source_comparisons"]:
        check(numerals[k] == primary[k], k)
    check(len({t for row in register.values() for t, _ in row if t}) == primary["unique_tickers"], "Unique tickers")
    positions = keyed(table(BASE / "Positions.csv"), ["year", "cost", "rank"])
    check(len(positions) == 100, "Positions count")
    out = {"checks_by_cost": {}, "hashes": hashes, "methods_and_overlap": dict(numerals)}
    for label, rate in FEES.items():
        gains = verify_positions(register, label, rate, positions)
        fresh = verify_accounts(register, market, label, rate, False)
        carried = verify_accounts(register, market, label, rate, True)
        rec = verify_summary(primary[label], fresh, carried, gains)
        rec["bank_check"] = bank_countercheck(read(BASE / "Bank.json"), rate, register)
        rec["attribution"] = attribution(register, carried, label, rate)
        out["checks_by_cost"][label] = rec
    out["max_rounding_difference"] = float(max(ERROR))
    out["checked_fields"] = dict(TESTED)
    out["code_and_plan"] = {k: sha(HERE / k) for k in ["review.py", "compare.py", "Plan.md", "Start.json"]}
    payload = json.dumps(out, sort_keys=True, indent=2) + "\n"
    receipt = HERE / "Match.json"
    if receipt.exists():
        check(payload == receipt.read_text(encoding="utf-8"), "Existing receipt differs")
    else:
        receipt.write_text(payload, encoding="utf-8", newline="\n")
    print("Exact independent checks passed", dict(TESTED))


if __name__ == "__main__":
    main()

