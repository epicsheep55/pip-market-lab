"""Calendar and qualification boundaries for PIP-439 and PIP-443."""

import csv
import hashlib
import io
import itertools
import json
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
SOURCES = {
    "ops/Seventeenth.md": "cc632020e22d5f3ea8944052bc80b613de329753e6f2178e3aedefff349f5e0d",
    "ops/Seventeenth.json": "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a",
    "ideas/round61/Review.md": "12863e46b37d6a9ca748ab3b6522f5d0b4c38f5b656d88c7853e030bfaad0b85",
    "ideas/round61/Durations.csv": "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc",
    "evidence/round61/Review.md": "2ea666ddc919ad1b1d7ae04cad8c9a243e22170f736a94e03b53291f6e416079",
}


def proof():
    checks = 0

    def check(ok, message):
        nonlocal checks
        if not ok:
            raise ValueError(message)
        checks += 1

    docs = {}
    for name, digest in SOURCES.items():
        path = ROOT / name
        check(path.resolve() == path and path.is_file(), name)
        raw = path.read_bytes()
        check(hashlib.sha256(raw).hexdigest() == digest, name)
        docs[name] = raw.decode("utf-8-sig")
    record = json.loads(docs["ops/Seventeenth.json"])
    for name, digest in SOURCES.items():
        if name.startswith(("ideas/", "evidence/")):
            check(record["inputs"][name] == digest, "Unbound summary " + name)

    review = docs["ops/Seventeenth.md"]
    check("The long histories start on August 1, 2025. Restarts begin August 1, 2026. "
          "Both end before December 1, 2026 UTC." in review, "UTC windows")
    check("The 487-day histories begin August 1, 2025. The 122-day restarts reset "
          "cash and position August 1, 2026." in docs["ideas/round61/Review.md"],
          "Restart definition")
    full, restart, end = date(2025, 8, 1), date(2026, 8, 1), date(2026, 12, 1)
    days = [(end - first).days for first in (full, restart)]
    check(days == [487, 122] and full < restart < end, "Shared tail")
    month = lambda d: d.year * 12 + d.month - 1
    a, b = (set(range(month(first), month(end))) for first in (full, restart))
    check((len(a), len(b), len(a & b), len(a | b)) == (16, 4, 4, 16),
          "Repeated UTC months")

    rows = list(csv.DictReader(io.StringIO(docs["ideas/round61/Durations.csv"])))
    cases = {(r["window"], r["feed"], r["micro"], r["hours"]): r for r in rows}
    holds = {"24": "PIP-388", "48": "PIP-433", "72": "PIP-426"}
    feeds, fees = ("kucoin", "binance"), ("0", "200")
    expected = set(itertools.product(("full", "restart"), feeds, fees, holds))
    check(len(rows) == len(expected) and set(cases) == expected, "Case coverage")
    check(all(r["strategy"] == holds[r["hours"]] for r in rows), "Hold labels")
    check(all(r["passed"] == "0" for r in rows if r["window"] == "full")
          and record["all_full_pass"] == 0, "Full qualification flags")
    check("Three days missed the minimum of 100 sales in each long simulation." in review,
          "Minimum closes")
    check("Every one of its 60 sales already appeared in the corresponding longer run"
          in docs["evidence/round61/Review.md"], "Repeated restart sales")
    repeated = 0
    for feed, fee in itertools.product(feeds, fees):
        n, m = (int(cases[w, feed, fee, "72"]["sales"]) for w in ("full", "restart"))
        check(n == {"kucoin": 91, "binance": 89}[feed] and n < 100 and n + m == 105,
              "False pooled count")
        repeated += m
    check(repeated == record["repeated_three_day_sales"] == 60, "Duplicate sales total")
    check(record["verified_trades"] == record["step_credit"] == 0
          and record["strategy_accepted"] is False, "Historical evidence only")

    return {
        "decision": "439 tests dependence on the best seven-day exit span. 443 measures "
                    "uncertainty using aligned UTC months across holds. Both can proceed "
                    "in parallel from the same frozen cases. Neither adds unseen months.",
        "disproof": "Adding repeated 72-hour restarts gives a false 105 closes per case. "
                    "KuCoin stays at 91 and Binance at 89 at either cost. Neither diagnostic "
                    "can waive the 100-close minimum or overturn the original failed gates.",
        "next_test": "Match both analyses to the same fixed cases, costs and calendar. "
                     "Preserve controls, concentration checks and restart failures. Require "
                     "444 to establish a separate unseen interval before replication.",
        "checks": checks,
        "claims": {
            "full_start_utc": full.isoformat(), "restart_start_utc": restart.isoformat(),
            "end_exclusive_utc": end.isoformat(), "full_days": days[0],
            "restart_days": days[1], "shared_days": days[1],
            "full_months": len(a), "restart_months": len(b), "shared_months": len(a & b),
            "unique_months": len(a | b), "new_months": len(b - a),
            "historical_cases": len(cases), "full_cases_passing": record["all_full_pass"],
            "repeated_72h_sales": repeated, "verified_forward_trades": record["verified_trades"],
        },
    }
