"""PIP-460. Interpret selected published PIP-467 labels, not the health implementation."""
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
AFTER = "live33/validation/After.json"
SOURCES = {AFTER: "faaa123ab1354b68569a7e80e37f7e072a4a3982da893ba1bc38b5af84f755ae"}


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    raw = (ROOT / AFTER).read_bytes()
    require(sha256(raw).hexdigest() == SOURCES[AFTER], "changed staged receipt")
    report = json.loads(raw)
    require(report["inputs"] == "synthetic only" and report["fresh_sales"] == 0, "scope")
    rows = {row["case"]: row for row in report["cases"]}
    require(len(rows) == len(report["cases"]), "ambiguous case names")
    state = "jupiter_quote_state"
    fields = (state, "recent_market_batch", "healthy", "jupiter_recent_quotes",
              "jupiter_recent_prices")

    def shown(name):
        return tuple(rows[name][key] for key in fields)

    # Compare published observations, never the expected verdicts or health code.
    require(rows["no_candidates"][state] == "no_candidates"
            and rows["no_check_needed"][state] == "skipped", "population versus demand")
    require(rows["no_check_needed"]["jupiter_recent_quotes"] is False,
            "no demand cannot supply a quote")
    require(shown("local_invalid_amount") == shown("rejected") == shown("second_leg_timeout")
            and rows["rejected"][state] == "failed", "failed does not establish dispatch")
    require(rows["risk_outage_no_quote"][state] ==
            rows["legacy_label_cannot_replace_skip"][state] == "safety_skipped"
            and shown("risk_outage_no_quote") != shown("legacy_label_cannot_replace_skip"),
            "safety skip is not a unique outage diagnosis")
    pending = sorted(name for name, row in rows.items() if row[state] == "pending")
    require(pending == ["paper", "wrong_run"], "scope of pending examples")
    require(rows["old_status"][state] == "stale" and
            rows["expired_before_publication"][state] == rows["expired_at_report"][state] == "expired",
            "stale report versus expired quote")
    require(rows["age_sixty"][state] == "recent" and
            rows["age_sixty_and_fraction"][state] == "expired", "reported age contrast")
    require(shown("reference_quote") == shown("veto_despite_coverage")
            and rows["reference_quote"][state] == "recent", "recent does not clear a veto")
    outage = rows["risk_outage_with_coverage"]
    require(outage[state] == "recent" and outage["jupiter_recent_quotes"] is True
            and outage["recent_market_batch"] is outage["healthy"] is False,
            "coverage does not establish risk availability")
    return {
        "checks": checks,
        "decision": "Keep demand, request outcome, quote expiry and safety evidence separate. No candidate acceptance follows from the published flags.",
        "disproof": "A reference quote and a veto show identical public fields. A separate risk outage still shows recent quotes.",
        "claims": {
            "no_candidates": "The empty-population example has its own label. The no-check-needed example instead shows skipped.",
            "skipped": "The named no-demand case supplies no quote. The label alone does not establish why another check was skipped.",
            "failed": "Local amount failure, rejection and second-leg timeout look identical. Dispatch is unresolved.",
            "safety_skipped": "The same safety label appears with different market flags. It cannot identify a particular outage.",
            "pending": "Only paper and wrong_run are demonstrated. A missing report is a separate hypothetical, not observed here.",
            "expired": "Expiry at report or before publication differs from stale report status. The age examples change just beyond sixty seconds.",
            "recent": "An independently reviewed candidate, both linked receipts and fresh risk evidence are still required.",
        },
        "next_test": "For a missing report, retain unknown demand until there is separate evidence of the candidate and the disposition of its request.",
        "limits": "Historical synthetic output only. No health logic, present availability, actual dispatch, market approval or sale is verified.",
    }
