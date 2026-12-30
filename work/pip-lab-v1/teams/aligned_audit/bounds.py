"""PIP-56 summary reconciliation. Counts only. No I/O."""
from fractions import Fraction

GROUPS = ("paired", "other_risk_pass")
FIELDS = set(("missing complete late_base_only late_end_only late_both aligned won lost tied "
              "strong_standard other_standard strong_stress other_stress").split())


def require(value, label):
    if not value:
        raise ValueError(label)


def verify(data, original):
    require(set(data) == set(GROUPS) | {"clean"}, "alignment groups")
    require(data["clean"] is (bool(original["integrity"]) and not original["conflicted_pools"]), "clean")
    all_pairs, subset = (data[g] for g in GROUPS)
    n, m = all_pairs["starts"], subset["starts"]
    require(type(n) is type(m) is int and n == original["paired"]["starts"] and
            max(0, n - original["other"]["starts"] + original["both_other"]["starts"]) <= m <=
            min(n, original["both_other"]["starts"]), "other-risk subset")
    for h in ("primary", "secondary"):
        for g in GROUPS:
            out = data[g][h]
            k = data[g]["starts"]
            require(set(out) == FIELDS and all(type(t) is int and 0 <= t <= k for t in out.values()),
                    "alignment count domain")
            require(out["missing"] + out["complete"] == k and out["aligned"] + out["late_base_only"] +
                    out["late_end_only"] + out["late_both"] == out["complete"], "clock split")
            require(out["won"] + out["lost"] + out["tied"] == out["aligned"], "aligned comparisons")
            for side in ("strong", "other"):
                category = "both_other" if side == "other" and g == "other_risk_pass" else side
                standard, stress = out[side + "_standard"], out[side + "_stress"]
                stock = original[category][h]
                require(stress <= standard <= out["aligned"], "nested cost thresholds")
                for cost in ("standard", "stress"):
                    available = stock[cost]["cleared"]
                    require(max(0, out["aligned"] + available - stock["priced"]) <= out[side + "_" + cost]
                            <= available, "cost availability")
        full, narrow = all_pairs[h], subset[h]
        ref = original["paired"][h]
        require((full["missing"], full["complete"]) == (ref["missing"], ref["priced"]), "original comparison")
        require(full["won"] <= ref["wins"] and full["lost"] <= ref["losses"] and full["tied"] <= ref["ties"],
                "aligned result capacity")
        require(full["late_end_only"] + full["late_both"] >= ref["end_gap"]["over_120"], "endpoint skew")
        require(full["late_base_only"] + full["late_both"] + full["missing"] >=
                original["paired"]["baseline_gap"]["over_120"], "baseline skew")
        for name in FIELDS:
            require(0 <= full[name] - narrow[name] <= n - m, "nested paired counts")
        for name in ("strong_standard", "other_standard", "strong_stress", "other_stress"):
            require(full[name] - narrow[name] <= full["aligned"] - narrow["aligned"], "nested aligned costs")
    return True


def half(five):
    require(len(five) == 5, "five periods")
    answer = {}
    for group in GROUPS:
        n = sum(b[group]["starts"] for b in five)
        c = {k: sum(b[group]["primary"][k] for b in five) for k in FIELDS}
        flags = dict(min_n=n >= 30, coverage=bool(n and Fraction(c["aligned"], n) >= Fraction(4, 5)),
                     won=c["won"] > n // 2, stress=c["strong_stress"] > n // 2,
                     clean=all(b["clean"] is True for b in five))
        answer[group] = dict(starts=n, counts=c, checks=flags, passed=all(flags.values()))
    return answer
