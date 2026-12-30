"""One command verifies the prices, proofs, original ledgers and all outputs."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import combinations, product
from pathlib import Path
import re
import subprocess
import sys

HOME = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME))
import ceilings as oracle


def invented():
    def stamp(n):
        return (datetime(2025, 8, 1) + timedelta(hours=n)).strftime("%Y-%m-%dT%H:%MZ")
    def row(start, end, cents):
        gain = D(cents)/100
        return dict(decision=stamp(start), entry=stamp(start+1), exit=stamp(end),
                    symbol="ABC", debit=".62", credit=str(D(".62")+gain), net=str(gain))
    # These intervals contain equal-hour blocks, early sales and different end orders.
    appointments = [(0,25), (6,12), (12,16), (18,25), (24,49), (30,34)]
    cases = 0
    for gains in product((-1, 0, 2), repeat=6):
        rows = [row(*a, g) for a, g in zip(appointments, gains, strict=True)]
        values, recover = oracle.frontier(rows)
        for count in range(7):
            exact = max((sum(D(r["net"]) for r in subset) for subset in combinations(rows, count)
                         if all(x["exit"] < y["decision"] for x, y in zip(subset, subset[1:]))),
                        default=None)
            if exact is None:
                assert len(values) <= count
            else:
                path = recover(count)
                assert len(path) == count and values[count] == exact
                assert D(oracle.walk(path)["gain"]) == exact
            cases += 1
    for flawed in ([row(0, 6, 1), row(6, 12, 1)], [row(0, 6, 1)]*2,
                   [row(i, i+2, -50) for i in range(0, 36, 6)]):
        try:
            oracle.walk(flawed)
        except ValueError:
            continue
        raise AssertionError("overlap or cap breach accepted")
    print(cases, "independent exact-count checks and three rejection checks passed")


def run_checked(path, *args, isolated=False):
    flags = ["-B", "-S"] + (["-I"] if isolated else [])
    result = subprocess.run([sys.executable, *flags, path.name, *args], cwd=path.parent,
                            capture_output=True, text=True, errors="replace", timeout=180)
    if result.returncode:
        raise RuntimeError((path.name, result.stdout, result.stderr))
    print(path.relative_to(HOME), "verified")


def review_checks(rows):
    by_case = {(r["window"], r["feed"], r["micro"]): r for r in rows}
    reviewed = set()
    for line in (HOME / "Review.md").read_text(encoding="utf-8").splitlines():
        fields = [f.strip().replace("−", "-") for f in line.split("|")[1:-1]]
        if len(fields) == 8 and fields[0] in ("Full", "Restart"):
            w, f, step = fields[:3]
            m = {"Base": "0", "Extra": "200"}[step]
            row = by_case[w.lower(), f.lower(), m]
            names = ("daily_net", "delete", "freed", "delete_no_zec", "freed_no_zec")
            assert [D(x) for x in fields[3:]] == [round(D(row[k]) * 100, 2) for k in names], fields
            reviewed.add(("gains", w, f, step))
        if line.startswith(("| KuCoin ", "| Binance ")):
            f, step = fields[0].split()
            m = {"base": "0", "extra": "200"}[step]
            row = by_case["restart", f.lower(), m]
            names = ("eligible", "max_count", "profitable_count", "max_count_no_zec", "profitable_count_no_zec")
            assert [int(x) for x in fields[1:]] == [row[k] for k in names]
            reviewed.add(("counts", f, step))
    assert len(reviewed) == 12
    for note in HOME.rglob("*.md"):
        for name in re.findall(r"\]\(([^)]+)\)", note.read_text(encoding="utf-8")):
            assert (note.parent / name).is_file(), (note, name)
    print("Verified 60 displayed numbers and all local evidence links")


if __name__ == "__main__":
    oracle.guard()
    invented()
    for worker in oracle.OWNERS:
        run_checked(HOME/worker/"test.py")
    run_checked(HOME/"opportunities.py", "verify", isolated=True)
    rows, data = oracle.check(reprice=True)
    assert len(rows) == 8 and data["new_forward_sales"] == 0
    assert all(row["delete_joint"] and row["freed_joint"] for row in rows)
    for row in rows:
        if row["window"] == "full":
            assert row["freed_count"] >= 100 and row["freed_count_no_zec"] >= 100
            assert 0 < D(row["freed_no_zec"]) < D(row["daily_net"])
        else:
            assert row["recorded"] == row["max_count"] == 35
            assert row["profitable_count"] < row["max_count"] < 100
            assert row["profitable_count_no_zec"] < row["max_count_no_zec"]
    oracle.publish(rows, data)
    review_checks(rows)
