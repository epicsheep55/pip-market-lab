"""Synthetic challenges for the frozen first position and the two fixed denominators."""
from copy import deepcopy


def proof(summarize, freeze_first):
    checks = 0

    def require(ok, message):
        nonlocal checks
        if not ok:
            raise ValueError(message)
        checks += 1

    def refuse(slots, pinned, detail):
        try:
            summarize(slots, pinned)
        except ValueError:
            require(True, detail)
        else:
            raise ValueError(detail)

    def report(slots, pinned, first, overall, later):
        saved = deepcopy(slots)
        result = summarize(slots, pinned)
        require(slots == saved, "summary mutated frozen inputs")
        require(result["first"]["slot"] == 1 and result["first"]["state"] == first,
                "first state changed")
        require(result["all_12"] == [overall, 12] and result["slots_2_to_12"] == [later, 11],
                "wrong denominator or first-slot inclusion")
        require(len(result["slots"]) == 12 and all(type(x) is dict for x in result["slots"]),
                "not all scheduled results were retained")
        require(result["added_sales"] == result["credit_added"] == 0
                and result["live_authority"] is False, "unearned credit")
        return result

    def slot(i):
        now = 100000 * i
        return dict(slot=i, kind="observed", batch=dict(
            candidates=1, reports=1, omissions=0, requested=1, complete=1,
            now_ms=now, fresh_until_ms=now+1000, workers=12, risk_outage=False, holds=0))

    rows = [slot(i) for i in range(1, 13)]
    original = deepcopy(rows[0])
    pin = freeze_first(rows[0])
    require(type(pin) is str and len(pin) == 64 and set(pin) <= set("0123456789abcdef"),
            "first digest format")
    require(rows[0] == original, "freezing altered the original")
    reordered = dict(reversed(list(original.items())))
    reordered["batch"] = dict(reversed(list(original["batch"].items())))
    require(freeze_first(reordered) == pin, "digest depends on key order")
    baseline = report(rows, pin, "pass", 12, 11)
    refuse(rows, "0"*64, "mismatched prior accepted")

    # All of these remain technical passes. Freezing just the label, pass
    # count or first blocker would admit an altered first observation.
    for changes in (dict(candidates=2, reports=2), dict(fresh_until_ms=100999),
                    dict(now_ms=100001)):
        changed = deepcopy(rows)
        changed[0]["batch"].update(changes)
        changed_pin = freeze_first(changed[0])
        require(changed_pin != pin, "same label masked a changed first batch")
        report(changed, changed_pin, "pass", 12, 11)
        refuse(changed, pin, "rewritten first batch accepted under old digest")

    later = deepcopy(rows)
    later[1] = dict(slot=2, kind="missing", batch=None)
    for row in later[2:5]:
        row["kind"] = "zero_candidates"
        row["batch"].update(candidates=0, reports=0, requested=0, complete=0, fresh_until_ms=0)
    later[5] = dict(slot=6, kind="empty", batch=None)
    later[6] = dict(slot=7, kind="invalid", batch=None)
    mixed = report(later, pin, "pass", 6, 5)
    require(mixed["first"] == baseline["first"], "later observations changed the first report")
    counts = mixed["populations"]
    require(counts["missing"] == 1 and counts["zero_candidates"] == 3
            and counts["empty"] == counts["invalid"] == 1 and counts["observed"] == 6,
            "distinct populations merged")
    blocked = deepcopy(rows)
    blocked[0] = dict(slot=1, kind="missing", batch=None)
    missing_pin = freeze_first(blocked[0])
    report(blocked, missing_pin, "missing", 11, 11)
    refuse(rows, missing_pin, "late successful substitution for frozen absence")
    for key in ("omissions", "holds", "risk_outage"):
        incomplete = deepcopy(rows)
        del incomplete[-1]["batch"][key]
        refuse(incomplete, pin, "missing value defaulted silently " + key)
    no_deadline = deepcopy(later)
    del no_deadline[2]["batch"]["fresh_until_ms"]
    refuse(no_deadline, pin, "missing zero-pair deadline defaulted silently")
    return {
        "checks": checks,
        "decision": "Freeze the full first observation, including an explicit absence. Keep denominators of 12 overall and 11 afterward.",
        "disproof": "A changed first batch can still pass. The original digest must reject it even when both pass counts are unchanged.",
        "next_test": "Verify independent custody of the original digest and the assigned positions before applying this comparison to actual records.",
        "limits": "Synthetic calls only. A digest cannot establish the identity or completeness of an actual schedule.",
    }
