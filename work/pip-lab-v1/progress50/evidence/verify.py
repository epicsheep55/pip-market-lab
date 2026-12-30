"""Read-only review of the original $8 work. No proposals or nominations."""
import csv
import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal as D
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
CALC = HERE / "calculator"
SCRIPTS = {
    "evidence50": "steps.py", "progress_bars": "progress_bars/check.py",
    "months": "months/check.py", "regimes": "regimes/check.py",
    "fees": "fees/check.py", "outliers": "outliers/check.py",
    "critic": "critic/check.py", "controls": "controls/control.py",
    "status": "status/check.py",
}
COUNTS = {"evidence50": 4, "calculator": 1068, "progress_bars": 2,
          "months": 17, "regimes": 266, "fees": 2124, "outliers": 532,
          "critic": 267, "controls": 7, "status": 19}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read(path):
    return json.loads(path.read_bytes())


def scripts():
    # These checks read retained records and do not rewrite their reports.
    results = {}
    for key, name in SCRIPTS.items():
        report = subprocess.run([sys.executable, "-B", "-I", "-S", str(HERE / name)],
                                check=True, cwd=HERE, capture_output=True)
        results[key] = report.stdout.decode("ascii")
    assert json.loads(results["outliers"]) == read(HERE / "outliers/Metrics.json")
    regimes = read(HERE / "regimes/Results.json")
    assert json.loads(results["regimes"]) == regimes["net_usd"]
    assert regimes["script_sha256"] == sha(HERE / SCRIPTS["regimes"])
    assert "19 checks passed" in results["status"]
    assert "6122 positive" in results["controls"] and "35245 pairs" in results["controls"]
    assert "(60, 15, 0)" in results["critic"]
    assert "2124" in results["fees"] and "2/2 bars verified" in results["progress_bars"]
    assert "29 485 185 300" in results["months"] and "2026-09-18" in results["months"]
    print("Reproduced the lead map and eight read-only worker checks.")


def original():
    proof = read(CALC / "OriginalChecks.json")
    for key, file in [("calculator", "calculate.py"), ("accounts", "Original.csv"),
                      ("months", "OriginalMonthly.csv")]:
        assert proof[key + "_sha256"] == sha(CALC / file)
    assert proof["original_sales_matched"] == 1064 and proof["passive_sales_matched"] == 4
    assert proof["nominations_per_rule"] == 2056 and proof["rules"] == 1
    assert proof["accounts"] == 8 and proof["account_months"] == 88
    assert proof["screen_passes"] == 0
    source = LAB / "runs/brief29/margin"
    summary = read(source / "Summary.json")
    assert proof["reference_sha256"] == sha(source / "Lots.json") == summary["log"]
    assert proof["nominations_sha256"] == sha(LAB / "teams/quantity_hold/Signals.csv")
    ledgers = read(source / "Lots.json")
    accounts = rows(CALC / "Original.csv")
    monthly = rows(CALC / "OriginalMonthly.csv")
    prior = rows(HERE / "months/Months.csv")
    assert len(accounts) == 8 and len(monthly) == 88 and len(prior) == 34
    assert {(r["span"], r["micro"]) for r in accounts} == {
        (s, c) for s in ("all", "recent") for c in ("0", "200", "310", "3100")}
    for row in accounts:
        c, span = row["micro"], row["span"]
        assert row["rule"] == "original" and row["unresolved"] == row["rule_pass"] == "0"
        assert row["missing_entry"] == "0" and row["outstanding_debit"] == "0"
        fields = ("sales", "busy", "late", "abstain", "failed_close", "failed_open")
        assert sum(int(row[name]) for name in fields) == (2056 if span == "all" else 596)
        assert D(row["cash"]) - 8 == D(row["closed_net"])
        detail = [m for m in monthly if (m["span"], m["micro"]) == (span, c)]
        assert len(detail) == (17 if span == "all" else 5)
        assert sum(int(m["sales"]) for m in detail) == int(row["sales"])
        assert sum(int(m["partial"]) for m in detail) == 1 and detail[-1]["days"] == "27"
        closed = D(8)
        for m in detail:
            closed += D(m["closed_net"])
            assert D(m["cash"]) + D(m["open_debit"]) == D(m["start_plus_closed_net"]) == closed
            if span == "all" and c in ("0", "200"):
                ref, = (v for v in prior if D(v["added_usd_per_side"]) * 1000000 == D(c)
                        and v["month_utc"] == m["month"])
                assert [D(m[k]) for k in ("sales", "cash", "open_debit", "closed_net")] == [
                    D(ref[k]) for k in ("sales", "cash_usd", "open_debit_usd", "realized_usd")]
        assert closed == D(row["cash"]) and D(detail[-1]["open_debit"]) == 0
        if span == "recent":
            assert int(row["sales"]) == 61 and D(row["cash"]) < D(row["passive"]) < 8
            continue
        ledger = ledgers[c]["active"]
        pnl = [D(t[9]) - D(t[8]) for t in ledger]
        by_asset = [sum(x for x, t in zip(pnl, ledger) if t[1] == name)
                    for name in {t[1] for t in ledger}]
        assert 8 + sum(pnl) == D(row["cash"]) == D(summary["costs"][c]["cash"])
        assert 8 + sum(pnl) - max([D(0), *pnl]) == D(row["no_best"])
        assert 8 + sum(pnl) - max([D(0), *by_asset]) == D(row["no_asset"])
        assert int(row["positive"]) == sum(x > 0 for x in pnl)
        assert int(row["stops"]) == sum(t[4] == "stop" for t in ledger)
        balances = [D(8)] + [D(t[-1]) for t in ledger]
        assert max(max(balances[:k + 1]) - x for k, x in enumerate(balances)) == D(row["drawdown"])
        assert D(row["passive"]) == D(ledgers[c]["passive"][0][-1])
    print("Checked eight original accounts and 88 monthly balances. Matched 34 monthly rows to independent ledgers.")


def handoff():
    roster = read(HERE / "Team.json")
    assert len(roster) == len(COUNTS) and {r["id"] for r in roster} == set(COUNTS)
    docs = [HERE / "Steps.md", HERE / "Next.md"]
    for entry in roster:
        key = entry["id"]
        assert entry["team"] == "evidence" and entry["done"] == entry["total"] == COUNTS[key]
        assert entry["file"] == ("Review.md" if key == "evidence50" else key + "/Note.md")
        assert set(entry) == set("id team title step done total unit measure result challenge next file".split())
        assert all(str(v).strip() for v in entry.values())
        docs.append(HERE / entry["file"])
    links = 0
    for doc in docs:
        for ref in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            file = (doc.parent / unquote(ref.split("#")[0])).resolve()
            assert file.is_relative_to(LAB) and file.exists(), (doc.name, ref)
            links += 1
    print(f"Checked {len(roster)} assignments and {links} local evidence links.")


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode:
        raise SystemExit("Use Python 3.12 -B with assertions enabled")
    scripts()
    original()
    handoff()
