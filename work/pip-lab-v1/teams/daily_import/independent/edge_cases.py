"""Boundary cases supplementing check_intake.py. Synthetic inputs stay in temporary folders."""
import contextlib
import io
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_intake import Check, END, ENGINE, FIRST, PRICES, START, TAIL, bundle, change, saved
from rebuild import TICKERS, baseline, check, digest, history


def archive_edges(audit, root):
    entries, _ = baseline()
    for count in (1, 21, 22, 63, 64, 199, 200, 251, 252):
        when = list(entries)[count - 1]
        audit.invoke(root, f"archive length {count}", True, "archive", when)
        folder = root / "reports" / "archive" / when
        summary = json.loads((folder / "Summary.json").read_bytes())
        check(summary["session_count"] == count and summary["as_of"] == when, "cutoff")
        coverage = summary["coverage"]
        check(coverage["fully_scanned"] == 0 and coverage["sessions_needed_for_full_metrics"] == 253-count, "coverage")
        check(summary["market"]["status"] == "withheld", "incomplete market condition")
        check(summary["breadth"]["above_sma_200"]["eligible"] == (23 if count >= 200 else 0), "average breadth")
        for field in ("positive_63", "ahead_of_spy_63"):
            check(summary["breadth"][field]["eligible"] == (23 if count >= 64 else 0), "63 breadth")
        check([r["ticker"] for r in summary["instruments"]] == TICKERS, "incomplete list")
        for row in summary["instruments"]:
            limits = {**{f"return_{h}_pct": h + 1 for h in (21, 63, 252)}, "above_sma_200": 200,
                      "excess_63_pp": 64, "drawdown_252_pct": 252}
            check(all((row[key] is None) == (count < n) for key, n in limits.items()), "null boundary")
            check(bool(row["missing_reasons"]), "absent reason")
        check("more completed sessions" in (folder / "Daily.md").read_text(encoding="utf-8"), "missing notice")


def precision(audit, root):
    for label, text, above in [("lower", "99.9999999999999999999999", False),
                               ("equal", "100.0000000000000000000000", False),
                               ("upper", "100.0000000000000000000001", True)]:
        folder = root / label
        cert = bundle(folder, "case", prices=change(PRICES[:-1], -1, TICKERS.index("SPY") + 1, text))
        audit.invoke(folder, f"unrounded average comparison {label}", True, "demo", END, "case", cert)
        report = folder / "reports" / "demo" / END
        data = json.loads((report / "Summary.json").read_bytes())
        check(data["market"]["spy_above_200"] is above and data["market"]["sectors_above_200"] == 5,
              "strict mean or sector error")
        check((data["market"]["status"] == "matched") is above, "threshold result")
        prices = history((folder / "fixtures" / "case" / "Prices.csv").read_bytes())
        audit.verify(report, prices, END, "invented precision")


def chronology(audit, root):
    seed = bundle(root, "seed", end=START, fields={"published_utc": TAIL + "T22:00:00Z"})
    audit.invoke(root, "late release control", True, "demo", START, "seed", seed)
    for name, time in [("back", END), ("same", TAIL)]:
        cert = bundle(root, name, parent=seed, fields={"published_utc": time + "T22:00:00Z"})
        audit.invoke(root, f"nonadvancing publication {name}", False, "demo", END, name, cert)
    edited = change(PRICES[:-1], 2, 1, PRICES[2].split(",")[1] + "0")
    edit = bundle(root, "edit", parent=seed, prices=edited, fields={"published_utc": TAIL + "T22:01:00Z"})
    audit.invoke(root, "numerically identical revised text", False, "demo", END, "edit", edit)
    cert = bundle(root, "fresh", parent=seed, fields={"published_utc": TAIL + "T22:01:00Z"})
    lock = root / "reports" / ".writing"
    lock.mkdir()
    audit.invoke(root, "incomplete previous write", False, "demo", END, "fresh", cert)
    check(lock.is_dir(), "existing lock removed")
    lock.rmdir()
    audit.invoke(root, "verified later publication", True, "demo", END, "fresh", cert)
    audit.invoke(root, "replay prior certificate after update", True, "replay", START, "seed", seed, True)
    audit.invoke(root, "replay at first session", True, "replay", FIRST, "fresh", cert, True)
    short = root / "reports" / "replay" / "demo" / cert / FIRST
    check(json.loads((short / "Summary.json").read_bytes())["session_count"] == 1, "lookahead")
    (root / "fixtures" / "fresh" / "Prices.csv").write_bytes(b"deliberate source change")
    audit.invoke(root, "source changed after acceptance", False, "replay", FIRST, "fresh", cert, True)
    (root / "reports" / "demo" / START / "Receipt.json").write_bytes(b"{}")
    audit.invoke(root, "prior receipt changed", False, "replay", START, "seed", seed, True)


def flags(audit, root):
    root.mkdir()
    for label, argv in [
        ("absent as-of", ["archive"]),
        ("duplicate as-of", ["archive", "--as-of", "2020-03-16", "--as-of=2026-07-17"]),
        ("abbreviated as-of", ["archive", "--as", "2026-07-17"]),
        ("missing certificate", ["demo", "--as-of", END, "--bundle", "example"]),
        ("unexpected option", ["archive", "--as-of", "2026-07-17", "--update"]),
    ]:
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            code = audit.run(argv, root=root)
        check(code == 2 and json.loads(stream.getvalue())["status"] == "withheld" and not saved(root), label)
        audit.tests[label] = "withheld"


def check_all():
    audit = Check()
    with tempfile.TemporaryDirectory(dir=HERE, prefix="e") as tmp:
        root = Path(tmp)
        archive_edges(audit, root)
        precision(audit, root)
        chronology(audit, root / "c")
        flags(audit, root / "f")
    return {
        "intake_sha256": digest(ENGINE.read_bytes()), "test_sha256": digest(Path(__file__).read_bytes()),
        "helper_sha256": digest((HERE / "check_intake.py").read_bytes()),
        "cases": audit.tests, "comparisons": audit.comparisons,
        "accepted": sum(v == "accepted" for v in audit.tests.values()),
        "withheld": sum(v == "withheld" for v in audit.tests.values()),
        "failed": [k for k, v in audit.tests.items() if v.startswith("FAILED")],
    }


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    result = check_all()
    if len(sys.argv) == 2:
        check(re.fullmatch(r"Boundaries[0-9]+\.json", sys.argv[1]), "receipt name")
        destination = HERE / sys.argv[1]
        encoded = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")
        if destination.exists():
            check(encoded == destination.read_bytes(), "receipt differs")
        else:
            with destination.open("xb") as f:
                f.write(encoded)
    print({k: result[k] for k in ("accepted", "withheld", "failed")})
    sys.exit(bool(result["failed"]))
