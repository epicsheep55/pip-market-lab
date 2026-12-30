"""Closed discovery comparison. Only inspect choices already supplied on the same list."""
from collections import Counter
from hashlib import sha256
import json

SOURCES = {
    "operator/coverage/Hypothesis.md": "e1f0b8b51d725f7b5c0f0b674c82d0c6dee04fcc0b72b2d51ebd777eb3527eeb",
    "operator/coverage/first/Discovery.json": "2196887ca6afb659a3bf9e4b62ed40ce293a8f71e79dc47147a0d4ca770449b5",
}


def proof(envelope):
    checks = 0
    def check(condition):
        nonlocal checks
        if not condition:
            raise ValueError("closed discovery comparison differs")
        checks += 1

    events = envelope["events"]
    check(len(events) == 12 and envelope["halt"] is None)
    totals, protections = Counter(), Counter()
    baseline, overlay, flagged, direct = set(), set(), set(), set()
    changes, by_position = {}, []
    first_slot = [0, 0, 0]
    for i, event in enumerate(events):
        h, rows = event["health"], event["rows"]
        check(event["position"] == h["position"] == i + 1)
        for suffix, scale in (("_us", 10**6), ("_ns", 10**9)):
            start, end = event["start"+suffix], event["finish"+suffix]
            check(start <= end <= events[0]["start"+suffix] + 600*scale)
            if i:
                check(events[i-1]["finish"+suffix] < start)
        # Distinguish incomplete source batches from missing ranked slots.
        check(h["ranked"] == h["selected"] == 3 and h["slots"] == "1,2,3")
        check(h["watch_ids"] == h["expired"] == h["invalid"] == 0)
        batches = [h["quote_"+str(j+1)] for j in range(h["quotes"])]
        check(batches == ["partial", "partial", "ok"] and h["priced"] < h["leads"])
        source = "partial" if "partial" in batches else "complete"
        check(event["state"] == h["state"] == source)
        totals.update({source: 1, "partial_batches": batches.count("partial"), "batches": len(batches),
                       "leads": h["leads"], "priced": h["priced"], "ranking_rows": len(rows)})
        items = {r["coin"]: r for r in rows}
        check(len(items) == len(rows) == len({r["pool"] for r in rows}))
        check(all(r["valid"] is True and r["tier"] in (0, 1, 2) for r in rows))
        direct.update(r["coin"] for r in rows if r["direct"])
        totals["direct_rows"] += sum(r["direct"] for r in rows)
        left, right = event["baseline"], event["chosen"]
        check(len(set(left)) == len(left) == len(set(right)) == len(right) == 3)
        check(set(left + right) <= items.keys())
        new = set(left) - baseline
        by_position.append([len(new), len(left)-len(new)])
        for slot, (old, chosen) in enumerate(zip(left, right, strict=True)):
            r = items[old]
            first_slot[slot] += int(old in new)
            totals["direct_original"] += int(r["direct"])
            # Disjoint labels. Exact preservation below does not depend on a tier cutoff.
            reason = ("first" if old in new else "repeat_leader" if slot == 0 else
                      "ready_or_surge" if r["ready"] or r["surge"] else
                      "earlier_ready_or_surge" if old in flagged else "remaining_tier_2")
            protections[reason] += 1
            if reason == "remaining_tier_2":
                check(r["tier"] == 2)
            if r["ready"] or r["surge"]:
                flagged.add(old)
            if r["direct"]:
                check(items[chosen]["direct"])
            if old != chosen:
                changes[chosen] = source
        check(left == right)
        baseline.update(left)
        overlay.update(right)
        check(baseline <= overlay)

    attribution = {k: dict(screens=totals[k], gross=sum(v == k for v in changes.values()),
                           pulled_forward=sum(v == k and c in baseline for c, v in changes.items()),
                           net=sum(v == k and c not in baseline for c, v in changes.items()))
                   for k in ("complete", "partial")}
    check(set(changes) - baseline == overlay - baseline)
    check(sum(first_slot) == len(baseline) and protections.total() == 36)
    raw = (json.dumps(envelope, sort_keys=True, ensure_ascii=True, indent=1, allow_nan=False)+"\n").encode()
    check(sha256(raw).hexdigest() == SOURCES["operator/coverage/first/Discovery.json"])
    return dict(checks=checks, exposure=dict(totals), direct_distinct=len(direct),
                first_repeat_by_position=by_position, first_by_slot=first_slot,
                repeats=protections.total()-len(baseline), protection_groups=dict(protections),
                baseline=len(baseline), overlay=len(overlay), lost=len(baseline-overlay),
                by_origin=attribution, net=len(overlay)-len(baseline),
                decision="The two-addition requirement failed. All observed slots were identical.",
                limits="No complete-source screen or shortlisted direct pair was present. "
                       "Neither comparison is estimable. Source counts include repeated appearances.")
