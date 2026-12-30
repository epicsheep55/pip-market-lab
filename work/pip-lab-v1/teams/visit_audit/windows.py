"""Read only the frozen design, source checksums and up to five public summaries."""
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import sys
import time

HOME = Path(__file__).resolve().parent
STUDY = HOME.parents[1] / "visits"
PIN = "44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d"
CAUSE = "3baeec50780a1fde8dcdfcb1d02ad4edbbce28c079e22a42d072e05d7b7f394c"
ROLES = set("WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST LIQUIDITY_WARDEN "
            "TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF".split())
HOLDER, PRICE, POOL = "DEV_WATCHER", "X_SENTIMENT", "TG_SCANNER"
WAIT = {HOLDER, PRICE, POOL}
FLOW = {"WHALE_TRACKER", "VOLUME_ANALYST"}
VETO = {"RUG_GUARD", "MACRO_CHIEF"}
SEVEN = ROLES - WAIT - FLOW
GROUPS = ("all", "seven", "mandatory_except_holder")
RESULTS = {"actual_pattern", "stored_approvals", "timing_ceiling", "new_ceiling"}
COUNTS = RESULTS | {"history_consistent", "three_prices", "paired_intervals", "three_audits",
                    "times_present", "both_veto_yes", "smart_and_volume", "waiting_all"}
EXCLUSIONS = {"duplicate", "reference_or_other", "unreadable_line", "incomplete_file_tail",
              "unlocated", "invalid_lookback", "invalid_evidence", "other_roster"}
TIMING = {"fewer_than_three", "too_short", "no_pair"}
REASONS = TIMING | {"no_current", "conflict", "unverified", "invalid", "unexplained"}
TOTALS = {"rows", "full_mandatory", "complete_vote", "additional_optimistic",
          "additional_narrow", "all_three_timed_waits"}
BUCKETS = {"counts": TOTALS, "any_incomplete_values": WAIT, "narrow_by_role": WAIT,
           "new_bound_by_number_of_missing_roles": {"1", "2", "3"}, **{k: REASONS for k in WAIT}}
DATES = ("2026-12-27T23:10Z", "2026-12-27T23:30Z", "2026-12-28T01:00Z",
         "2026-12-28T02:30Z", "2026-12-28T04:00Z", "2026-12-28T05:30Z")
EDGES = [int(dt.datetime.fromisoformat(t).timestamp()) for t in DATES]
PERIODS = [list(t) for t in zip(EDGES, EDGES[1:])]


def require(value, label):
    if not value:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def count(x):
    return type(x) is int and x >= 0


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "duplicate JSON field")
    return d


def read(name):
    p = STUDY / name
    require(p == p.resolve() and not p.is_symlink() and p.stat().st_size < 100000, "source path")
    return p.read_bytes()


def frozen():
    raw = read("Design.json")
    require(sha(raw) == PIN, "design fingerprint")
    d = json.loads(raw, object_pairs_hook=unique)
    require(EDGES[0] < d["at"] < EDGES[1], "freeze time")
    expected = {p: sha(read(p)) for p in ("review.py", "test_review.py", "Plan.md")}
    require(d["plan"] == {"intervals": PERIODS, "sources": expected}, "frozen source or dates")
    extra = read("Cause-design.json")
    require(sha(extra) == CAUSE, "companion fingerprint")
    q = json.loads(extra, object_pairs_hook=unique)
    require(d["at"] < q["at"] < EDGES[1], "companion freeze time")
    sources = {p: sha(read(p)) for p in ("causes.py", "test_causes.py", "Cause.md")}
    require(q["design"] == {"base": PIN, "sources": sources}, "companion source")
    return expected


def joint(total, a, b, both, label):
    require(max(0, a + b - total) <= both <= min(a, b), label)


