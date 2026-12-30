"""PIP-465. Independent count expectations for an inert routing harness.

Requested counts candidate-level enrich_quotes invocations. Failed counts
invocations without a complete pair, including a local cooldown where no
HTTP leg is issued. Votes counts one evaluation per input, never approvals.
Only the aggregate baseline is observational. All controls are synthetic.
"""


BASELINE = {
    "cycle": 17664,
    "risk_outage": True,
    "rugcheck_reports": 0,
    "rugcheck_total": 3,
    "rugcheck_connect_timeouts": 3,
    "inspected_quotes": 0,
    "usd_marks": 5,
    "usd_marks_total": 5,
}


# Hand-specified independent test oracle. Bypass and account are batch-wide.
# Deferred uses original mode, chart uses market mode. A new list is returned
# each time so one harness run cannot change another's expected inputs.
# name, kinds, skipped, requested, failed, complete, evaluations
_ROWS = (
    ("baseline_17664", ("safety", "safety", "safety"), 3, 0, 0, 0, 3),
    ("missing_sale", ("sale",), 1, 0, 0, 0, 1),
    ("stale_account", ("account",), 1, 0, 0, 0, 1),
    ("market_chart", ("chart",), 1, 0, 0, 0, 1),
    ("original_deferred", ("deferred",), 1, 0, 0, 0, 1),
    ("no_client", ("bypass",), 1, 0, 0, 0, 1),
    ("timeout_only", ("failed",), 0, 1, 1, 0, 1),
    ("rejection_only", ("rejected",), 0, 1, 1, 0, 1),
    ("cooldown_only", ("cooldown",), 0, 1, 1, 0, 1),
    ("only_good", ("complete", "complete", "complete"), 0, 3, 0, 3, 3),
    ("mixed_timeout_rejection_full", ("failed", "rejected", "complete"), 0, 3, 2, 1, 3),
    ("mixed_cooldown_timeout_full", ("cooldown", "failed", "complete"), 0, 3, 2, 1, 3),
    ("mixed_skips_full", ("safety", "sale", "complete"), 2, 1, 0, 1, 3),
    ("mixed_full_skip_reject", ("complete", "safety", "rejected"), 1, 2, 1, 1, 3),
    ("no_candidates", (), 0, 0, 0, 0, 0),
)


def cases():
    return [dict(name=name, kinds=list(kinds), skipped=skipped, requested=requested,
                 failed=failed, complete=complete, votes=votes)
            for name, kinds, skipped, requested, failed, complete, votes in _ROWS]


def check():
    rows = cases()
    skip = {"safety", "sale", "account", "chart", "deferred", "bypass"}
    incomplete = {"failed", "rejected", "cooldown"}
    if len({r["name"] for r in rows}) != len(rows) or len(rows) != 15:
        raise AssertionError("Missing or duplicate scenario")
    for row in rows:
        kinds = row["kinds"]
        if set(kinds) - skip - incomplete - {"complete"}:
            raise AssertionError("Unknown synthetic kind")
        if set(kinds) & {"account", "bypass", "deferred", "chart"} and len(set(kinds)) != 1:
            raise AssertionError("Incompatible global gate settings")
        expected = (sum(k in skip for k in kinds),
                    sum(k in incomplete or k == "complete" for k in kinds),
                    sum(k in incomplete for k in kinds), kinds.count("complete"), len(kinds))
        counts = tuple(row[k] for k in ("skipped", "requested", "failed", "complete", "votes"))
        if any(type(n) is not int for n in counts) or counts != expected:
            raise AssertionError(row["name"])
    if rows[0]["kinds"] != ["safety"] * BASELINE["rugcheck_total"]:
        raise AssertionError("Baseline differs from sanitized three-review summary")
    return {"cases": len(rows), "inputs": sum(len(r["kinds"]) for r in rows),
            "counts": {key: sum(row[key] for row in rows)
                       for key in ("skipped", "requested", "failed", "complete", "votes")}}


if __name__ == "__main__":
    print(check())
