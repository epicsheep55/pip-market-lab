"""Monthly durability only. Reconcile the five checks to the two frozen ledgers."""
import csv
import io
import re
import statistics
import subprocess
import sys
from decimal import Decimal as D
from itertools import product
from pathlib import Path

if sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode or not __debug__:
    raise SystemExit("Run under Python 3.12 -B with assertions enabled")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
keys = list(product(("original", "robustness/omit_jump", "costs/impulse"),
                    ("all", "recent"), ("0", "200")))


def load(path):
    data = {k: [] for k in keys}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for r in csv.DictReader(stream):
            key = r["rule"], r["span"], r["micro"]
            if key in data:
                data[key].append(r)
    return data


def check_workers():
    docs = [HERE / "Review.md"]
    for name in ("months", "hundred", "time", "drawdowns", "critic"):
        folder = HERE / name
        report = folder / "Note.md"
        docs.append(report)
        script = folder / ("duration.py" if name == "time" else "check.py")
        test = subprocess.run([sys.executable, "-B", "-I", "-S", "-X", "utf8", str(script)],
                              cwd=folder, capture_output=True, check=True, encoding="utf-8")
        output = test.stdout
        if name in ("hundred", "drawdowns"):
            csv_name = "Blocks.csv" if name == "hundred" else "Drawdowns.csv"
            assert output == (folder / csv_name).read_text(encoding="utf-8-sig")
        if name == "time":
            assert all(line in report.read_text(encoding="utf-8") for line in output.splitlines()[:6])
        if name == "critic":
            for span in ("recent", "all"):
                assert sum(line.startswith(span + " 5 net ") and line.endswith("ahead 5 gains 2 both 2")
                           for line in output.splitlines()) == 4
        if name == "months":
            assert "132 with open debit 24" in output
    for doc in docs:
        for ref in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            assert (doc.parent / ref).is_file(), (doc.name, ref)


def review():
    tx = load(ROOT / "Sales.csv")
    months = load(ROOT / "evidence/calculator/AccountsMonthly.csv")
    declines = load(HERE / "drawdowns/Drawdowns.csv")
    with (HERE / "hundred/Blocks.csv").open(encoding="utf-8-sig", newline="") as stream:
        blocks = {(r["rule"], r["micro"]): r for r in csv.DictReader(stream)}
    assert sum(map(len, tx.values())) == 1334 and sum(map(len, months.values())) == 132
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow("rule span micro sales days full_months gained lost median_usd mean_usd worst_month worst_usd partial_usd net_usd drawdown_usd".split())
    for key in keys:
        rule, span, micro = key
        tape = tx[key]
        records = months[key]
        series = [D(8)] + [D(r["settled"]) for r in tape]
        dd, = declines[key]
        assert D(dd["end"]) == series[-1] and int(dd["sales"]) == len(tape)
        assert D(dd["loss"]) == max(x - min(series[i:]) for i, x in enumerate(series))
        realized = []
        for m in records:
            sales = [r for r in tape if r["exit"][:7] == m["month"]]
            total = sum(D(r["credit"]) - D(r["debit"]) for r in sales)
            assert total == D(m["closed_net"]) and len(sales) == int(m["sales"])
            assert m["account_resolved"] == "1"
            realized.append(total)
        full = realized[:-1]
        assert all(r["partial"] == "0" for r in records[:-1]) and records[-1]["partial"] == "1"
        assert records[-1]["days"] == "27" and series[-1] == 8 + sum(realized)
        assert len(full) == (16 if span == "all" else 4)
        if span == "all":
            first, last = series[100] - series[0], series[-1] - series[-101]
            b = blocks[rule, micro]
            assert D(b["first_net"]) == first > last == D(b["latest_net"])
            assert int(b["shared_sales"]) == max(0, 200 - len(tape))
            assert (last > 0) == (rule != "original")
            assert sum(v > 0 for v in full) == (7 if rule == "original" else 8)
        else:
            assert len(tape) < 100 and dd["recovery_utc"] == "unrecovered"
            if rule != "original":
                assert all(v > D(b["closed_net"]) for v, b in
                           zip(realized, months["original", span, micro], strict=True))
                assert sum(v > 0 for v in realized) == 2
        worst = min(full)
        writer.writerow([*key, len(tape), sum(int(m["days"]) for m in records), len(full),
                         sum(x > 0 for x in full), sum(x < 0 for x in full),
                         statistics.median(full), sum(full) / len(full),
                         records[full.index(worst)]["month"], worst, realized[-1],
                         series[-1] - 8, dd["loss"]])
    return out.getvalue()


if __name__ == "__main__":
    results = review()
    target = HERE / "Monthly.csv"
    if sys.argv[1:] == ["--save"]:
        with target.open("x", encoding="utf-8", newline="") as stream:
            stream.write(results)
    assert target.read_text(encoding="utf-8") == results
    check_workers()
    print("Five reviews reproduced. Checked 12 accounts, 132 month ends and 1,334 overlapping sale records.")
