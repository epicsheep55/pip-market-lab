"""An optional read-only diagnostic. This never modifies a scan, vote, or production rule."""
from copy import deepcopy
import json
import math
from pathlib import Path
from runpy import run_path


def advisory(env, status, current_cycle, now, bounds=None, *, known_eight_second_path=False):
    """Return conditional HTTP deadlines only. None means insufficient or inconsistent data.

    A trusted side record would bind each pair to the same immutable status in
    the same run and cycle, by row index and both exact dispatch times. The last
    two fields are per-leg conservative deadlines independently captured upstream.
    """
    monitor = env["validated_monitor"](status)
    if (not monitor or not monitor["complete"] or type(current_cycle) is not int
            or monitor["cycle"] != current_cycle or not env["_time"](now)
            or now < monitor["at"] or not known_eight_second_path):
        return None
    covered = [(i, r) for i, r in enumerate(status["scans"]) if r["quote_coverage"]]
    if bounds is not None and (type(bounds) is not dict or any(type(i) is not int for i in bounds)
                               or set(bounds) != {i for i, _ in covered}):
        return None
    deadlines = {}
    for i, row in covered:
        buy, sale = row["quote_at"], row["exit_quote_at"]
        if bounds is None:
            # At most 8s of HTTP age at receipt, assuming a stable common clock.
            # A conservative lower bound can retire a clean pair up to 8s early.
            deadlines[i] = buy + 52
            continue
        item = bounds[i]
        if (type(item) is not tuple or len(item) != 5 or type(item[0]) is not int
                or item[:3] != (current_cycle, buy, sale) or not all(env["_time"](x) for x in item)):
            return None
        buy_until, sale_until = item[3:]
        if not (buy + 52 <= buy_until <= buy + 60 and sale + 52 <= sale_until <= sale + 60):
            return None
        deadlines[i] = min(buy_until, sale_until)
    return deadlines, max(deadlines.values())


def check():
    audit = run_path(str(Path(__file__).with_name("audit.py")))
    env, row = audit["readers"](), audit["report"]
    t = 1_700_000_000.875
    status = audit["summary"](env, t + 12, row(t, t + 2.1, t + 4), row(t + 5, t + 7.1, t + 10))
    original = deepcopy(status)
    assert status["quote_monitor"]["fresh_until"] == t + 65
    assert advisory(env, status, 1, t + 58) is None

    def show(data, extra=None, cycle=1, now=t + 58):
        return advisory(env, data, cycle, now, extra, known_eight_second_path=True)

    # Identical retained rows can come from different HTTP ages. No estimate is a market timestamp.
    clean = {0: (1, t, t + 2.1, t + 60, t + 62.1),
             1: (1, t + 5, t + 7.1, t + 65, t + 67.1)}
    older = {**clean, 1: (1, t + 5, t + 7.1, t + 57.125, t + 67.1)}
    assert show(status, clean) == ({0: t + 60, 1: t + 65}, t + 65)
    per_row, latest = show(status, older)
    assert per_row[1] < t + 58 <= per_row[0] == latest == t + 60
    assert latest < t + 61 < status["quote_monitor"]["fresh_until"]
    assert show(status) == ({0: t + 52, 1: t + 57}, t + 57)
    older_sale = {**clean, 0: (1, t, t + 2.1, t + 60, t + 55.1)}
    assert show(status, older_sale)[0][0] == t + 55.1
    assert show(status, clean, now=t + 11) is None
    assert show(status, older, cycle=2) is None
    assert show(status, {0: clean[0]}) is None
    assert show(status, {0: clean[1], 1: clean[0]}) is None
    assert show(status, {**clean, 1: (*clean[1][:3], math.inf, t + 67.1)}) is None
    assert show(status, {**clean, 1: (*clean[1][:3], t + 66, t + 67.1)}) is None
    stale = deepcopy(status)
    stale["scans"][0]["cycle"] = 2
    assert show(stale, older) is None
    subsequent = deepcopy(status)
    subsequent["cycle"] = 2
    for entry in subsequent["scans"]:
        entry["cycle"] = 2
    subsequent["quote_monitor"] = env["summarize_quotes"](subsequent)
    assert show(subsequent, older, cycle=2) is None
    # The production monitor requires exactly seven fields. Adding an eighth breaks validation.
    changed = deepcopy(status)
    changed["quote_monitor"]["http_until"] = latest
    assert not env["validated_monitor"](changed)
    assert status == original
    return dict(retained_rows_determine_exact_http_deadline=False, dispatch_s=65,
                possible_deadlines_s=[60, 65], conditional_lower_bound_s=57,
                possible_early_expiry_s=8, old_cycle_rejected=True, monitor_extension_rejected=True,
                source_status_changed=False, synthetic_only=True)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
