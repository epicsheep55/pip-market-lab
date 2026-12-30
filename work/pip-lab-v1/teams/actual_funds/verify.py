"""Compare the two implementations and test missing data and transaction edges offline."""
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from study import D, FEES, NAMES, enter, sell, net, multiplier, factors, spending, choice, digest


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"), parse_float=D)


def sha(path):
    return digest((HERE / path).read_bytes())


def example_tests():
    one = D(1)
    assert net(one, FEES["free"]) == 40000
    assert enter(D(8), FEES["base"]) < 7
    assert D("5.99") < sell(enter(D(8), FEES["base"]), FEES["base"]) < 6
    assert spending([one] * 10, FEES["free"])["bills"] == 0
    # A reserve sale and the remaining portfolio's final sale each cost a dollar.
    assert spending([D(44002) / 39999] + [one] * 9, (one, D(0)))["bills"] == 1
    assert spending([D(44001) / 39999] + [one] * 9, (one, D(0)))["bills"] == 0
    assert choice({"SPMO": [one, one], "MTUM": [2, one]}, 2, 4) == ["SPMO", "SPMO", "MTUM", "MTUM"]
    for test in (lambda: multiplier(None), lambda: multiplier(D(-100)),
                 lambda: factors([D(1)] * 9, 10), lambda: factors([D(1)] * 5 + [None], 6),
                 lambda: enter(D(1), FEES["base"]), lambda: choice({}, 0, 1)):
        try:
            test()
        except ValueError:
            continue
        raise AssertionError("Invalid data accepted")
    return 13


def validate():
    report, audit, late = read("Results.json"), read("independent/Audit.json"), read("late_start/Results.json")
    further = read("independent/Further.json")
    for item in ("extra.py", "check.py", "Challenges.md", "../late_start/Plan.md", "Audit.json"):
        assert sha("independent/" + item) == further["hashes"][item]
    scenarios = further["rounding"]
    assert [r["all_match"] for r in scenarios] == [True, False, True]
    assert [r["paid"] for r in scenarios] == [17, 16, 16]
    code = read("Model.json")
    for key, filename in (("plan", "Plan.md"), ("model", "study.py"), ("protocol", "Protocol.json")):
        assert sha(filename) == report["hashes"][key] == code[key].lower()
    assert sha("Plan.md") == read("Protocol.json")["sha256"].lower() == audit["plan_sha256"]
    assert sha("independent/check.py") == audit["program_sha256"]
    assert sha("independent/Scope.md") == audit["scope_sha256"]
    assert sha("late_start/Plan.md") == late["source"]["protocol"]
    assert sha("late_start/compare.py") == late["source"]["extension"]
    assert late["source"]["study_input"] == report["hashes"]["data"]
    count = {}

    def check(category, left, right, epsilon=D(0)):
        if isinstance(left, list):
            assert len(left) == len(right)
            for a, b in zip(left, right, strict=True):
                check(category, a, b, epsilon)
            return
        if epsilon:
            assert abs(left - right) <= epsilon, (category, left, right)
        else:
            assert left == right, (category, left, right)
        count[category] = count.get(category, 0) + 1

    for label in FEES:
        x, y = report["outcomes"][label], audit["zero" if label == "free" else label]
        extra = further["zero" if label == "free" else label]
        check("small", x["small"]["flat"], y["eight_dollar_immediate_liquidation"])
        for name in NAMES:
            a, b = x[name], y["retained"][name]
            for i, j in (("first", "first"), ("best", "best_fresh"), ("worst", "worst_fresh"),
                         ("years_1_5", "first_half"), ("years_6_10", "second_half"),
                         ("losses", "fresh_losses"), ("fresh_hits", "fresh_hits"),
                         ("best_year", "largest_year"), ("without_best", "no_best_120"),
                         ("at120", "at_120"), ("at126", "at_126"), ("h1_added", "gain_2026")):
                check("retain", a[i], b[j])
            check("retain", a["worst_year_end_drop_pct"], b["annual_drawdown_pct"], D("0.000005"))
            check("precision", a["closing_range"], y["rounding"][name]["range_120"])
            for i, j in (("start", "savings"), ("funded_by_year", "installments"), ("bills", "paid"),
                         ("paid", "withdrawn"), ("first_miss", "first_miss"), ("ending", "ending"),
                         ("low", "minimum_remaining"), ("net_investment", "investment_gain"),
                         ("earned_after_saving", "spending_period_gain")):
                check("spending", a["spending"][i], y["reserves"][name][j])
            check("spending", a["spending"]["breached"], bool(y["reserves"][name]["under_principal"]))
            check("spending", a["spending"]["depleted_savings"], -y["reserves"][name]["change_from_savings"])
            for i, j in (("crossed", "monthly_gains_at_least_4000"), ("losses", "monthly_losses"),
                         ("worst", "worst"), ("month", "worst_month")):
                check("six_months", a["h1_months"][i], y["h1_months"][name][j])
            m = late[label][name]
            assert m["before"] == a["at120"] and m["funded"] == 12
            assert m["paid_through_june"] == m["cash_left"] == 24000
            assert abs(m["total"] - m["before"] - m["change"]) <= D("0.01")
            assert abs(m["total"] + m["paid_through_june"] + m["foregone_plus_charge"] - a["at126"]) <= D("0.01")
            if label != "free":  # Additional bounds were calculated only for the two fee-paying cases.
                assert a["spending"]["funded_by_year"] in extra["annual_bounds"][name]["possible"]
            for i, j in (("before", "opening"), ("paid_through_june", "spent"), ("cash_left", "cash_left"),
                         ("total", "june_wealth"), ("change", "versus_opening"), ("investment_gain", "investment_gain"),
                         ("foregone_plus_charge", "difference_after_payments"), ("low", "nport_min_wealth"),
                         ("low_month", "nport_min_month"), ("monthly_reconciliation", "nport_june_vs_primary")):
                check("late", m[i], extra["late"][name][j])
            check("late", m["funded"] * 4000, extra["late"][name]["earmarked"])
            if "market" in a:
                for key in ("years_6_10", "half_only", "from_2021_through_june"):
                    check("market", a["market"][key], extra["market"][name][key])
            if "market10_estimate" in a:
                check("market", a["market10_estimate"], extra["market"][name]["ten_year_estimate"])
        for lag, style in (("1", "same_close"), ("2", "delayed")):
            u = y[style]
            for n, endpoint in (("10", "at_120"), ("11", "at_126")):
                part = x["lag"][lag][n]
                check("switch", part["switch_years"], u["switch_years"])
                check("switch", part["out"], u["outcomes"][endpoint])
                check("switch", part["switches"], u[n]["switches"])
                check("switch", part["compounded_switch_cost"], u[n]["loss_from_switch_costs"])
                check("switch_tickets", part["fees_at_switch"], extra["switch_charges"][lag][n])
                for f in NAMES[:2]:
                    check("switch", part["edge"][f], u[n]["difference_vs_static"][f])
    return dict(independent_comparisons=sum(count.values()), categories=count,
                synthetic_cases=example_tests(), mismatches=0,
                audit_sha256=sha("independent/Audit.json"), results_sha256=sha("Results.json"),
                further_sha256=sha("independent/Further.json"),
                supplement_sha256=sha("late_start/Results.json"), verify_sha256=sha("verify.py"))


if __name__ == "__main__":
    assert __debug__, "Run checks with assertions enabled"
    print(json.dumps(validate(), indent=2))
