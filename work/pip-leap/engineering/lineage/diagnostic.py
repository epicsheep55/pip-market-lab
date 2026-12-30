"""Read-only provenance sidecars for a frozen, synthetic two-ballot experiment."""
from __future__ import annotations

import json
from pathlib import Path
import sys

from fixture import NOW, calculate, read_offline

# Field dependencies come from the underlying aggregate formulas, not text in a vote.
# An identically named field is meaningful only within the same source sample.
FLOW = {
    "flow_at": ("event_time",),
    "flow_wallets": ("signer_group",),
    "whale_wallets": ("signer_group", "side", "usd", "related_exclusion", "tracked_set"),
    "whale_net_usd": ("signer_group", "side", "usd", "related_exclusion", "tracked_set"),
    "whale_dominance_pct": ("signer_group", "side", "usd", "related_exclusion", "tracked_set"),
    "buy_share_pct": ("side", "usd"),
    "wash_pct": ("signer_group", "side", "usd"),
}
DEX = {"observed_at": ("snapshot_time",), "volume_5m": ("turnover",),
       "buys_5m": ("buy_count",), "sells_5m": ("sell_count",)}
BASELINE = {"volume_median_5m": ("window_turnover", "window_end"),
            "volume_windows": ("window_end",), "volume_status": ("window_state",)}
FAMILIES = {
    "signer_sample": (FLOW, "synthetic normalized events", "flow_at"),
    "dex_current": (DEX, "synthetic pool totals", "observed_at"),
    "dex_prior": (BASELINE, "synthetic earlier pool totals", None),
}
YES_READS = {
    "WHALE_TRACKER": {"flow_at", "flow_wallets", "whale_wallets",
                      "whale_dominance_pct", "whale_net_usd"},
    "VOLUME_ANALYST": {"flow_at", "flow_wallets", "buy_share_pct", "wash_pct", *DEX,
                       "volume_median_5m", "volume_windows"},
}
SCENARIOS = {
    "ten_signers": {},
    "nine_signers": {"merged": True},
    "nine_small_merge": {"small_merge": True},
    "one_under_floor": {"tiny": True},
    "issuer_excluded": {"issuer": True},
    "dex_below_1_5x": {"dex": 1499.99},
    "low_dex_buy_share": {"buys": 10, "sells": 10},
    "two_prior_windows": {"windows": 2},
    "twelve_prior_windows_supplied": {"windows":12},
    "no_events": {"omit": True},
    "four_events": {"few": True},
    "old_sample": {"when": NOW-121},
    "age_120": {"when": NOW-120},
    "stale_dex": {"dex_time": NOW-121},
    "future_dex": {"dex_time": NOW+1},
}


def roles(lib, roster):
    if roster not in {lib.ORIGINAL, lib.MARKET}:
        raise ValueError("Unknown roster")
    return {**lib.ROLE_NAMES, **(lib.NAMES if roster == lib.MARKET else {})}


def canonical(lib, roster, name):
    current = roles(lib, roster)
    matches = [agent for agent, label in current.items() if name in (agent, label)]
    if len(matches) != 1:
        raise ValueError("Unknown or ambiguous agent")
    return matches[0]


def sidecar(lib, roster, instance, ballot, reads, fields, samples):
    """A sidecar never adds keys to the four-field ballot."""
    assert set(ballot) == {"agent", "vote", "confidence", "reason"}
    name = canonical(lib, roster, ballot["agent"])
    if name not in {"WHALE_TRACKER", "VOLUME_ANALYST"}:
        raise ValueError("No measured field trace for this evaluator")
    unused = set(reads)
    inputs = []
    for family, (spec, provider, clock) in FAMILIES.items():
        selected = set(spec) & set(reads)
        unused -= selected
        if not selected:
            continue
        times = list(samples[family]["times"])
        missing = sorted(k for k in selected if fields[k] is None)
        if family == "dex_prior" and len(times) < 3:
            status = "insufficient_windows"
        elif not times:
            status = "missing"
        elif any(t > NOW for t in times):
            status = "future"
        elif clock and NOW - times[-1] > lib.MAX_AGE:
            status = "stale"
        elif family == "signer_sample" and len(times) < 5:
            status = "insufficient_events"
        elif missing:
            status = "missing"
        else:
            status = "present"
        roots = sorted({root for key in selected if key not in missing for root in spec[key]})
        inputs.append(dict(family=family, source=provider, event_times=times,
                           clock=clock or "prior_window_ends", sample_ref=samples[family]["ref"],
                           status=status, missing_fields=missing, fields=sorted(selected), primitives=roots))
    if unused:
        raise ValueError(f"Unmapped reads {sorted(unused)}")
    return dict(scope="synthetic-pool", instance=instance, roster=roster, at=NOW,
                canonical=name, label=roles(lib, roster)[name], vote=ballot["vote"],
                confidence=ballot["confidence"], worker_fault=False,
                inputs=inputs, independent_evidence=None)


