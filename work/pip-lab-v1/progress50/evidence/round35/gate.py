"""PIP-353. Read the retained research status. No caller can submit or approve a record."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
SOURCES = {
    "steps/Next.json": "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b",
    "steps/Eligibility.md": "68b2ec99ca799f6d9775de40f7e8d18b9c6c9cb64deba23bf52be495f68e5963",
    "steps/sample/Plan.md": "6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135",
    "execution/round25/Contract.md": "82d4eed3ed6520990504c8710c733083818f320e264ce1fdb0a6898922175063",
    "execution/round27/Contract.md": "1136d3183c058fdcd4233b5c5ed8699e85c0c84164ab287a5b6bbba0fd8603e0",
    "execution/round27/handoff.py": "586b7e4a6d32faf816d0707fa60443280883290ce8a246d18feb2557641437f9",
    "execution/round27/quote_guard/rule.py": "098fe4d5c3b2fc38ba699b6cf4aeade4f4ddbc9303333cb20d4108f442a4b644",
}
_PRIOR = run_path(str(ROOT / "progress_bars/prior.py"))
_CONTROLS = run_path(str(ROOT / "controls/dependencies.py"))
_UNIQUE = run_path(str(ROOT / "outliers/duplicates.py"))["unique"]
_MATCH = run_path(str(ROOT / "status/identity.py"))["matched"]
_FRESH = run_path(str(ROOT / "calculator/window.py"))["check"]
_LINK = run_path(str(ROOT / "fees/cost_link.py"))["linked"]
_MARKET = _PRIOR["_load"]("evidence/round29/status/identity.py").market
_BALLOT = _PRIOR["_load"]("evidence/round29/fees/votes.py").passes
_AGE = _PRIOR["_load"]("evidence/round29/calculator/freshness.py").fresh

_GROUPS = (
    ("reviewed_market", "identity", "first_in_order", "within_90s",
     "migration", "rug_guard", "macro_chief", "no_veto"),
    ("same_scan", "unique_refs", "exact_500000", "minimum_lot", "supported_routes",
     "quote_times", "independent_pair_review"),
    ("independent_cost_review", "complete_expenses", "cap_620000",
     "recovery_95", "recorded_net_sale"),
)


def required(step):
    """Cumulative prerequisites for a research transition, independent of diagnostic access."""
    if type(step) is not int or not 2 <= step <= 4:
        raise ValueError("Expected a transition to 2, 3 or 4")
    return sum(_GROUPS[:step-1], ())


def blocked_by(missing):
    """Show which transitions lose support if a particular retained proof is absent."""
    if type(missing) is not str or missing not in required(4):
        raise ValueError("Unknown prerequisite")
    return tuple(step for step in (2, 3, 4) if missing in required(step))


def join_issues(attempts):
    """Reject cross-record conflicts. An empty result does not authenticate any evidence.

    Input represents normalized, anonymized summaries only. The upstream readers must
    independently establish source, voters, program support and cost adjudication.
    This function cannot change the retained grade.
    """
    if not _UNIQUE(attempts):
        return ("duplicate_or_spliced",)
    if not attempts:
        return ("no_attempt",)
    errors = []
    for i, block in enumerate(attempts):
        market, pair, cost, review = (block[k] for k in ("market","pair","cost","review_ms"))
        if not _MARKET(market):
            errors.append(f"{i}.market")
        try:
            if not _BALLOT(market):
                errors.append(f"{i}.veto_or_votes")
        except ValueError:
            errors.append(f"{i}.invalid_ballot")
        if not _AGE(market, market["at_ms"]) or not _AGE(market, review):
            errors.append(f"{i}.market_expired")
        # Keep diagnostics available even if an earlier ballot has blocked credit.
        if pair is None:
            errors.append(f"{i}.missing_pair")
            continue
        if not _MATCH(market, pair):
            errors.append(f"{i}.identity_or_lot")
        if not _FRESH(market, pair, review):
            errors.append(f"{i}.clock")
        # An explicitly absent expiry is different from an omitted observation.
        for side in ("buy","sale"):
            key = side + "_expires_ms"
            end = pair.get(key)
            if key not in pair or (end is not None and not
                   (type(end) is int and review < end < 2**53)):
                errors.append(f"{i}.{side}_expiry")
        if cost is None:
            errors.append(f"{i}.missing_cost")
        elif not _LINK(pair, cost, review):
            errors.append(f"{i}.cost_link")
    return tuple(errors)


def withheld():
    """First unresolved prerequisite at each level in this pinned edition.

    Independent quote-only and final cost decisions are different records.
    Only the prior retained gate may establish discovery. No quote-only release
    was supplied, and the verified operator pair register is empty.
    """
    retained = status()
    missing = []
    if retained["accepted_index"] is None:
        missing.append("reviewed_market")
    if not retained["price_pair"]:
        missing.append("independent_pair_review")
    if not (retained["costs_verified"] and retained["accepted_pairs"]):
        missing.append("independent_cost_review")
    return {str(step): [k for k in missing if step in blocked_by(k)] for step in (2,3,4)}


def diagnosis():
    """Describe the archived negative controls apart from real sample counts."""
    graph = _CONTROLS["verify"]()
    checks = json.loads(_PRIOR["_read"]("evidence/round28/Checks.json"))
    if checks["synthetic"] is not True or checks["accepted_pairs"] != 0:
        raise ValueError("Diagnostic coverage changed")
    return dict(can_inspect_before_macro=graph["order"].index("inspect_prices")
                < graph["order"].index("macro_yes"),
                reference_vote_blocks=checks["reason_counts"]["reference_vote_block"],
                scope="Prior negative control tests only, separate from observed markets.",
                measurement_earns_credit=False,
                cycle_if_blocked=graph["cycle_if_macro_required_before_pricing"])


def status():
    """Frozen retained evidence only. A changed evidence register needs a new independent review."""
    for path, digest in SOURCES.items():
        if sha256((LAB / path).read_bytes()).hexdigest() != digest:
            raise ValueError("Changed eligibility source " + path)
    current = _PRIOR["proof"]()
    if current["accepted_index"] is not None or current["accepted_pairs"]:
        raise ValueError("New reviewed material requires its own pinned evaluation")
    current.update(
        remaining=["A fresh first qualifying market with both risk approvals.",
                   "A reviewed 50-cent purchase and supported sale of its exact minimum.",
                   "Independent costs and net sale for that same observation."],
        funded_trial_ready=False, price_pair=False, costs_verified=False,
        synthetic=False,
    )
    return current
