"""Python 3.12 -B -I -S. Check synthetic boundaries and the pinned full ledgers."""
import csv
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def sale(entry, exit_time, coin, value):
    return dict(entry=entry + ":00Z", exit=exit_time + ":00Z", symbol=coin,
                debit=".50", credit=str(D(".50") + D(value)), net=value)


boundary = sale("2025-08-31T01", "2025-09-01T00", "BTC", ".35")
other = [sale("2025-09-01T00", "2025-09-02T00", "BTC", "-.05"),
         sale("2025-10-02T01", "2025-10-03T01", "ETH", ".12"),
         sale("2025-10-04T01", "2025-10-05T01", "ETH", ".08"),
         sale("2025-11-03T01", "2025-11-04T01", "BTC", ".11"),
         sale("2025-12-31T07", "2026-01-01T07", "SOL", ".45")]
trial = analyze({("kucoin", "0"): [boundary] + other})["kucoin|0"]
changed = trial["2025-09"]
assert len(trial) == 13 and changed["n"] == 4
assert changed["removed_n"] == 1 and F(changed["removed_net"]) == F(".35")
assert F(changed["net"]) == F(".26") and F(changed["less_sale"]) == F(".14")
assert F(changed["less_coin"]) == F(".06") and F(changed["less_month"]) == F(".06")
assert trial["2026-01"]["n"] == 0 and trial["2026-01"]["removed_n"] == 1
assert trial["2026-08"]["removed_n"] == 0 and trial["2026-08"]["less_coin"] == "0"
negative = analyze({("kucoin", "0"): [other[0]]})["kucoin|0"]["2025-09"]
assert all(F(negative[k]) == F("-.05") for k in ("net", "less_coin", "less_month", "less_sale"))
print("7 synthetic checks passed")


def exact(rows):
    amounts = [F(r["net"]) for r in rows]
    total = sum(amounts, F(0))
    answer = {"net": total}
    for label, keys in (("less_sale", list(range(len(rows)))),
                        ("less_coin", [r["symbol"] for r in rows]),
                        ("less_month", [r["exit"][:7] for r in rows])):
        # Sum every possible remaining subset, including no deletion.
        answer[label] = min([total] + [sum(x for x, k in zip(amounts, keys) if k != skip)
                                        for skip in set(keys)])
    return answer


def audit():
    root = Path(__file__).resolve().parents[3] / "ideas/round47"
    for file, expected in (
            ("Release.json", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"),
            ("Agreement.json", "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"),
            ("Sales.csv", "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7")):
        assert sha256((root / file).read_bytes()).hexdigest() == expected
    cases = {}
    with (root / "Sales.csv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["window"] == "full":
                cases.setdefault((row["feed"], row["micro"]), []).append(row)
    out = json.loads(json.dumps(analyze(cases)))
    assert len(out) == 4
    affected, changed, shifts = [], [], []
    for key, rows in cases.items():
        case = "|".join(key)
        assert len(out[case]) == 13
        for start, result in out[case].items():
            def offset(date):
                return (int(date[:4]) - int(start[:4])) * 12 + int(date[5:7]) - int(start[5:7])
            original = [r for r in rows if 0 <= offset(r["exit"]) < 4]
            kept = [r for r in original if offset(r["entry"]) >= 0]
            before, after = exact(original), exact(kept)
            assert result["n"] == len(kept) and result["removed_n"] == len(original) - len(kept)
            assert F(result["removed_net"]) == before["net"] - after["net"]
            if result["removed_n"]:
                affected.append((case, start, result["removed_n"], result["removed_net"]))
            for k, v in after.items():
                assert F(result[k]) == v
                if v != before[k]:
                    changed.append((case, start, k))
                if (v > 0) != (before[k] > 0):
                    shifts.append((case, start, k, str(float(before[k])), str(float(v))))
    print("52 windows verified. Affected windows", affected)
    print("Changed amounts", len(changed), "of 208. Strict sign changes", shifts)


if __name__ == "__main__":
    audit()
