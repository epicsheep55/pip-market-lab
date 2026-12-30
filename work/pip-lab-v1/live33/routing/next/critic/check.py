"""Independent direct tests of the PIP-465 inert replay oracle."""
from copy import deepcopy
from pathlib import Path
import runpy


def check():
    namespace = runpy.run_path(str(Path(__file__).with_name("audit.py")))
    audit = namespace["audit"]
    skip_statuses = namespace["SKIPS"]
    base = dict(ordinal=0, calls=1, votes=1, status="verified", full=True, at=941.0, exit_at=950.0)
    skip = dict(base, calls=0, status=skip_statuses[0], full=False, at=None, exit_at=None)
    cooling = dict(skip, calls=1, status="entry on cooldown")
    failed = dict(cycle=9, at=1000.0, skipped=0, requested=1, failed=1, complete=0, fresh_until=0)
    success = dict(failed, failed=0, complete=1, fresh_until=1001.0)
    hidden = dict(failed, skipped=1, requested=0, failed=0)
    approved_cases = rejected_cases = 0

    def run(rows, monitor, *, invalid=False):
        nonlocal approved_cases, rejected_cases
        was = deepcopy((rows, monitor))
        try:
            result = audit(rows, monitor, 9)
        except ValueError:
            if not invalid:
                raise
            rejected_cases += 1
            return
        if invalid or was != (rows, monitor):
            raise AssertionError(("invalid audit acceptance or mutation", rows, monitor))
        approved_cases += 1
        return result

    def expect(condition):
        if not condition:
            raise AssertionError("incorrect boundary classification")

    for reason in skip_statuses:
        run([dict(skip, status=reason)], hidden)
        run([dict(skip, status=reason, calls=1)], hidden, invalid=True)
    bypass = dict(skip, status="")
    expect(run([bypass], None)["bypassed"] == 1)
    expect(run([bypass], hidden)["requested"] == 0)
    run([dict(bypass, calls=1)], None, invalid=True)
    run([dict(bypass, at=940.0)], None, invalid=True)
    for reason in ("entry on cooldown", "exit on cooldown", "cooldown"):
        result = run([dict(cooling, status=reason)], failed)
        expect(result["cooldown"] == 1 and result["entry_cooldown"] == (reason != "exit on cooldown"))
    for reason in ("entry rate limited", "exit quote timed out", "entry unavailable", "exit malformed quote"):
        result = run([dict(cooling, status=reason)], failed)
        expect(result["cooldown"] == 0)
    run([base], success)
    run([dict(base, at=940.0, exit_at=952.0)], dict(success, fresh_until=1000.0))
    run([dict(base, at=1000.0, exit_at=1000.0)], dict(success, fresh_until=1060.0))
    stale = run([dict(base, at=939.999, exit_at=950.0)], failed)
    expect(stale["stale"] == 1)
    future = run([dict(base, at=999.0, exit_at=1000.001)], failed)
    expect(future["future"] == 1)
    for change in (dict(exit_at=953.001), dict(exit_at=940.999), dict(exit_at=None), dict(at=None),
                   dict(full=False), dict(full=1), dict(status="expired round trip"), dict(at=float("nan")),
                   dict(at=True), dict(exit_at=float("inf")), dict(exit_at=-1), dict(at="941")):
        incomplete = run([dict(base, **change)], failed)
        expect(incomplete["incomplete"] == 1)
        run([dict(base, **change)], success, invalid=True)

    mixed = [base, dict(cooling, ordinal=1), dict(skip, ordinal=2)]
    counts = dict(success, requested=2, failed=1, skipped=1)
    result = run(mixed, counts)
    expect(result["cooldown"] == 1 and result["complete"] == 1 and result["votes"] == 3)
    before = run(mixed, None)
    expect(before["unclocked"] == 1 and before["complete"] is None and not before["monitor_present"])
    two = [base, dict(base, ordinal=1, at=993.0, exit_at=998.0)]
    two_counts = dict(success, requested=2, complete=2, fresh_until=1053.0)
    run(list(reversed(two)), two_counts)
    for wrong in (1001.0, 1058.0, 1060.0):
        run(two, dict(two_counts, fresh_until=wrong), invalid=True)
    run([], dict(failed, requested=0, failed=0))
    run([], failed, invalid=True)

    for change in (dict(ordinal=False), dict(ordinal=1), dict(calls=0), dict(calls=2), dict(calls=True),
                   dict(votes=0), dict(votes=2), dict(votes=1.0), dict(votes=True), dict(status="")):
        run([dict(base, **change)], success, invalid=True)
    run([base, base], two_counts, invalid=True)
    run([dict(skip, full=True, at=941.0, exit_at=950.0)], hidden, invalid=True)
    run([dict(base, calls=2), dict(base, ordinal=1, calls=0)], two_counts, invalid=True)
    run([dict(base, votes=2), dict(base, ordinal=1, votes=0)], two_counts, invalid=True)
    for key in failed:
        run(mixed, {k: v for k, v in counts.items() if k != key}, invalid=True)
    for change in (dict(cycle=8), dict(cycle=True), dict(requested=True), dict(failed=True),
                   dict(complete=1.0), dict(at=float("nan")), dict(at=-1), dict(fresh_until=None),
                   dict(fresh_until=1001.001), dict(skipped=2), dict(known=True),
                   dict(complete=0, failed=2, fresh_until=0), dict(requested=1, skipped=2, failed=0)):
        run(mixed, dict(counts, **change), invalid=True)
    run([cooling], dict(failed, fresh_until=False), invalid=True)
    run([cooling], dict(failed, fresh_until=1001.0), invalid=True)
    return dict(accepted_fixtures=approved_cases, rejected_mutations=rejected_cases,
                skipped_labels=len(skip_statuses), reader_calls_in_mixed=2, votes_in_mixed=3,
                mixed_cooldowns=1, mixed_complete=1, extra_requests=0)


if __name__ == "__main__":
    print(check())
