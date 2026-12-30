"""Offline time arithmetic with the scanner's actual fresh predicate. No sleeps or I/O clients."""
import ast
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent


def _freshness():
    root = HERE.parents[4] / "outputs/crypto_consensus"
    model = ast.parse((root / "core/models.py").read_text(encoding="utf-8-sig"))
    limit = next(ast.literal_eval(node.value) for node in model.body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id == "MAX_AGE")
    common = ast.parse((root / "agents/common.py").read_text(encoding="utf-8-sig"))
    functions = [node for node in common.body if isinstance(node, ast.FunctionDef)
                 and node.name in ("fresh", "number")]
    assert {node.name for node in functions} == {"fresh", "number"} and limit == 120
    env = {}
    exec(compile(ast.Module(body=functions, type_ignores=[]), "<freshness>", "exec"), env)
    return env["fresh"], limit


def run():
    fresh, limit = _freshness()
    gate = run_path(str(HERE.parent / "recovery.py"))["Gate"]
    base = 1_800_000_000
    first, sibling, second = 4., 4.75, .125
    enrichment, screen = 8.5, 13.5
    assert first < sibling < sibling + second < 5 and enrichment < 9 and screen < 14

    def allowed(age, elapsed):
        return fresh(base - age, base + elapsed, limit)

    def host_budget(when, scan_left=35):
        cohort = gate().begin([0, 1], 0., scan_left)
        cohort.record(0, "ConnectTimeout")
        cohort.record(1, "OK")
        budget = cohort.claim(0, when, 0.)
        cohort.finish()
        return budget

    def gathered(sibling_work):
        # Branches run concurrently. A sibling can hide or inherit the extra delay.
        other = sibling + sibling_work
        return [max(other, ready + enrichment) for ready in (first, sibling, sibling + second)]

    finish = gathered(.125)
    assert finish == [12.5, 13.25, 13.375]
    crossed = [allowed(107.25, elapsed) for elapsed in finish]
    assert crossed == [True, False, False]
    # A different unchanged candidate is filtered at the same shared completion time.
    assert allowed(107, sibling + .125)
    other = [allowed(107, elapsed) for elapsed in finish]
    assert other == [True, False, False]
    masked = gathered(8.875)
    assert masked == [13.625] * 3
    assert allowed(106, 14) and not allowed(106.125, 14)
    assert allowed(92, 28) and not allowed(92.125, 28)
    assert all(allowed(93.75, elapsed) for elapsed in finish)
    after_screen = [allowed(93.75, elapsed + screen) for elapsed in finish]
    assert after_screen == [True, False, False]
    # Monotonic host budget alone cannot prove freshness of any wall-time quote.
    assert host_budget(sibling) == .25 and host_budget(5) == 0
    assert host_budget(sibling, 4.875) == .125 and host_budget(sibling, 4.75) == 0
    assert allowed(115.5, first) and not allowed(115.5, sibling)
    assert allowed(115.25, sibling) and not allowed(115.25, sibling + second)
    assert not fresh(None, base, limit) and not fresh(base + .125, base, limit)
    assert allowed(115.125, sibling + second)
    return dict(max_age=limit, host_remaining_at_claim=host_budget(sibling),
                target_age_at_claim_if_already_expired=115.5 + sibling,
                target_age_at_claim_if_exactly_on_edge=115.25 + sibling,
                stages=["original", "wait_only", "wait_and_second"],
                gather_seconds=finish, gather_with_slow_sibling=masked,
                first_candidate_fresh=crossed, other_candidate_fresh=other,
                both_individually_within_limits=True, screen_seconds=screen,
                later_screen_fresh=after_screen, fresh_at_120=True, positive_margin_at_120=False)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
