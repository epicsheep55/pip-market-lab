"""PIP-445 handoff. Verify display denominators using only published summaries."""
import csv
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
CASES = "ideas/round61/Durations.csv"
ONE = "ideas/round47/Review.md"
TWO = "ideas/round61/Review.md"
THREE = "evidence/round61/Review.md"
RECEIPT = "ops/Seventeenth.json"
SCORE = "evidence/round57/Summary.json"
SOURCES = {
    CASES: "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc",
    ONE: "e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
    TWO: "12863e46b37d6a9ca748ab3b6522f5d0b4c38f5b656d88c7853e030bfaad0b85",
    THREE: "2ea666ddc919ad1b1d7ae04cad8c9a243e22170f736a94e03b53291f6e416079",
    RECEIPT: "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a",
    SCORE: "41a9f0ad8ebece816b1bcc7f8d3590fc1a2ee4577e0c635fca81a4f7919cd68b",
}


def proof():
    checks = 0

    def check(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    docs = {}
    for name, digest in SOURCES.items():
        data = (ROOT / name).read_bytes()
        check(sha256(data).hexdigest() == digest, name)
        docs[name] = data.decode("utf-8")
    receipt, score = json.loads(docs[RECEIPT]), json.loads(docs[SCORE])
    for name in (CASES, TWO, THREE):
        check(receipt["inputs"][name] == SOURCES[name], "Seventeenth review mismatch")

    rows = list(csv.DictReader(docs[CASES].splitlines()))
    studies = {"24": "PIP-388", "48": "PIP-433", "72": "PIP-426"}
    windows = ("full", "restart")
    identities = [(r["window"], r["hours"], r["feed"], r["micro"]) for r in rows]
    grid = set(product(windows, studies, ("kucoin", "binance"), ("0", "200")))
    check(len(rows) == len(grid) and set(identities) == grid, "Missing or duplicated comparison")
    for r in rows:
        check(r["strategy"] == studies[r["hours"]], "Duration label")
        cash = Decimal(r["cash"])
        passed = cash > max(Decimal(8), Decimal(r["daily"]), Decimal(r["passive"]))
        if r["window"] == "full":
            passed = (passed and int(r["sales"]) >= 100 and
                      min(Decimal(r["no_best"]), Decimal(r["no_asset"])) > 8)
        check(r["passed"] == str(int(passed)), "Published account flag")

    counts = {}
    for w in windows:
        group = [r for r in rows if r["window"] == w]
        counts[w] = dict(cases=len(group), above_8=sum(Decimal(r["cash"]) > 8 for r in group),
                         passed=sum(int(r["passed"]) for r in group))
    check(counts["full"] == dict(cases=12, above_8=12, passed=0), "Full denominators")
    check(counts["restart"] == dict(cases=12, above_8=8, passed=8), "Restart denominators")
    check(receipt["all_full_pass"] == counts["full"]["passed"] and
          receipt["strategy_accepted"] is False, "No duration qualifies")

    overlaps = {}
    for hours, key, source, statement in (
        ("24", "24h_purchases", ONE, "Every one of the 96 restart purchases repeats"),
        ("48", "48h_sales", TWO, "All 78 recorded 48-hour restart sales repeat"),
        ("72", "72h_sales", THREE, "Every one of its 60 sales already appeared"),
    ):
        matches = [r for r in rows if r["hours"] == hours]
        check(sum(int(r["sales"]) for r in matches) == receipt["simulated_sales"][hours],
              "Historical sales reconciliation")
        check(statement in docs[source], "Missing overlap evidence")
        overlaps[key] = sum(int(r["sales"]) for r in matches if r["window"] == "restart")
    check(overlaps == {"24h_purchases": 96, "48h_sales": 78, "72h_sales": 60}
          and receipt["repeated_three_day_sales"] == 60, "Restart overlap")
    check(score["steps"] == [[1, 4], [0, 1], [0, 1], [0, 100], [0, 4], None],
          "Six score boxes")
    check(score["progress_pct"] == [25, 0, 0, 0, 0, None], "Only the first box shows 25%")
    check(receipt["step_credit"] == score["credit_added"] == receipt["verified_trades"]
          == score["verified_trades"] == 0, "No fresh credit")
    check(receipt["live_authority"] is score["live_authority"] is False, "No authority")

    return {
        "decision": "Keep PIP-445 historical and read-only. Show each start separately and leave all six scores unchanged.",
        "disproof": "All 12 full cases ended above $8 and zero passed. Eight of 12 overlapping restarts passed their own checks. No duration qualified.",
        "next_test": "Check the display under each filter. Show its actual case count, preserve the overlap warning and keep the six scores fixed.",
        "checks": checks,
        "claims": {
            **counts, "restart_repeats": overlaps, "steps": score["steps"],
            "step_percent": score["progress_pct"], "verified_trades": 0,
            "step_credit": 0, "live_authority": False,
            "labels": "Three holding times, two feeds and two fee settings give 12 cases per start. The 48-hour test was exploratory.",
            "limits": "No pooled or sales-weighted rate, votes, independent trials or 24 strategies. "
                      "Show historical ending cash per account. The 25% measures one market check out of four. "
                      "It gives no probability or progress toward earning money from $8. The owner decision has no percentage.",
        },
    }
