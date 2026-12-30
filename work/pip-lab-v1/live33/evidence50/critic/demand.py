"""PIP-460: compare reported synthetic categories without running either producer."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
SOURCES = {
    "live33/opportunity/Funnel.json": "97622f043168b0fb74da70003b3e2290e022729d575ceb17e566c80073c4c434",
    "live33/routing/Result.json": "f2730cbec133b9f6eb9135f28644bcdd87c0ae1407d3ac2b4c0fd06d15d801f4",
}

# Observation -> (demand, conservative response, diagnostic explanation).
# These are reporting aliases only. None authenticates a scan or two price legs.
ALIASES = {
    "not_requested": ("none", "not_requested", "not_needed"),
    "unknown": ("unknown", "unknown", "demand_unknown"),
    "dispatch_unknown": ("required", "unknown", "dispatch unconfirmed"),
    "skipped_locally": ("required", "skipped", "required_but_skipped"),
    "outcome_unknown": ("required", "unknown", "attempt without known outcome"),
    "no_usable_summary": ("required", "unknown", "no usable pair, cause unassigned"),
    "summary_present": ("required", "unknown", "unconfirmed summary only"),
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def get(name):
    data = (LAB / name).read_bytes()
    require(sha256(data).hexdigest() == SOURCES[name], "Source changed: " + name)
    return json.loads(data)


def proof():
    funnel = get("live33/opportunity/Funnel.json")
    routing = get("live33/routing/Result.json")
    require(funnel["offline"] is True and routing["synthetic_only"] is True, "Scope changed")
    for item in (funnel, routing):
        require(item["trade_authority"] is False and item["fresh_sales"] == 0, "Unjustified credit")
    cases = funnel["synthetic"]
    # Bind a few independent contrasts. A missing value never stands for a zero.
    expected = {
        "observed_empty": (True, 0, 0, None, None, "not_requested"),
        "missing_scan": (False, None, None, None, None, "unknown"),
        "complete_local_checks": (True, 3, 0, None, None, "not_requested"),
        "same_labels_missing_evidence": (False, 3, None, None, None, "unknown"),
        "reader_only": (True, 1, 1, None, None, "dispatch_unknown"),
        "quota_after_handoff": (True, 1, 1, 0, None, "skipped_locally"),
        "unknown_after_send": (True, 1, 1, 1, None, "outcome_unknown"),
        "no_pair": (True, 13, 2, 1, 0, "no_usable_summary"),
        "summary_only": (True, 1, 1, 1, 1, "summary_present"),
    }
    for name, wanted in expected.items():
        keys = ("inputs_complete", "considered", "reader_handoffs",
                "candidates_with_entry_attempt", "two_way_summaries", "observation")
        require(tuple(cases[name][k] for k in keys) == wanted, name)
    route = cases["complete_local_checks"]["stages"]["route"]
    require(route == cases["same_labels_missing_evidence"]["stages"]["route"]
            and route["safety_or_migration_false"] == 1 and route["chart_deferred"] == 1
            and route["no_recent_sale"] == 1, "Mixed route labels are not all safety skips")
    for name, row in cases.items():
        require(row["demand"] == ALIASES[row["observation"]][0], name)
        require(row["provider_health"] == "unassessed" and row["fresh_sales"] == 0
                and row["trade_authority"] is False, name)
    demands = Counter(r["demand"] for r in cases.values())
    require(demands == {"none": 3, "unknown": 6, "required": 7}, "Unexpected funnel scope")
    nd, ref = routing["no_demand"], routing["reference_contention"]
    require(nd["outcomes"] == {"all_explicit_safety_skips": 2, "out_of_scope": 7,
                               "reserve": 7, "unknown": 27}
            and sum(nd["outcomes"].values()) == nd["cases"] == 43, "Routing outcomes")
    require(nd["network_calls"] == nd["candidate_quotes"] == nd["fresh_sales"] ==
            routing["network_requests"] == ref["real_requests"] == 0, "Unexpected request")
    require(ref["shared_claims"] == 1 and ref["unknown_quota"] == "no probe"
            and ref["queue_without_probe_ms"] < ref["deadline_ms"] < ref["queue_with_probe_ms"],
            "Reserved reference capacity is not an actual provider response")
    subset = {"cases": cases, "routing_no_demand": nd, "reference": ref}
    digest = sha256(json.dumps(subset, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(digest=digest, sources=dict(SOURCES), checks=len(cases)+len(expected)+4,
                aliases={k:dict(demand=v[0], response=v[1], interpretation=v[2]) for k,v in ALIASES.items()},
                routing_aliases={"all_explicit_safety_skips":"candidate safety skips only",
                                 "out_of_scope":"no demand inference", "unknown":"demand unknown",
                                 "reserve":"reference capacity only, no candidate or provider inference"},
                funnel_scenarios=dict(demands), routing_test_cases=nd["cases"],
                source="summary", providers="unknown", provider_failure_established=False,
                authenticated_pair=False, verified_trades=0, official_credit=0, live_authority=False,
                decision="Keep the two test populations separate. Neither establishes provider health or a current pair.",
                disproof="The same three route labels support no demand with complete evidence and unknown demand without it. Zero attempts after a required handoff is a local skip.",
                next_test="Require a complete candidate trace and the actual dispatch, response and review references before attributing a failure or a valid quote.")