def compare(a, b, lib):
    """Never infer economic or statistical independence from nonmatching keys."""
    report = dict(relation="unknown", shared_fields=[], shared_samples=[],
                  independent_evidence=None, affirmative_pair=False)
    if not all(isinstance(x,dict) for x in (a,b)):
        return report
    keys = ("scope", "instance", "roster", "at")
    if not all(a.get(k) and a.get(k) == b.get(k) for k in keys):
        return report
    for x in (a,b):
        if (x.get("roster") not in (lib.ORIGINAL,lib.MARKET)
                or not all(isinstance(x.get(k),str) and x[k].strip() for k in keys[:-1])
                or x.get("canonical") not in ("WHALE_TRACKER","VOLUME_ANALYST")
                or roles(lib,x["roster"])[x["canonical"]] != x.get("label")
                or type(x["at"]) not in (float,int) or not 0 < x["at"] < 1e20):
            return report
    if a["canonical"] == b["canonical"]:
        report.update(relation="same_agent_or_display_alias", independent_evidence=False)
        return report
    if any(x.get("worker_fault") is not False or x.get("vote") != "YES" for x in (a, b)):
        report.update(relation="no_affirmative_pair")
        return report
    if any(not isinstance(x.get("inputs"),list) or not x["inputs"] for x in (a,b)):
        return report
    for entry in (*a["inputs"], *b["inputs"]):
        if (not isinstance(entry,dict) or entry.get("status") != "present"
                or not all(isinstance(entry.get(k),str) and entry[k].strip()
                           for k in ("sample_ref","source","family","clock"))
                or entry["family"] not in FAMILIES or entry.get("missing_fields") != []
                or not all(isinstance(entry.get(k),list) and entry[k] for k in
                           ("event_times","fields","primitives"))
                or not all(isinstance(s,str) for s in (*entry["fields"],*entry["primitives"]))
                or not all(type(t) in (float, int) and 0 < t <= a["at"]
                           for t in entry["event_times"])):
            return report
        spec, _, clock = FAMILIES[entry["family"]]
        times = entry["event_times"]
        if entry["clock"] != (clock or "prior_window_ends") or times != sorted(times):
            return report
        if clock and a["at"] - times[-1] > lib.MAX_AGE:
            return report
        if entry["family"] == "signer_sample" and (len(times)<5 or a["at"]-times[0] > 300):
            return report
        if entry["family"] == "dex_current" and len(times)!=1:
            return report
        if entry["family"] == "dex_prior" and (not 3 <= len(times) <= 11
                or any(b-a < 300 for a,b in zip(times,times[1:]))):
            return report
        if (not set(entry["fields"]) <= spec.keys()
                or set(entry["primitives"]) != {r for field in entry["fields"] for r in spec[field]}):
            return report
    for x in (a,b):
        seen = {e["family"]:e for e in x["inputs"]}
        expected = {"signer_sample"} if x["canonical"] == "WHALE_TRACKER" else set(FAMILIES)
        if set(seen) != expected or len(seen) != len(x["inputs"]):
            return report
        if (type(x.get("confidence")) is not int or not 0 <= x["confidence"] <= 100
                or {field for entry in x["inputs"] for field in entry["fields"]} != YES_READS[x["canonical"]]):
            return report
        if "dex_prior" in seen:
            end = seen["dex_current"]["event_times"][0]
            prior = seen["dex_prior"]["event_times"]
            if prior[-1] > end-300 or prior[0] < end-3300:
                return report
    shared_fields, groups = set(), []
    for left in a["inputs"]:
        for right in b["inputs"]:
            if left["sample_ref"] != right["sample_ref"]:
                continue
            if any(left[k] != right[k] for k in ("family", "source", "event_times", "clock")):
                report.update(relation="conflicting_provenance")
                return report
            overlap = sorted(set(left["primitives"]) & set(right["primitives"]))
            shared_fields.update(set(left["fields"]) & set(right["fields"]))
            groups.append(dict(family=left["family"], sample_ref=left["sample_ref"],
                               shared_primitives=overlap))
    report.update(affirmative_pair=True, shared_fields=sorted(shared_fields), shared_samples=groups)
    if groups:
        report.update(relation="shared_primitives" if any(g["shared_primitives"] for g in groups)
                      else "shared_sample_only", independent_evidence=False)
    elif {x["family"] for x in a["inputs"]} & {x["family"] for x in b["inputs"]}:
        report.update(relation="same_family_link_unknown")
    else:
        report.update(relation="no_shared_link_observed")
    return report


def scenario(lib, label):
    fields, observations, samples = calculate(lib, **SCENARIOS[label])
    reports = [sidecar(lib, lib.MARKET, label, ballot, reads, fields, samples)
               for ballot, reads in observations]
    return dict(votes=[p["vote"] for p in reports], confidence=[p["confidence"] for p in reports],
                metrics={key: fields[key] for key in (*FLOW, *DEX, "volume_median_5m", "volume_windows")},
                comparison=compare(*reports,lib), ballots=reports)


def result(lib):
    cases = {key: scenario(lib, key) for key in SCENARIOS}
    compact = {k: dict(votes=v["votes"], confidence=v["confidence"],
                       relation=v["comparison"]["relation"]) for k, v in cases.items()}
    return dict(scope="Synthetic normalized-event aggregation and two selected evaluator functions",
                upstream_validation_tested=False, live_data_used=False, decision_authority=False,
                normalized_source_sha256=lib.fingerprints, scenario_summary=compact,
                full_traces={key: cases[key] for key in ("ten_signers", "nine_signers", "no_events")},
                aliases_by_roster={key: roles(lib,key) for key in (lib.ORIGINAL,lib.MARKET)})


if __name__ == "__main__":
    data = json.dumps(result(read_offline()), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    path = Path(__file__).with_name("synthetic.json")
    if sys.argv[1:] == ["--export"]:
        with path.open("x", encoding="utf-8", newline="\n") as target:
            target.write(data)
    elif sys.argv[1:] == ["--verify"]:
        if path.read_text(encoding="utf-8") != data:
            raise ValueError("Source or synthetic results changed")
        print("Synthetic diagnostics reproduce the packaged evidence.")
    elif sys.argv[1:]:
        raise ValueError("Use --verify, --export, or no arguments")
    else:
        print(data, end="")
