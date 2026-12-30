"""PIP-460. Test distinct clocks using only the synthetic summary and fixed conditions."""
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SUMMARY = "live33/opportunity/next/months/Proof.md"
CONDITIONS = "live33/evidence50/controls/dependencies.py"
SOURCES = {
    SUMMARY: "0234a96465f36eb4dbe18b74ffbdf19c0cba448d8cae35f5fc60a25bc7c0ec97",
    CONDITIONS: "3c3e14616d67960bba8cf1121c794963f0c45b1f66117303ed2dd5f2b43071f7",
}


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def read(name):
        raw = (ROOT / name).read_bytes()
        require(sha256(raw).hexdigest() == SOURCES[name], name)
        return raw.decode("utf-8")

    summary = read(SUMMARY)
    conditions = read(CONDITIONS)  # Never execute the prior module or load its inputs.
    require("Market and migration ages 0–90 s at scan and review." in conditions,
            "market clock")
    for statement in (
        "USD mark status in the operator’s baseline cannot establish how many DEX markets were discovered.",
        "| Three ConnectTimeout errors | 5 | 3 | 0 | 3 | 5 |",
        "| Snapshot age 120 seconds | 5 | 3 | 3 | 3 | 5 |",
        "| Snapshot age 121 seconds | 0 | 0 | 0 | 0 | 0 |",
        "| Snapshot age 119 seconds plus two seconds in inspection | 5 | 3 | 0 | 0 | 5 |",
        "can survive a missing watched price through a 100-second gap. It does not supply a missing mark.",
        "A new pool starts a fresh close series.",
        "A 101-second gap restarted the series.",
        "inclusive 120-second age limit. It retains its timestamp and adds no close.",
        "No public requests, route calls, wallet operations or approvals were tested.",
    ):
        require(statement in summary, statement)

    # Illustrative ages in seconds. These assignments are not observations.
    # Passing an age test alone says nothing about other admission conditions.
    def market_ages(scan_market, scan_migration, review_market, review_migration):
        return all(type(t) is int and 0 <= t <= 90
                   for t in (scan_market, scan_migration, review_market, review_migration))

    require(market_ages(88, 88, 90, 90), "inclusive 90")
    require(not market_ages(89, 88, 91, 90), "market expired by review")
    require(not market_ages(88, 89, 90, 91), "migration expired by review")
    require(not market_ages(10, None, 11, None), "missing migration time")
    require(not market_ages(-1, 20, 1, 22), "future market at scan")
    # Even a fixed admissible DEX age leaves opposite market-age outcomes possible.
    for age in (1, 120):
        require(0 <= age <= 120 and market_ages(20, 21, 21, 22)
                and not market_ages(20, 90, 21, 91), "independent source clocks")
    require(119 <= 120 < 119 + 2, "snapshot time precedes final inspection")
    return {
        "checks": checks,
        "decision": "A USD mark, DEX price or stored history cannot establish fresh market and migration evidence.",
        "disproof": "At 119 seconds plus two in inspection, five snapshots and five histories remained with zero final marks or reports. A separate timeout example retained three marks without risk reports.",
        "clocks": "DEX snapshot age may reach 120 seconds. Market and migration must each be 0–90 seconds old at both scan and review. A reread cannot renew the original time.",
        "continuity": "A matching history may survive a missing price across a 100-second gap. A 101-second gap or new pool restarts the series. No history fills a missing mark.",
        "next_test": "For any candidate, retain the separate original source times and verify both ages again at independent review.",
        "limits": "The age counterexamples are fictional. The summary does not supply candidate market or migration times, approvals, or live provider evidence.",
    }