def check_group(g):
    require(type(g) is dict and set(g) == COUNTS | {"rows", "pools", "cycles", "histogram",
            "best", "best_full", "negative", "waiting"}, "group fields")
    n, h, no, waits = g["rows"], g["histogram"], g["negative"], g["waiting"]
    require(count(n) and type(h) is list and len(h) == 13 and all(map(count, h)) and sum(h) == n,
            "histogram length or mass")
    require(type(no) is dict and set(no) == ROLES and type(waits) is dict and set(waits) == WAIT,
            "voter labels")
    require(all(count(i) and i <= n for i in [*no.values(), *waits.values(), *(g[k] for k in COUNTS)]),
            "count domain")
    require(all(count(g[k]) and int(n > 0) <= g[k] <= n for k in ("cycles", "pools")), "distinct counts")
    require(n <= g["cycles"] * g["pools"], "unique cycle and pool pairs")
    best = max((i for i, m in enumerate(h) if m), default=None)
    require((g["best"] is None or count(g["best"])) and g["best"] == best, "best")
    full = g["best_full"]
    require(full is None or (count(full) and 8 <= full <= 12 and h[full] > 0), "best with all roles")
    require(sum(i * m for i, m in enumerate(h)) + sum(no.values()) == n * 12, "YES and NO identity")
    # For each k, the k largest YES columns must fit the recorded row totals.
    yes = sorted((n - val for val in no.values()), reverse=True)
    for k in range(1, 13):
        require(sum(yes[:k]) <= sum(min(k, i) * m for i, m in enumerate(h)), "role totals impossible")
    require(all(waits[k] <= no[k] for k in WAIT), "wait must be NO")
    require(max(0, sum(waits.values()) - 2 * n) <= g["waiting_all"] <= min(*waits.values(), sum(h[:10])),
            "three simultaneous waits")
    for pair, name in [(VETO, "both_veto_yes"), (FLOW, "smart_and_volume")]:
        a, b = [n - no[k] for k in pair]
        joint(n, a, b, g[name], name)
        require(g[name] <= sum(h[2:]), "pair requires two YES")
    verified = g["history_consistent"]
    require(g["paired_intervals"] <= g["three_prices"] <= verified and g["three_audits"] <= verified,
            "verified timing")
    joint(verified, g["paired_intervals"], g["three_audits"], g["times_present"], "all timestamps")
    actual, ceiling = g["actual_pattern"], g["timing_ceiling"]
    require(g["stored_approvals"] <= actual <= sum(h[10:]), "actual and stored")
    require((actual > 0) == (full is not None and full >= 10), "best with all roles and threshold")
    require(actual >= h[12] and actual + g["new_ceiling"] == ceiling <= min(g["both_veto_yes"], sum(h[7:])),
            "optimistic bound")
    require(g["new_ceiling"] <= min(sum(waits.values()), sum(h[7:12])), "new patterns require waits")
    require(ceiling <= min([n - no[k] for k in SEVEN] + [n - no[HOLDER] + waits[HOLDER]]),
            "seven immutable roles and holder")
    require(ceiling <= sum(h[8:]) + g["waiting_all"], "seven YES need all three waits")


def subgroup(parent, child):
    a, b = parent["rows"], child["rows"]
    require(a >= b, "group sizes")
    for k in {*COUNTS, "cycles", "pools"}:
        require(0 <= parent[k] - child[k] <= a - b, "nested count " + k)
    for k in ("negative", "waiting"):
        for role in parent[k]:
            require(0 <= parent[k][role] - child[k][role] <= a - b, "nested voter")
    require(all(j <= i for i, j in zip(parent["histogram"], child["histogram"])), "nested histogram")
    require(all(parent[k] == child[k] for k in RESULTS | {"best_full"}), "all patterns must be in all groups")


def inspect(d, index):
    require(type(d) is dict and set(d) == {"pin", "summary"} and d["pin"] == PIN, "result pin")
    s = d["summary"]
    require(type(s) is dict and set(s) == set(GROUPS) | {"start", "end", "largest_absence_seconds", "excluded"},
            "summary fields")
    bounds = [s["start"], s["end"]]
    require(all(map(count, bounds)) and bounds == PERIODS[index], "window edges")
    span = s["end"] - s["start"]
    ex = s["excluded"]
    require(type(ex) is dict and set(ex) <= EXCLUSIONS and all(map(count, ex.values())), "exclusions")
    for k in GROUPS:
        check_group(s[k])
    all_rows, high, m = [s[k] for k in GROUPS]
    subgroup(all_rows, high)
    subgroup(high, m)
    h = all_rows["histogram"]
    require(high["histogram"] == [0] * 7 + h[7:], "seven plus")
    size = m["rows"]
    require(all(m["negative"][key] == 0 for key in SEVEN) and m["both_veto_yes"] == size,
            "required roles")
    require(size >= max(0, all_rows["rows"] - sum(all_rows["negative"][k] for k in SEVEN)),
            "seven-role intersection")
    full_count = size - m["negative"][HOLDER]
    best_full = m["best_full"]
    require((best_full is None) == (full_count == 0), "full-role count")
    if full_count:
        require(full_count <= sum(m["histogram"][8:best_full + 1]), "full-role score capacity")
    actual = m["actual_pattern"]
    require(actual <= full_count <= actual + sum(m["histogram"][8:10]), "holder and ten votes")
    require(m["smart_and_volume"] <= sum(m["histogram"][9:]), "mandatory group plus both flow votes")
    gap = s["largest_absence_seconds"]
    require(count(gap) and math.ceil(span / (all_rows["rows"] + 1)) <= gap <= span, "gap")
    return {"rows": all_rows["rows"], "seven_plus": high["rows"], "seven_required": size,
            "inconsistent_histories": all_rows["rows"] - all_rows["history_consistent"],
            "gap_seconds": gap, "stored": all_rows["stored_approvals"], "actual": actual,
            "extra_hypothetical": all_rows["new_ceiling"]}


