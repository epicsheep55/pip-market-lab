"""Compare a sealed local dispatch list to its projection, without generating events."""
from collections import Counter
from pathlib import Path
import json
import runpy

DESKS = Path(__file__).resolve().parents[2]


def check():
    view = runpy.run_path(str(DESKS / "route_roles/stop_gap/projection.py"))["cases"]()
    summary, (registration, detail, observations, cuts) = runpy.run_path(
        str(DESKS / "crypto/stop_gap/history.py"))["checked"]()
    assert summary["manifest_sha256"] == view["manifest_sha256"]
    assert registration["network_retries"] == 0 and registration["pins"]["route"]
    # Count before indexing. A side-keyed dictionary alone loses duplicates.
    dispatches = [r for r in detail["requests"] if r["kind"] in ("entry", "sale")]
    mult = Counter((r["position"], r["slot"], r["kind"]) for r in dispatches)
    duplicates = sum(n - 1 for n in mult.values())
    assert duplicates == 0
    records = {(r["position"], r["slot"]): r for r in detail["details"] if r["dispatches"]}
    projected = [(c["position"], c["slot"]) for c in view["assigned"]]
    assert sorted(records) == projected
    assert "network_retries" not in view
    sequence, deltas, stops = [], [], Counter()
    prepared = reverse = clocks = 0
    ids = revisions = lifetimes = 0
    for x in view["assigned"]:
        p, s = x["position"], x["slot"]
        c = observations["cycles"][p - 1]
        original = cuts[p - 1]["original"][s - 1]["original"]
        assert (x["coin"], x["pool"]) == (original["coin"], original["pool"])
        attempt = c["rows"][s - 1]["attempt"]
        assert attempt == {k: x[k] for k in ("method", "bps", "amount", "event", "reason")}
        stops[x["reason"]] += 1
        rec = records[p, s]
        reqs = [q for q in dispatches if (q["position"], q["slot"]) == (p, s)]
        assert rec["prepared_starts"] == rec["dispatches"] == len(reqs)
        prepared += rec["prepared_starts"]
        keys = set().union(original, c, attempt, rec, x, *reqs)
        ids += bool(keys & {"attempt_id", "attempt_uuid", "dispatch_id", "retry_ordinal"})
        revisions += bool(keys & {"route_revision", "route_id", "route_version", "route_digest"})
        lifetimes += bool(keys & {"source_asof_ns", "valid_until", "expires_at", "source_expiry_ns"})
        assert {"prepared_starts", "dispatches", "network_retries"}.isdisjoint(x)
        assert x["source_age_ns"] is x["earlier_baseline"] is x["quote_label"] is None
        assert not x["fresh_all"] and rec["measures"] is None
        assert x["batch_review"] == c["batch_review"] and x["batch_publish"] == c["batch_publish"]
        assert [q["kind"] for q in reqs] == (["entry", "sale"] if x["sale_exists"] else ["entry"])
        for q in reqs:
            side = q["kind"]
            leg = x[side]
            sequence.append((p, s, side))
            assert set(q) == set("amount bps kind method ns position send_ns send_us send_wall_ns slot status us".split())
            assert set(leg) == set("request_raw input_raw nominal_raw minimum_raw requested_bps reported_bps impact_pct status send done".split())
            assert [leg[k] for k in ("input_raw", "nominal_raw", "minimum_raw")] == rec["amounts"][side]
            assert leg["request_raw"] == q["amount"] == leg["input_raw"]
            assert leg["send"] == [q["send_wall_ns"], q["send_ns"]] == rec["handshakes"][side]
            assert leg["done"] == rec["handshakes"][side + "_done"]
            assert all(leg["send"][i] <= leg["done"][i] <= x["batch_review"][i]
                       <= x["batch_publish"][i] for i in (0, 1))
            clocks += 1
        if x["sale_exists"]:
            assert x["sale"]["input_raw"] == x["entry"]["minimum_raw"]
            reverse += 1
        else:
            assert x["sale"] is None
        # Legacy finish is in whole wall microseconds, while done retained finer precision.
        last = x[reqs[-1]["kind"]]["done"]
        assert x["finish"] == [rec["finish_us"] * 1000, rec["finish_ns"]]
        assert last[1] <= x["finish"][1] and last[0] // 1000 <= rec["finish_us"]
        if last[0] > x["finish"][0]:
            deltas.append(last[0] - x["finish"][0])
    assert sequence == [(r["position"], r["slot"], r["kind"]) for r in dispatches]
    assert sorted(deltas) == [200, 600] and dict(stops) == summary["stops"]
    assert len(projected) == 3 and clocks == prepared == 4 and reverse == 1
    assert ids == revisions == lifetimes == 0
    return dict(manifest_sha256=view["manifest_sha256"], assigned=len(projected),
                other_slots=view["other_slots"], refusals=dict(stops),
                declared_network_retries=registration["network_retries"],
                prepared_starts=prepared, recorded_dispatches=len(dispatches),
                repeated_recorded_sides=duplicates, independent_retry_count=None,
                legs_with_both_clocks=clocks, common_reviews_with_both_clocks=len(projected),
                finish_precision_overlaps_ns=sorted(deltas), exact_reverse_inputs=reverse,
                missing_reverse=len(projected) - reverse, explicit_attempt_ids=ids,
                explicit_route_revisions=revisions, source_lifetimes_through_review=lifetimes,
                verified_pairs=summary["paired"], promoted_refusals=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, allow_nan=False))
