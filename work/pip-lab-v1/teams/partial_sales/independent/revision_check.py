"""Compare every field with the first release, preserving the first disagreement record."""
from collections import Counter
import csv
import json
from market import D, HERE, digest
from rebuild import KEY
from tie_proof import original_table


def main():
    before = json.loads((HERE / "Discrepancy.json").read_text(encoding="utf-8"))
    after = json.loads((HERE / "Agreement.json").read_text(encoding="utf-8"))
    assert after["differences"] == 0 and after["checks"] == before["checks"]
    old_root = original_table().parent
    assert old_root != HERE.parent
    with (HERE / "DateProof.csv").open(newline="") as stream:
        flagged = {tuple(r[k] for k in (*KEY, "n")): r for r in csv.DictReader(stream)
                   if r["originally_later"] == "lead"}
    assert len(flagged) == 9
    delta = {}
    when = []
    total = 0
    for name, group in before["tables"].items():
        old_path = old_root / (name + ".csv")
        new_path = HERE.parent / (name + ".csv")
        assert digest(old_path) == group["lead_sha256"]
        assert digest(new_path) == after["tables"][name]["lead_sha256"]
        changed, maximum = Counter(), Counter()
        count = 0
        with old_path.open(newline="", encoding="utf-8-sig") as f, new_path.open(newline="", encoding="utf-8-sig") as g:
            original, updated = csv.DictReader(f), csv.DictReader(g)
            assert original.fieldnames == updated.fieldnames
            for a, b in zip(original, updated, strict=True):
                assert set(a) == set(b)
                count += len(a)
                if a == b:
                    continue
                for field in a:
                    if a[field] == b[field]:
                        continue
                    changed[field] += 1
                    if name == "Months" and field == "min_daily_day":
                        key = tuple(a[k] for k in (*KEY, "n"))
                        assert key in flagged
                        assert a[field] == flagged[key]["later"] and b[field] == flagged[key]["earliest"]
                        when.append(key)
                    else:
                        absolute = abs(D(a[field])-D(b[field]))
                        assert field in ("min_daily_value", "monthly_principal_gap", "peak_principal_gap",
                                         "max_below_principal", "spend_max_below_principal",
                                         "drawdown", "full_drawdown", "partial_drawdown", "drawdown_reduction",
                                         "full_spend_deficit", "partial_spend_deficit")
                        assert absolute < D("1e-9")
                        maximum[field] = max(maximum[field], absolute)
        assert count == group["checks"]
        total += count
        delta[name] = dict(fields=count, changed=changed, max_abs_change=maximum)
    assert sorted(when) == sorted(flagged)
    unchanged = {}
    for report_name in ["Original.csv", "breakpoints/Crossings.csv", "breakpoints/Evaluations.csv"]:
        old_name, new_name = old_root / report_name, HERE.parent / report_name
        assert digest(old_name) == digest(new_name)
        unchanged[report_name] = digest(new_name)
    report = dict(fields=total, changed_dates=len(when), other_date_changes=0, details=delta,
                  byte_identical=unchanged,
                  sha256={p:digest(HERE / p) for p in
                          ("Discrepancy.json", "Agreement.json", "revision_check.py", "DateProof.csv",
                           "original_comparison/Crossings.json", "Crossings.json", "../Revision.md")})
    output = json.dumps(report, indent=2, default=str) + "\n"
    (HERE / "RevisionCheck.json").write_text(output, encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