def inspect_details(details, primary, digest, i):
    require(type(details) is dict and set(details) == {"scope", "window", "period", "subsets"} and
            details["scope"] == CAUSE and details["window"] == digest and
            count(details["period"]) and details["period"] == i, "companion link")
    groups = details["subsets"]
    require(type(groups) is dict and set(groups) == set(GROUPS), "companion groups")
    m = primary["summary"][GROUPS[2]]
    full_count = m["rows"] - m["negative"][HOLDER]
    narrow = []
    for group in GROUPS:
        original = primary["summary"][group]
        n = original["rows"]
        g = groups[group]
        require(type(g) is dict and WAIT | {"counts"} <= g.keys() <= BUCKETS.keys(), "companion fields")
        for bucket, fields in g.items():
            require(type(fields) is dict and set(fields) <= BUCKETS[bucket] and
                    all(count(v) and v <= n for v in fields.values()), "companion counts")
        c = g["counts"]
        require(not n or set(c) == TOTALS, "missing companion totals")
        for key, value in {"rows": n, "full_mandatory": full_count, "complete_vote": original["actual_pattern"],
                           "additional_optimistic": original["new_ceiling"]}.items():
            require(c.get(key, 0) == value, "companion totals " + key)
        extra = c.get("additional_narrow", 0)
        triple = c.get("all_three_timed_waits", 0)
        hist = g.get("new_bound_by_number_of_missing_roles", {})
        require(sum(hist.values()) == original["new_ceiling"] and hist.get("3", 0) <= original["waiting_all"],
                "wait histogram")
        require(extra <= min(original["history_consistent"], original["new_ceiling"]), "narrow bound")
        require(triple <= original["waiting_all"], "three timed waits")
        eligible = g.get("narrow_by_role", {})
        require(extra <= sum(eligible.values()), "a new pattern needs a timed wait")
        require(max(0, sum(eligible.values()) - 2 * n) <= triple <= min(eligible.get(k, 0) for k in WAIT),
                "joint timed waits")
        if group == GROUPS[-1]:
            require(hist.get("3", 0) == original["waiting_all"] and extra >= triple, "seven mandatory and three waits")
        for role in WAIT:
            reasons = g[role]
            total = sum(reasons.values())
            require(total == original["waiting"][role], "classified waits")
            require(role == PRICE or not reasons.get("no_pair", 0), "paired spacing applies to price only")
            unresolved = reasons.get("unverified", 0)
            require(unresolved <= n - original["history_consistent"] and
                    total - unresolved <= original["history_consistent"], "history accounting")
            invalid = g.get("any_incomplete_values", {}).get(role, 0)
            require(reasons.get("invalid", 0) <= invalid <= total - unresolved, "incomplete inputs")
            candidates = sum(reasons.get(k, 0) for k in TIMING)
            require(max(0, candidates - invalid) <= eligible.get(role, 0) <=
                    min(candidates, total - unresolved - invalid), "filtered waits")
        narrow.append(extra)
    require(len(set(narrow)) == 1, "narrow vote patterns must meet seven mandatory roles")
    for large, small in zip(GROUPS, GROUPS[1:]):
        diff = primary["summary"][large]["rows"] - primary["summary"][small]["rows"]
        for key, fields in BUCKETS.items():
            for field in fields:
                require(0 <= groups[large].get(key, {}).get(field, 0) -
                        groups[small].get(key, {}).get(field, 0) <= diff, "nested companion counts")
    return narrow[0]


def run():
    frozen()
    results = []
    for i in range(5):
        name = f"window-{i}.json"
        detail_name = f"causes-{i}.json"
        if not (STUDY / name).exists():
            require(not (STUDY / detail_name).exists(), "orphan companion")
            results.append({"window": i, "status": "unpublished"})
            continue
        require(time.time() >= PERIODS[i][1] + 25, "window not closed")
        raw = read(name)
        primary = json.loads(raw, object_pairs_hook=unique)
        values = inspect(primary, i)
        if (STUDY / detail_name).exists():
            more = read(detail_name)
            values["extra_narrow"] = inspect_details(json.loads(more, object_pairs_hook=unique), primary, sha(raw), i)
            values["companion_sha256"] = sha(more)
        else:
            values["companion"] = "unpublished"
        results.append({"window": i, "status": "internally consistent", "sha256": sha(raw), **values})
    return {"design_sha256": PIN, "companion_sha256": CAUSE, "results": results, "scope": "Aggregate arithmetic only"}


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    data = run()
    print(json.dumps(data, indent=2))
    if "--complete" in sys.argv:
        require(all("companion_sha256" in item for item in data["results"]), "unpublished windows or companions")
