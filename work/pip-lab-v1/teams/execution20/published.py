"""Read released aggregate reports only. No raw inputs or execution code."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[2]
SOURCES = (
    "teams/beebots/Cases-2.md", "teams/beebots/Evidence.md",
    "teams/vibe_trading/README.md", "teams/decision_time/README.md",
    "teams/decision_time/Coverage.json", "price_limits/Plan.md",
    "notice/Discovery.md", "notice/Period-0.json",
    "sale_readings/Plan.md", "sale_readings/Total-5.json",
    "direct_hour/Timing.md", "direct_hour/Plan.md", "direct_hour/Summary-05.json",
)


def screen():
    data = {name: (LAB / name).read_bytes() for name in SOURCES}
    votes = json.loads(data["teams/decision_time/Coverage.json"])["visits"]
    notices = json.loads(data["notice/Period-0.json"])["counts"]
    sale = json.loads(data["sale_readings/Total-5.json"])
    routes = json.loads(data["direct_hour/Summary-05.json"])["per_start"]
    timing = votes["receipt_timing"]
    follow = votes["prospective"]
    if (timing["qualifying"] != follow["ten"] or timing["on_time"] is not None
            or timing["late"] is not None or timing["outcome"] != "unverifiable"):
        raise ValueError("Review the vote timing claim")
    if any(count != notices["first"][key] + notices["repeat"][key]
           for key, count in notices["all"].items()):
        raise ValueError("Notice groups do not sum to recorded totals")
    seller = {}
    for cohort in ("early", "fresh"):
        rows = sale[cohort]["all"]
        if sum(rows["fields"].values()) != rows["skipped"]:
            raise ValueError("Seller-field exclusions changed")
        seller[cohort] = dict(reviews=rows["n"], skipped_purchase_quotes=rows["skipped"],
                              retained_seller_fields=rows["fields"])
    if len({(r["block"], r["asset"]) for r in routes}) != len(routes):
        raise ValueError("Repeated route start")
    if any(r["cells"] for r in routes):
        raise ValueError("Revisit coverage if a path has new evidence")
    by_group = {
        label: dict(Counter(r["code"] for r in routes if (r["asset"] == "WSOL") == control))
        for label, control in (("market", False), ("control", True))
    }
    return {
        "scope": "Separate prior public samples. Never combined, priced or submitted.",
        "sha256_from_lab_root": {name: sha256(blob).hexdigest() for name, blob in data.items()},
        "vote_follow_up": dict(reviews=follow["rows"], ten_yes=follow["ten"],
                               approvals=follow["approved"], **timing),
        "first_notice_period": notices,
        "five_seller_periods": seller,
        "five_route_blocks": by_group,
        "observation_level_join": None,
        "paid_proceeds_verified_by_these_summaries": None,
    }
