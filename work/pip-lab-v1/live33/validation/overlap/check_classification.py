"""Synthetic status provenance checks for PIP-467. No scanner or provider calls."""
from pathlib import Path
import runpy
from types import SimpleNamespace


# A candidate check starts at the enrichment boundary. Each tuple records
# scenario, final display literal, whether enrichment is known, final coverage.
# None means the final label cannot establish a request by itself.
CASES = (
    ("safety", "Quote skipped after a failed safety check", False, False),
    ("sale", "Quote skipped · no verified recent independent sale", False, False),
    ("account", "Quote skipped · account is unavailable or full", False, False),
    ("chart", "Quote deferred · required Sniper chart check failed", False, False),
    ("signals", "Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass", False, False),
    ("votes", "Quote deferred · at least three independent checks cannot pass", False, False),
    ("entry_impact", "Impact 1.25% exceeds the 1% cap on entry · exit quote skipped", True, False),
    ("preview_impact", "Jupiter estimate · Impact 1.25% exceeds the 1% cap on entry · exit quote skipped", True, False),
    ("before_leg", "unsupported venue or quote asset", True, False),
    ("before_fetch", "entry on cooldown", True, False),
    ("bad_size", "invalid screening amount", True, False),
    ("changed_after_check", "Quoted size changed", True, False),
    ("size_label_only", "Quoted size changed", None, False),
    ("missing", "Missing full entry and exit quotes", None, False),
    ("ambiguous_exception", "Indicative route unavailable", None, False),
    ("complete", "Two-way quote checked", True, True),
)


def verify():
    base = runpy.run_path(str(Path(__file__).resolve().parents[1] / "matrix.py"))
    problem = base["reader"]()["quote_problem"]
    now = base["NOW"]
    plan = SimpleNamespace(amount=0.50)
    skipped, failed, covered, unknown = [], [], [], []
    wrong_by_substring = []
    for name, status, requested, complete in CASES:
        if name in ("changed_after_check", "complete"):
            token = SimpleNamespace(quote_full=True, quote_status="verified",
                                    mint="sample", pair="pool", quote_pool="pool",
                                    quote_mint_in_scope="sample", quote_at=now-5,
                                    exit_quote_at=now-1, entry_quote_raw=500_000,
                                    tokens_quote_raw=100, return_quote_raw=499_000,
                                    impact_pct=.2, quote_usdc_price=None)
            if problem(token, plan, now):
                raise AssertionError("Initial synthetic pair must pass")
            final_plan = SimpleNamespace(amount=0.51) if name == "changed_after_check" else plan
        else:
            token = SimpleNamespace(quote_full=False, quote_status="" if name == "missing" else status)
            final_plan = plan
        reason = problem(token, final_plan, now)
        if (reason or "Two-way quote checked") != status or (not reason) is not complete:
            raise AssertionError(name)
        if requested is None:
            unknown.append(name)
            continue
        skip = status.startswith(("Quote skipped ", "Quote deferred "))
        if skip == requested:
            raise AssertionError((name, "prefix"))
        (skipped if skip else covered if complete else failed).append(name)
        if any(word in status.lower() for word in ("skipped", "deferred")) != skip:
            wrong_by_substring.append(name)
    groups = tuple(map(len, (skipped, failed, covered, unknown)))
    if groups != (6, 6, 1, 3) or wrong_by_substring != ["entry_impact", "preview_impact"]:
        raise AssertionError((groups, wrong_by_substring))
    return dict(skipped=skipped, failed=failed, complete=covered, unknown=unknown,
                substring_errors=wrong_by_substring)


if __name__ == "__main__":
    print(verify())
