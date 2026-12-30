"""PIP-460. Static prerequisites only. No observations or enrollment interface."""
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "progress50/evidence/round25/Review.md": "6e51a1ebd4542b5c24405e94826435d2a139e5bbdba93c0cdddab994ed1c2db9",
    "progress50/evidence/round35/Review.md": "cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4",
    "progress50/evidence/round59/Review.md": "43374ca59eb46b31a8c56d58e9bbcf05fb6ebc55fc6a1b9015b765095d8518e1",
    "progress50/execution/round27/Contract.md": "1136d3183c058fdcd4233b5c5ed8699e85c0c84164ab287a5b6bbba0fd8603e0",
    "progress50/steps/Next.json": "302c3d4f1ce44e1352b5855a42d3f7cd3f9381037a443f78922e3a350e51a00b",
}

# Evidence dependencies, not request scheduling. Macro may need diagnostic
# prices. It must never need the checklist credit for those same prices.
REQUIRES = {
    "accepted_scan": ("fresh_original_sources", "ordered_first_match", "verified_pumpswap_identity",
                      "market_migration_fresh_at_scan_and_review", "migration_yes", "rug_yes",
                      "macro_yes", "no_veto", "independent_original_review"),
    "reviewed_pair": ("same_scan_and_profile", "buy_500000", "sell_exact_positive_minimum_lot",
                      "supported_routes_and_impact", "unique_ordered_receipts", "both_fresh_unexpired",
                      "positive_sale_minimum", "independent_pair_review"),
    "pair_credit": ("accepted_scan", "reviewed_pair"),
    "cost_review": ("reviewed_pair", "independent_bound_costs", "debit_with_rent_ok", "recovery_ok"),
    "cost_credit": ("pair_credit", "cost_review"),
    "paper_entry": ("cost_credit", "qualified_frozen_rule", "new_signal_and_fresh_approvals",
                    "funded_profile_size_and_pair", "entry_stop_checks", "documented_debit"),
    "verified_close": ("paper_entry", "rule_exit_or_first_stop", "separate_same_lot_exit_print",
                       "net_proceeds_and_cash_reconciled", "unique_independent_close_review"),
}


def _cycle(graph, step, prior):
    changed = {**graph, step: (*graph.get(step, ()), prior)}
    try:
        tuple(TopologicalSorter(changed).static_order())
    except CycleError as exc:
        return exc.args[1]
    raise ValueError("expected cycle absent")


def proof():
    checks = 0

    def check(ok, name):
        nonlocal checks
        if not ok:
            raise ValueError(name)
        checks += 1

    for path, digest in SOURCES.items():
        check(sha256((ROOT / path).read_bytes()).hexdigest() == digest, path)

    order = tuple(TopologicalSorter(REQUIRES).static_order())
    needs = {}
    for step in order:
        needs[step] = (set().union(*(needs[p] for p in REQUIRES[step]))
                       if step in REQUIRES else {step})
    diagnostic = {**REQUIRES, "macro_yes": ("diagnostic_prices",)}
    tuple(TopologicalSorter(diagnostic).static_order())
    cycles = [_cycle(diagnostic, "diagnostic_prices", "accepted_scan"),
              _cycle(diagnostic, "reviewed_pair", "cost_review")]
    check("macro_yes" in cycles[0], "premature approval")
    check("cost_review" in cycles[1], "premature cost decision")
    check(not needs["reviewed_pair"] & needs["accepted_scan"], "separate inspections")
    check(needs["accepted_scan"] < needs["pair_credit"] < needs["cost_credit"]
          < needs["paper_entry"] < needs["verified_close"], "ordered credit")

    # Every synthetic case grants all other prerequisites and adds a plausible
    # substitute. A substitute cannot stand for missing original evidence.
    bridges = {
        "probe_only": ("fresh_original_sources", "accepted_scan"),
        "later_match": ("ordered_first_match", "accepted_scan"),
        "fresh_scan_stale_review": ("market_migration_fresh_at_scan_and_review", "accepted_scan"),
        "preliminary_only": ("macro_yes", "accepted_scan"),
        "no_quote_needed": ("unique_ordered_receipts", "pair_credit"),
        "required_but_skipped": ("unique_ordered_receipts", "pair_credit"),
        "attempt_failed": ("unique_ordered_receipts", "pair_credit"),
        "one_leg_expired": ("both_fresh_unexpired", "pair_credit"),
        "other_size": ("buy_500000", "pair_credit"),
        "different_lot": ("sell_exact_positive_minimum_lot", "pair_credit"),
        "estimated_fees": ("independent_bound_costs", "cost_credit"),
        "watch_size_only": ("funded_profile_size_and_pair", "paper_entry"),
        "old_ballots": ("new_signal_and_fresh_approvals", "paper_entry"),
        "instant_reverse": ("separate_same_lot_exit_print", "verified_close"),
        "later_price": ("rule_exit_or_first_stop", "verified_close"),
        "repeated_close": ("unique_independent_close_review", "verified_close"),
    }
    for substitute, (missing, blocked) in bridges.items():
        given = (needs["verified_close"] - {missing}) | {substitute}
        check(not needs[blocked] <= given, substitute)
        check(not needs["verified_close"] <= given, substitute + " closure")
    check(needs["paper_entry"] <= needs["verified_close"] - {"separate_same_lot_exit_print"},
          "missing sale does not erase entry")

    return {
        "checks": checks,
        "decision": "Keep diagnostics separate from ordered credit. No synthetic record moves a counter.",
        "requires": {k: list(v) for k, v in REQUIRES.items()},
        "false_bridges": {k: list(v) for k, v in bridges.items()},
        "cycles_if_reversed": cycles,
        "thresholds": {
            "scan": "Market and migration ages 0–90 s at scan and review. Preserve earlier rejects.",
            "pair": "74 bps, impact magnitude at most 1%, requests at most 12 s apart. Sale request follows buy receipt or coincides. Both legs 0–60 s old at review, strictly before any explicit expiry.",
            "cost": "Count charges once. Debit including reserve at most 62¢. Recover at least 47.5¢ after fees before rent. Assume no refund.",
            "entry": "Recheck signal, profile, cash, commitments, tier, exact size, 10 of 12, both risks and no veto. Reprice changed size.",
        },
        "missing": {
            "no_quote_needed": "A documented absence of demand proves neither success nor failure.",
            "required_but_skipped": "No request evidence. Keep the skip cause separate from provider failure.",
            "attempt_failed": "A required request failed. No usable receipt.",
            "missing_entry": "Record a miss before purchase. No invented debit.",
            "missing_exit": "Keep the existing debit open. No replacement, later backfill or close credit.",
        },
        "disproof": "An immediate reversal cannot stand for a rule-timed exit. A complete, independently checked loss counts once.",
        "next_test": "Challenge the shared evidence matrix with a required but skipped quote, a documented no-demand scan and a missing rule-timed sale.",
        "fresh_sales_added": 0,
    }
