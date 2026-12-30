"""PIP-167 offline controls and frozen decision tables."""
from collections import Counter
from fractions import Fraction
import csv
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from exit_test import NOMINAL, RULES, amount, analyze, history, stamp


def require(condition, label):
    if not condition:
        raise ValueError(label)


def alternate(series, rule, strict):
    """Reference based on eligible index sets, rather than a running high."""
    known = [i for i, value in enumerate(series) if value is not None]
    absent = next((i for i, value in enumerate(series) if value is None), len(series))
    indices = [i for i in known if not strict or i < absent]
    if rule == "trail_1":
        hits = [i for i in indices if any(
            series[j] >= 10100 and series[i] <= Fraction(99, 100) * series[j]
            for j in indices if j < i)]
    else:
        limit = {"fixed_1": 10100, "fixed_2": 10200, "fixed_5": 10500}[rule]
        hits = [i for i in indices if series[i] >= limit]
    if hits:
        t = min(hits)
        if t + 1 in known:
            return "next_mark", t, series[t+1]
        return "missing_next", t, None
    if strict and absent < len(series):
        return "history_gap", None, None
    if series[-1] is None:
        return "missing_terminal", None, None
    return "continued", None, series[-1]


def boundaries():
    states = Counter()
    # 10,395 is exactly 99% of 10,500. Values include threshold equalities.
    for tail in product((None, 9899, 9999, 10000, 10100, 10200, 10395, 10500), repeat=4):
        marks = (10000, *tail)
        for policy in RULES:
            for strict in (True, False):
                got = history(marks, 10000, policy, strict)
                result = got["state"], got["trigger_hour"], got["mark_cents"]
                require(result == alternate(marks, policy, strict), (marks, policy, strict))
                states[got["state"]] += 1
    require(sum(states.values()) == 32768, "Missing test combinations")
    require(history([33300, 33632, 33633, 30000], 33300, "fixed_1", True)["trigger_hour"] == 2,
            "333-dollar equality")
    require(history([99900, 101898, None, 110000], 99900, "fixed_2", False)["mark_cents"] is None,
            "A later recovery cannot supply the missing hour")
    return dict(exhaustive=sum(states.values()), synthetic_states=states, direct_boundaries=2)


def budget_consistency(data):
    sets = 0
    for lens in data["paths"].values():
        for record in lens.values():
            sleeves = [record["accounts"][name] for name in ("breezy", "bizzy", "boozy")]
            grouped = record["independent_sleeves"]
            require((grouped is None) == any(x["summary"] is None for x in sleeves),
                    "Do not sum an incomplete sleeve")
            if grouped:
                for key in ("zero", "uniform", "full"):
                    total = sum(Fraction(x["summary"]["costs"][key]["change_cents_exact"])
                                for x in sleeves)
                    results = grouped["costs"][key]
                    require(total == Fraction(results["change_cents_exact"]), "Sleeve addition")
                    for extra in (1, 5):
                        require(amount(total - 100 * extra * grouped["decisions"])
                                == results[f"change_extra_{extra}"], "Extra charges")
                    sets += 1
    return sets


def decisions(data):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["evidence", "account", "rule", "status", "stopped_at_first_gap_utc",
                     "earlier_missing_hours", "trigger_utc", "trigger_usd", "needed_next_utc",
                     "reading_or_continued_usd", "change_before_ai", "change_vs_continuing",
                     "change_uniform_ai", "uniform_ai_extra_1", "uniform_ai_extra_5",
                     "change_full_ai", "full_ai_extra_1", "full_ai_extra_5"])
    for mode, lens in data["paths"].items():
        for rule, record in lens.items():
            for name, out in record["accounts"].items():
                detail = out["summary"]
                charges = []
                if detail:
                    costs = detail["costs"]
                    charges.extend([costs["zero"]["change"], detail["change_vs_continuing"]])
                    charges.extend(costs[case][kind] for case in ("uniform", "full")
                                   for kind in ("change", "change_extra_1", "change_extra_5"))
                writer.writerow([mode, name, rule, out["state"], stamp(out.get("first_missing_hour")),
                                 out["missing_before"] if out["trigger_hour"] is not None else None,
                                 out["trigger_utc"], amount(out["trigger_cents"]), out["next_utc"],
                                 amount(out["mark_cents"]), *(charges or [None] * 8)])
    return output.getvalue().encode()


def frozen():
    data = analyze()
    encoded = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()
    require(encoded == (HERE / "Results.json").read_bytes(), "Changed primary result")
    metadata = {}
    for label, mode in data["paths"].items():
        rows = [out for case in mode.values() for out in case["accounts"].values()]
        priced = [out for out in rows if out["state"] == "next_mark"]
        metadata[label] = dict(
            states=Counter(row["state"] for row in rows),
            positive_next_marks={scenario: sum(row["summary"]["costs"][scenario]["positive"]
                                              for row in priced)
                                 for scenario in ("zero", "uniform", "full")})
    summary = {
        "id": "PIP-167", "source": data["source_sha256"], "scope": data["scope"],
        "rules": list(RULES), "book_count_including_joint": len(NOMINAL),
        "scheduled": data["scheduled"], "observed": data["observed"],
        "missing": data["scheduled"] - data["observed"],
        "history": metadata, "controls": boundaries(),
        "sleeve_cost_sums": budget_consistency(data),
        "observed_total_peak_usd": amount(data["accounts"]["total"]["peak_cents"]),
        "observed_total_peak_profit_full_bill_usd":
            data["accounts"]["total"]["peak_less_full_bill_gain"],
    }
    tables = {"Decisions.csv": decisions(data)}
    files = ("Plan.md", "exit_test.py", "checks.py", "Results.json", "critic/Independent.json",
             "costs/Receipt.json", "costs/Bounds.csv")
    summary["sha256"] = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in files}
    summary["sha256"]["Decisions.csv"] = sha256(tables["Decisions.csv"]).hexdigest()
    tables["Receipt.json"] = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode()
    return tables


def main():
    if sys.argv[1:] not in ([], ["--record"]) or sys.version_info[:2] != (3, 12):
        raise SystemExit("Expected Python 3.12. Run without arguments to verify.")
    for name in ("critic/reconstruct.py", "costs/bounds.py"):
        subprocess.run([sys.executable, "-I", "-S", "-B", str(HERE / name)], check=True)
    tables = frozen()
    if sys.argv[1:]:
        require(not any((HERE / name).exists() for name in tables), "Preserve prior results")
        for name, content in tables.items():
            with (HERE / name).open("xb") as out:
                out.write(content)
    for name, content in tables.items():
        require((HERE / name).read_bytes() == content, name + " changed")
    print("Verified 16 histories, the descriptive comparison and 32,770 synthetic cases.")


if __name__ == "__main__":
    main()
