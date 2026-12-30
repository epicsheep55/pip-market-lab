"""Read only the independent reconstruction. Compare bill deadlines and risk clocks."""
from collections import Counter
import csv
import json
from statistics import median
from market import D, HERE, digest
from rebuild import KEY, write_csv


def read(filename):
    with (HERE / filename).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    hashes = json.loads((HERE / "Rebuilt.json").read_text())["hashes"]
    assert all(digest(HERE / f) == h for f, h in hashes.items())
    accounts = {tuple(r[k] for k in KEY): r for r in read("Rebuilt.csv")}
    assert len(accounts) == 396
    ordinary = {k: r for k, r in accounts.items()
                if k[1] != "CASH" and k[3] != "zero" and k[4] == "base"}
    assert len(ordinary) == 108
    primary = ("2017-01", "QQQ", "2000", "standard", "base")
    risks = []
    for k, a in ordinary.items():
        daily = D(a["drawdown"])
        end_only = D(a["monthly_drawdown"])
        assert daily >= end_only
        risks.append(dict(**dict(zip(KEY, k)), daily=daily, month_end=end_only,
                          understatement_pp=(daily - end_only) * 100, peak=a["peak"], trough=a["trough"],
                          month_peak=a["month_peak"], month_trough=a["month_trough"],
                          spending_cash_drop=a["spending_account_drawdown"],
                          spending_sessions=a["spending_days"], below_principal=a["spending_days_below_supplied"],
                          on_time=a["full_available"], on_time_early=a["first_session_full"],
                          gap=a["available_shortfall"], gap_early=a["first_session_shortfall"],
                          received_after_last_early_bill=a["late_cash"], pending=a["pending"]))
        assert D(a["available_shortfall"]) + D(a["late_cash"]) == D(a["first_session_shortfall"])
    write_csv("Deadlines.csv", risks)

    pairs = []
    for k, p in ordinary.items():
        if k[-1] != "partial":
            continue
        f = ordinary[k[:-1] + ("full",)]
        delta = lambda label: D(p[label]) - D(f[label])
        earnings_difference = delta("gain")
        fees_saved = -delta("fees")
        assert abs(earnings_difference - fees_saved - delta("gross_gap") - delta("gross_other")) < D("1e-12")
        diff_bills, diff_gap = delta("full_available"), delta("available_shortfall")
        pairs.append(dict(**dict(zip(KEY[:-1], k[:-1])), change_gain=earnings_difference,
                          fees_saved=fees_saved, change_interim_move=delta("gross_gap"),
                          change_other_move=delta("gross_other"), change_full_bills=int(diff_bills),
                          change_gap=diff_gap, opposite=diff_bills * diff_gap > 0))
    assert len(pairs) == 36
    metrics = [r["understatement_pp"] for r in risks]
    negative = [p for p in pairs if p["change_gain"] < 0]
    def tally(name):
        return dict(Counter("higher" if p[name] > 0 else "lower" if p[name] < 0 else "equal" for p in pairs))
    terms = [r for r in read("Thresholds.csv") if tuple(r[name] for name in KEY[:-1]) == primary]
    assert len(terms) == 53
    for r in terms:
        assert (D(r["actual_ratio"]) > D(r["break_even_ratio"])) == (D(r["partial_advantage"]) > 0)
    spending = [r for r in read("Primary.csv") if r["policy"] == "partial" and int(r["n"]) > 60]
    late = [r for r in spending if D(r["paid"]) > D(r["first_session_paid"])]
    assert len(late) == 1 and late[0]["month"] == "2022-02"
    assert D(spending[-1]["late_cash"]) == 2000 and D(spending[-1]["pending"]) == 2000
    assert all((r["release_day"] == r["fourth_session"] > r["first_session"])
               for r in spending if D(r["released"]))
    result = {
        "hashes": {f: digest(HERE / f) for f in ["Rebuilt.json", "Deadlines.csv", "challenge.py"]},
        "base_market_accounts": len(risks), "month_end_omission": {
            "lower_drawdown_count": sum(v > 0 for v in metrics),
            "median_percentage_points": median(metrics),
            "largest": max(risks, key=lambda r: r["understatement_pp"])},
        "first_session_deadline": {
            "additional_shortfalls": sum(D(r["gap_early"]) > D(r["gap"]) for r in risks),
            "fewer_full_bills": sum(int(r["on_time_early"]) < int(r["on_time"]) for r in risks),
            "primary_first_release": late[0]["release_day"], "primary_second_bill": late[0]["first_session"],
            "primary_first_full_bill": spending[2]["first_session"],
            "primary_paid": sum(D(r["first_session_paid"]) for r in spending),
            "primary_shortfall": sum(D(r["first_session_gap"]) for r in spending),
            "delayed_amount_received_by_cutoff": D(spending[-1]["late_cash"]),
            "portfolio_still_pending_at_cutoff": D(spending[-1]["pending"])},
        "ordinary_pairs": len(pairs), "partial_gain": tally("change_gain"),
        "partial_fees_saved": tally("fees_saved"), "partial_full_bills": tally("change_full_bills"),
        "partial_gap": tally("change_gap"), "opposite": [p for p in pairs if p["opposite"]],
        "partial_behind_after_fees": negative, "primary": next(p for p in pairs
            if tuple(p[k] for k in KEY[:-1]) == primary),
        "primary_break_even": {
            "intervals": len(terms), "favor_partial": sum(D(r["partial_advantage"]) > 0 for r in terms),
            "lowest": min(terms, key=lambda r: D(r["partial_advantage"])),
            "highest": max(terms, key=lambda r: D(r["partial_advantage"]))},
    }
    (HERE / "Challenge.json").write_text(json.dumps(result, default=str, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, default=str, indent=2))


if __name__ == "__main__":
    main()
