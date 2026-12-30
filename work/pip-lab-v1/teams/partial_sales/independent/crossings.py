"""Analytical terminal cash for two post-result diagnostics, independently of any trading engine."""
import csv
from collections import Counter
import json
from market import D, HERE, ZERO, days_by_month, digest

SOURCE = HERE.parent / "breakpoints"
FEE = D(1)
SPEND = D(2000)
DRAW = SPEND + FEE
FLOOR = D(160000)
FUNDS = ("QQQ", "SPY")
SENSITIVITIES = ("gap_percent", "rate_bp")
MONEY = D("0.00001")


class Formula:
    def __init__(self, fund, prices):
        rows = list(prices.values())
        first = [m[0][1][fund] for m in rows[:61]]
        self.last = [m[-1][1][fund] for m in rows[60:]]
        self.inside = [m[-1][1][fund] / m[3][1][fund] for m in rows[61:]]
        assert len(self.last) == 54 and len(self.inside) == 53
        self.basis = sum(((D(40000) if i == 0 else SPEND)-FEE) * self.last[0] / start
                         for i, start in enumerate(first))
        self.growth = self.last[-1] / self.last[0]
        self.removed = DRAW * sum(self.last[-1] / v for v in self.last)

    def endpoints(self, factor, x):
        shift = x / 100 if factor == "gap_percent" else ZERO
        rate = x / 10000 if factor == "rate_bp" else D("0.0005")
        t = (1 - rate) / (1 + rate)
        first_cash = t * self.basis - DRAW
        full = first_cash
        deriv = self.basis
        second = ZERO
        partial = first_cash
        full_margin = full - FLOOR
        partial_margin = partial - FEE - FLOOR
        for i, monthly_return in enumerate(self.inside, start=1):
            # Positive first derivative and nonnegative second derivative make the
            # first derivative smallest at the largest tested variable charge.
            second = monthly_return * (2 * deriv + t * second)
            deriv = monthly_return * (full - FEE + t * deriv)
            full = t * (full - FEE) * monthly_return - DRAW
            partial = partial * self.last[i] / self.last[i - 1] * (1 + (shift if i == 1 else ZERO)) - DRAW
            full_margin = min(full_margin, full - FLOOR)
            partial_margin = min(partial_margin, partial - (FEE if i < 53 else ZERO) - FLOOR)
            assert min(deriv, second, full_margin, partial_margin) > 0
        direct = t * self.basis * self.growth - self.removed + shift * first_cash * self.growth
        assert abs(direct - partial) < D("1e-32")
        return dict(full=full, partial=direct, difference=direct-full,
                    full_margin=full_margin, partial_margin=partial_margin,
                    full_bills=53, partial_bills=53, slope_gap_percent=first_cash*self.growth / 100,
                    full_minus_partial_derivative_t=deriv-self.basis*self.growth)

    def solve(self, factor):
        lo, hi = (D(-10), D(10)) if factor == "gap_percent" else (ZERO, D(20))
        left, right = self.endpoints(factor, lo), self.endpoints(factor, hi)
        assert left["difference"] < 0 < right["difference"]
        lower_margin = min(left["full_margin"], left["partial_margin"],
                           right["full_margin"], right["partial_margin"])
        if factor == "gap_percent":
            anchor = self.endpoints(factor, ZERO)
            assert anchor["slope_gap_percent"] > 0
            root = -anchor["difference"] / anchor["slope_gap_percent"]
        else:
            assert right["full_minus_partial_derivative_t"] > 0
            for _ in range(92):
                mid = (lo + hi)/2
                if self.endpoints(factor, mid)["difference"] < 0:
                    lo = mid
                else:
                    hi = mid
            root = (lo + hi)/2
        result = self.endpoints(factor, root)
        assert abs(result["difference"]) < D("1e-20")
        result.update(crossing=root, minimum_margin=lower_margin,
                      below_by_001=self.endpoints(factor, root-D(".01"))["difference"],
                      above_by_001=self.endpoints(factor, root+D(".01"))["difference"])
        if factor == "rate_bp":
            result["minimum_full_minus_partial_derivative_t"] = right["full_minus_partial_derivative_t"]
        return result


def main():
    prices = days_by_month()
    fn = {fund: Formula(fund, prices) for fund in FUNDS}
    roots = {(fund, factor): fn[fund].solve(factor) for fund in FUNDS for factor in SENSITIVITIES}
    supplied = json.loads((SOURCE / "Result.json").read_text(encoding="utf-8"))
    assert all(digest(SOURCE/f) == h for f, h in supplied["files"].items())
    maxima = Counter()
    checked = 0
    with (SOURCE/"Evaluations.csv").open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            values = fn[row["fund"]].endpoints(row["factor"], D(row["x"]))
            for label in ("full", "partial", "difference", "full_margin", "partial_margin", "full_bills", "partial_bills"):
                error = abs(D(row[label]) - values[label])
                assert error <= (ZERO if label.endswith("bills") else MONEY), (row, label, error)
                maxima[label] = max(maxima[label], error)
            checked += 1
    assert checked == supplied["checks"] == 280
    with (SOURCE/"Crossings.csv").open(newline="", encoding="utf-8-sig") as stream:
        records = list(csv.DictReader(stream))
    assert len(records) == 4
    for row in records:
        factor, fund = row["factor"], row["fund"]
        result = roots[fund, factor]
        lo, hi = D(row["lower"]), D(row["upper"])
        assert lo < result["crossing"] < hi
        low = fn[fund].endpoints(factor, lo)["difference"]
        high = fn[fund].endpoints(factor, hi)["difference"]
        assert low < 0 < high
        pairs = dict(crossing=result["crossing"], lower_difference=low, upper_difference=high,
                     tied_final=result["full"], below_by_001=result["below_by_001"],
                     above_by_001=result["above_by_001"], full_bills=53, partial_bills=53,
                     minimum_margin=result["minimum_margin"])
        for label, value in pairs.items():
            error = abs(D(row[label]) - value)
            tolerance = ZERO if label.endswith("bills") else D("1e-9") if label == "crossing" else MONEY
            assert error <= tolerance, (fund, factor, label, error)
            maxima[label] = max(maxima[label], error)
    evidence = {
        "evaluations": checked, "fields_per_evaluation": 7, "crossings": 4,
        "all_independent_crossings_inside_lead_brackets": True, "bounds": "gap +/-10%, variable 0 through 20 bp",
        "largest_difference": maxima, "independent": [dict(fund=f, factor=x, **v) for (f,x),v in roots.items()],
        "sha256": {name: digest(HERE / name) for name in
                   ("ThresholdMethod.md", "crossings.py", "../breakpoints/Plan.md", "../breakpoints/Result.json")},
    }
    (HERE / "Crossings.json").write_text(json.dumps(evidence, indent=2, default=str) + "\n", encoding="ascii")
    for key, result in roots.items():
        print(key, result["crossing"], result["full"], result["minimum_margin"])


if __name__ == "__main__":
    main()
