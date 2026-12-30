"""Independent aggregate-only PIP-44/49/57/83 checks. No application or experiment imports."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import sys

LAB = Path(__file__).resolve().parents[2]
PATHS = ("visits/window-{}.json", "visits/causes-{}.json", "gate/window-{}.json",
         "direct_gate/Split-{}.json", "direct_gate/Reason-{}.json",
         "teams/direct_split/Check-{}.json", "return_path/block-{}.json")
PREFIX = "888e04df42b022708f328509adef94d83e02248b3c4e827f687e2e8e1b7ad020"
VISIT = "44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d"
CAUSE = "3baeec50780a1fde8dcdfcb1d02ad4edbbce28c079e22a42d072e05d7b7f394c"
GATE = "088d2799e3ac075ccaf1d4465e7e7daa80a309c9ac282b01bcd7c2b71bd6c785"
COLLECT = "6ec83829f6204a34cc8aac010d00afa66accf31cafc75504238aac088127df88"
SPLIT = "c1d8e88a9f720f74f808d4c61d7855f523bc221b286ec805f31e6e9fdbcd0b0a"
REASON = "3a5d98b31d962186ef56f54a3ac158a864facbb5ab67d9c7690f0130ffa120ec"
CONTROL = "37ec0ee3e8cb34e7c5d82ca0d35bc98171b2bdf80eb5f6deed792526cd15d03c"
CHAIN = "b613c9bf82db783e38825038e8ef40b7cabac04609a8276fcc260023704165fd"
MH, MG = "mandatory_except_holder", "mandatory_except_gate"
SUB = ("all", "seven", MH)
VENUES = ("direct", "wrapped", "other_pump", "other_venue")
ROLES = dict(RUG_GUARD="rug_no", MIGRATION="migration_no", DEV_WATCHER="holder_no", POSITION_SIZER="size_no",
             LIQUIDITY_WARDEN="liquidity_no", EXIT_MANAGER="exit_no", SNIPER_EXEC="sniper_no",
             MACRO_CHIEF="gate_no")
WAIT = ("DEV_WATCHER", "TG_SCANNER", "X_SENTIMENT")
ALL = set(ROLES) | {"WHALE_TRACKER", "VOLUME_ANALYST", *WAIT}
FEES = {"before_network", "crosses_with_network", "missing_inputs", "inconsistent"}
NONADDITIVE = {"pools", "repeat_reviews", "repeated_pools", "cycles"}
QUOTE = set("skipped_safety skipped_sale skipped_account skipped_chart deferred_votes "
            "quote_unavailable other_quote_issue unknown verified_full".split())
REASONS = set("no_current conflict fewer_than_three too_short no_pair invalid unexplained unverified".split())
CAUSES = set(("positive account_circuit market_data_missing market_trend account_capacity order_limits_or_size "
              "migration skipped_safety skipped_sale skipped_account skipped_chart deferred_votes quote_unavailable "
              "quote_incomplete quote_mismatch quote_age quote_size unsupported_route price_band price_input "
              "price_recheck impact impact_missing route_and_impact platform_fee_invalid network_fee_missing "
              "immediate_loss unknown").split())
GKEYS = set(("rows first_20m first_pool rug_yes other_required_yes gate_yes seven_plus ten_plus "
             "stored_approvals route_same_any route_same_all_three route_any_no").split()) | set(ROLES.values())
ROUTE = [f"route_no_{n}" for n in range(4)]


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def keys(d, fields):
    check(type(d) is dict and set(d) == set(fields), "unexpected fields")


def number(v):
    return type(v) is int and v >= 0


def counts(d, limit=None):
    check(type(d) is dict and all(number(v) and (limit is None or v <= limit) for v in d.values()),
          "invalid integer count")


def joint(n, both, *members):
    check(max(0, sum(members) - (len(members) - 1) * n) <= both <= min(members), "impossible intersection")


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def fields(obj):
    if type(obj) is dict:
        return sum(fields(v) for v in obj.values())
    if type(obj) is list:
        return sum(map(fields, obj))
    return 1


def unique(pairs):
    doc = dict(pairs)
    check(len(pairs) == len(doc), "duplicate JSON field")
    return doc


def reject(_):
    raise ValueError("unexpected number")


def load(i):
    """Consume only the six or seven named aggregate files for a single requested index."""
    check(type(i) is int and 0 <= i < 5, "bad index")
    data, hashes = [], {}
    for pattern in PATHS[:7 if i else 6]:
        rel = pattern.format(i)
        path = LAB / rel
        check(path.is_file() and path.resolve() == path and 0 < path.stat().st_size < 2_000_000,
              "unavailable aggregate " + rel)
        raw = path.read_bytes()
        hashes[rel] = sha256(raw).hexdigest()
        data.append(json.loads(raw.decode("utf8"), object_pairs_hook=unique,
                               parse_float=reject, parse_constant=reject))
    return data, hashes


def links(i, docs, hashes):
    check(len(docs) == 6 + bool(i), "aggregate count")
    visit, cause, gate, split, reason, control = docs[:6]
    keys(visit, ("pin", "summary"))
    keys(cause, ("period", "scope", "subsets", "window"))
    keys(gate, ("collector", "counts", "index", "method", "source"))
    keys(split, ("groups", "index", "pin", "source"))
    keys(reason, ("counts", "index", "reader", "split"))
    keys(control, ("checked_public_fields", "checked_split_fields", "diagnostics", "groups", "index",
                   "operator", "operator_design", "source", "synthetic"))
    v, s = (hashes[PATHS[k].format(i)] for k in (0, 3))
    check(visit["pin"] == VISIT and cause["scope"] == CAUSE and gate["collector"] == COLLECT
          and gate["method"] == GATE and split["pin"] == control["operator_design"] == SPLIT
          and control["synthetic"] == CONTROL and reason["reader"] == REASON, "design mismatch")
    check(cause["window"] == gate["source"] == split["source"] == control["source"] == v
          and reason["split"] == control["operator"] == s, "source link mismatch")
    check(control["checked_public_fields"] == fields(visit)
          and control["checked_split_fields"] == fields(split), "field count coverage")
    ids = [cause["period"]] + [doc["index"] for doc in (gate, split, reason, control)]
    if i:
        chain = docs[-1]
        keys(chain, ("out", "period", "pin", "source"))
        ids.append(chain["period"])
        check(chain["pin"] == CHAIN and chain["source"] == v, "chain linkage")
    check(all(number(x) and x == i for x in ids), "wrong window")
    summary = visit["summary"]
    start = 1798414200 + (i - 1) * 5400 if i else 1798413000
    keys(summary, (*SUB, "start", "end", "excluded", "largest_absence_seconds"))
    check((summary["start"], summary["end"]) == (start, start + (5400 if i else 1200)), "time boundaries")
    check(number(summary["largest_absence_seconds"]), "bad gap")
    counts(summary["excluded"])


def visits(v, c):
    keys(c, SUB)
    for name in SUB:
        x, y = v[name], c[name]
        h, n, neg, waiting = x["histogram"], x["rows"], x["negative"], x["waiting"]
        fields = ("actual_pattern both_veto_yes cycles history_consistent new_ceiling paired_intervals pools rows "
                  "smart_and_volume stored_approvals three_audits three_prices times_present timing_ceiling waiting_all").split()
        keys(x, [*fields, "best", "best_full", "histogram", "negative", "waiting"])
        counts({k: x[k] for k in fields}, n)
        keys(neg, ALL)
        keys(waiting, WAIT)
        counts(neg, n)
        counts(waiting, n)
        check(bool(n) == bool(x["cycles"]) == bool(x["pools"]), "empty cohort")
        check(type(h) is list and len(h) == 13 and all(number(z) for z in h) and sum(h) == n, "vote denominator")
        check(sum(neg.values()) == sum((12 - j) * z for j, z in enumerate(h)), "12-ballot identity")
        check((x["best"] is None or number(x["best"])) and
              x["best"] == max((j for j in range(13) if h[j]), default=None), "highest vote")
        joint(n, x["smart_and_volume"], n - neg["WHALE_TRACKER"], n - neg["VOLUME_ANALYST"])
        joint(n, x["both_veto_yes"], n - neg["RUG_GUARD"], n - neg["MACRO_CHIEF"])
        joint(n, x["waiting_all"], *waiting.values())
        check(x["stored_approvals"] <= x["actual_pattern"] <= sum(h[10:]) and
              x["new_ceiling"] + x["actual_pattern"] == x["timing_ceiling"], "approval or ceiling")
        check(x["paired_intervals"] <= x["three_prices"] and x["times_present"] <= x["three_prices"], "timing")
        # The producer creates optional counters only when at least one row contributes.
        if not sum(waiting.values()):
            y.setdefault("narrow_by_role", {})
            y.setdefault("any_incomplete_values", {})
        if not x["new_ceiling"]:
            y.setdefault("new_bound_by_number_of_missing_roles", {})
        keys(y, [*WAIT, "any_incomplete_values", "narrow_by_role", "counts", "new_bound_by_number_of_missing_roles"])
        p, narrow, incomplete = y["counts"], y["narrow_by_role"], y["any_incomplete_values"]
        if not n and p == {}:
            p.update(additional_optimistic=0, additional_narrow=0, all_three_timed_waits=0,
                     complete_vote=0, full_mandatory=0, rows=0)
        keys(p, ("additional_narrow", "additional_optimistic", "all_three_timed_waits",
                 "complete_vote", "full_mandatory", "rows"))
        counts(p, n)
        for m in (narrow, incomplete):
            counts(m, n)
            check(set(m) <= set(WAIT), "unexpected wait role")
        check((p["rows"], p["additional_optimistic"], p["complete_vote"]) ==
              (n, x["new_ceiling"], x["actual_pattern"]), "wait linkage")
        check(p["additional_narrow"] <= p["additional_optimistic"] and
              p["complete_vote"] <= p["full_mandatory"], "nested bounds")
        joint(n, p["full_mandatory"], *(n - neg[k] for k in ROLES))
        check(p["all_three_timed_waits"] <= x["waiting_all"], "three timed waits")
        joint(n, p["all_three_timed_waits"], *(narrow.get(k, 0) for k in WAIT))
        best = x["best_full"]
        check(best is None or (number(best) and 8 <= best <= x["best"] and h[best] and p["full_mandatory"]),
              "mandatory maximum")
        check(bool(x["actual_pattern"]) == (best is not None and best >= 10)
              and p["full_mandatory"] <= sum(h[8:]), "qualified peak")
        joint(n, x["actual_pattern"], p["full_mandatory"], sum(h[10:]))
        for k in WAIT:
            counts(y[k], n)
            check(set(y[k]) <= REASONS and sum(y[k].values()) == waiting[k] <= neg[k], "waiting reason denominator")
            timed = sum(y[k].get(label, 0) for label in ("fewer_than_three", "too_short", "no_pair"))
            miss = incomplete.get(k, 0)
            check(miss <= waiting[k] and max(0, timed - miss) <= narrow.get(k, 0) <= min(timed, waiting[k] - miss),
                  "timing or incomplete values")
        freq = y["new_bound_by_number_of_missing_roles"]
        counts(freq, n)
        check(set(freq) <= {"1", "2", "3"} and sum(freq.values()) == p["additional_optimistic"]
              and freq.get("3", 0) <= x["waiting_all"], "missing-role partition")
    all_, seven, focus = (v[k] for k in SUB)
    check(seven["histogram"] == [0] * 7 + all_["histogram"][7:], "seven subset")
    check(not any(focus["negative"][k] for k in set(ROLES) - {"DEV_WATCHER"})
          and focus["both_veto_yes"] == focus["rows"] and
          focus["rows"] - focus["negative"]["DEV_WATCHER"] == c["all"]["counts"]["full_mandatory"],
          "mandatory membership")
    for wide, part in zip(SUB, SUB[1:]):
        a, b = v[wide], v[part]
        check(all(x >= y for x, y in zip(a["histogram"], b["histogram"])), "nested votes")
        for k in fields:
            check(0 <= a[k] - b[k] <= a["rows"] - b["rows"], "nested visit fields")
        for key in ("actual_pattern", "stored_approvals", "timing_ceiling", "new_ceiling", "best_full"):
            check(a[key] == b[key], "mandatory count drift")
        for k in ("additional_narrow", "full_mandatory"):
            check(c[wide]["counts"][k] == c[part]["counts"][k], "cohort bound drift")
        for label in ("waiting", "negative"):
            check(all(0 <= a[label][k] - b[label][k] <= a["rows"] - b["rows"] for k in b[label]), "nested roles")
        for k in WAIT:
            check(all(num <= c[wide][k].get(reason, 0) for reason, num in c[part][k].items()), "nested wait causes")


def ballot(raw):
    z = Counter(raw)
    n = raw["rows"]
    counts(raw, n)
    check(NONADDITIVE | {"rows"} <= raw.keys() <= GKEYS | NONADDITIVE | FEES | set(ROUTE)
          and (not n or GKEYS <= raw.keys()), "gate fields")
    check(bool(n) == bool(z["pools"]) == bool(z["cycles"]) and z["repeat_reviews"] == n - z["pools"]
          and z["repeated_pools"] <= min(z["pools"], z["repeat_reviews"])
          and bool(z["repeated_pools"]) == bool(z["repeat_reviews"]), "pool repeats")
    check(z["first_pool"] <= z["pools"] and z["first_pool"] <= z["first_20m"], "first marks")
    check(z["gate_yes"] + z["gate_no"] == z["rug_yes"] + z["rug_no"] == n, "vote complement")
    check(z["stored_approvals"] <= z["ten_plus"] <= z["seven_plus"]
          and z["stored_approvals"] <= min(z["other_required_yes"], z["gate_yes"]), "gate approval")
    joint(n, z["other_required_yes"], *(n - z[k] for k in ROLES.values() if k != "gate_no"))
    check(sum(z[k] for k in ROUTE) == n and z["route_any_no"] == n - z["route_no_0"]
          and sum(i * z[k] for i, k in enumerate(ROUTE)) == z["liquidity_no"] + z["sniper_no"] + z["exit_no"],
          "route negative count")
    check(z["route_same_all_three"] <= z["route_no_3"] and
          z["route_same_all_three"] <= z["route_same_any"] <= min(z["route_any_no"], z["gate_no"]),
          "message overlap")
    return z


def gate_checks(v, c, groups):
    keys(groups, (*SUB, MG, "rug_yes"))
    for name, body in groups.items():
        keys(body, ("totals", "gate_no", "by_cause", "quote_state"))
        total, negative = ballot(body["totals"]), ballot(body["gate_no"])
        causes, states = body["by_cause"], body["quote_state"]
        counts(states)
        check(set(states) <= QUOTE and sum(states.values()) == total["rows"] and set(causes) <= CAUSES,
              "quote or cause categories")
        entries = {key: ballot(value) for key, value in causes.items()}
        for key, d in entries.items():
            check(d["rows"] > 0 and d["gate_yes" if key == "positive" else "gate_no"] == d["rows"],
                  "gate cause not exclusive")
            check(sum(d[k] for k in FEES) == (d["rows"] if key == "immediate_loss" else 0), "fee split")
        for combined, parts in [(total, entries), (negative, {k: d for k, d in entries.items() if k != "positive"})]:
            check(all(sum(p[k] for p in parts.values()) == combined[k] for k in GKEYS | set(ROUTE) | FEES),
                  "gate component totals")
            for k in ("pools", "cycles"):
                check(max((p[k] for p in parts.values()), default=0) <= combined[k] <= sum(p[k] for p in parts.values()),
                      "gate distinct-count bounds")
        if name in SUB:
            src = v[name]
            check(all(src[k] == total[k] for k in ("rows", "cycles", "pools", "stored_approvals"))
                  and total["seven_plus"] == sum(src["histogram"][7:])
                  and total["ten_plus"] == sum(src["histogram"][10:]), "gate and visit linkage")
            check(all(src["negative"][k] == total[value] for k, value in ROLES.items()), "mandatory vote mismatch")
            check(entries.get("positive", Counter())["rug_yes"] == src["both_veto_yes"], "veto pair linkage")
        if name != "all":
            sup = groups["all"]
            check(all(v <= sup["quote_state"].get(k, 0) for k, v in states.items()), "subgroup quote states")
            for k, part in entries.items():
                check(all(x <= sup["by_cause"].get(k, {}).get(key, 0) for key, x in part.items()),
                      "subgroup cause counts")
    entire, seven, holder, exc, rug = (Counter(groups[k]["totals"]) for k in (*SUB, MG, "rug_yes"))
    check(entire["first_pool"] == entire["pools"] and not holder["gate_no"]
          and exc["other_required_yes"] == exc["rows"] == entire["other_required_yes"]
          and exc["gate_yes"] == holder["other_required_yes"] == c["all"]["counts"]["full_mandatory"]
          and rug["rows"] == rug["rug_yes"] == entire["rug_yes"] and rug["gate_yes"] == v["all"]["both_veto_yes"]
          and exc["seven_plus"] == exc["rows"], "additional gate subsets")
    for k, data in groups["all"]["by_cause"].items():
        for cohort, col in (("rug_yes", "rug_yes"), (MG, "other_required_yes"), ("seven", "seven_plus")):
            check(data[col] == groups[cohort]["by_cause"].get(k, {}).get("rows", 0), "gate cause intersections")


def venue_checks(v, c, split, reason, control):
    keys(split, VENUES)
    keys(control["diagnostics"], VENUES)
    check(digest(control["groups"]) == digest(split), "independent venue split")
    check(number(control["checked_public_fields"]) and control["checked_public_fields"] > 0
          and number(control["checked_split_fields"]) and control["checked_split_fields"] > 0, "split coverage")
    for category, z in split.items():
        n, yes, extra = z["reviews"], z["yes"], control["diagnostics"][category]
        keys(z, "approvals best both_flow both_risk bound clean mandatory migration pools reviews ten yes".split())
        keys(yes, ALL)
        keys(extra, "clean_and_bound first first_approved first_bound first_clean repeats ten_and_mandatory".split())
        counts({k: a for k, a in z.items() if k not in ("yes", "best")}, n)
        counts(extra, n)
        counts(yes, n)
        check(number(z["best"]) and z["best"] <= 12 and z["best"] <= sum(yes.values()) <= n * z["best"]
              and bool(n) == bool(z["pools"]) and bool(z["ten"]) == (z["best"] >= 10), "venue vote bounds")
        check(z["migration"] == yes["MIGRATION"], "migration vote mismatch")
        joint(n, z["both_flow"], yes["WHALE_TRACKER"], yes["VOLUME_ANALYST"])
        joint(n, z["both_risk"], yes["RUG_GUARD"], yes["MACRO_CHIEF"])
        joint(n, z["mandatory"], *(yes[k] for k in ROLES))
        joint(n, extra["clean_and_bound"], z["clean"], z["bound"])
        joint(n, extra["ten_and_mandatory"], z["ten"], z["mandatory"])
        check(z["approvals"] <= extra["ten_and_mandatory"] and z["mandatory"] <= z["both_risk"]
              and extra["first"] == z["pools"] == n - extra["repeats"], "venue first or approval")
        for k in ("clean", "bound", "approved"):
            joint(n, extra["first_" + k], extra["first"], z["approvals" if k == "approved" else k])
    tally = lambda k: sum(x[k] for x in split.values())
    check(max(x["best"] for x in split.values()) == (v["best"] or 0) and tally("ten") == sum(v["histogram"][10:])
          and tally("mandatory") == c["counts"]["full_mandatory"]
          and sum(x["ten_and_mandatory"] for x in control["diagnostics"].values()) == v["actual_pattern"],
          "venue peaks or mandatory totals")
    for target, key in (("reviews", "rows"), ("pools", "pools"), ("clean", "history_consistent"),
                        ("approvals", "stored_approvals"), ("both_risk", "both_veto_yes"),
                        ("both_flow", "smart_and_volume")):
        check(tally(target) == v[key], "venue total mismatch")
    check(all(sum(x["yes"][role] for x in split.values()) == v["rows"] - n for role, n in v["negative"].items()),
          "venue vote reconciliation")
    direct = split["direct"]
    keys(reason, ("different", "verified", "rows", "only_size"))
    counts(reason, direct["reviews"])
    check(reason["rows"] == direct["reviews"] and reason["verified"] == direct["migration"] and
          reason["verified"] + reason["different"] <= reason["rows"], "direct migration categories")
    joint(reason["rows"], reason["only_size"], direct["yes"]["POSITION_SIZER"],
          *(reason["rows"] - y for key, y in direct["yes"].items() if key != "POSITION_SIZER"))


def followup(v, out):
    keys(out, "checked extra_slots focus others unverified_or_no_time".split())
    counts({k: out[k] for k in ("checked", "extra_slots", "unverified_or_no_time")})
    check(out["checked"] == v["all"]["rows"] and out["extra_slots"] == 2 * out["focus"]["starts"],
          "follow-up sample or load")
    for group, available in (("focus", v[MH]["rows"]), ("others", out["checked"] - v[MH]["rows"])):
        y = out[group]
        keys(y, ("actual_pattern all_history any_chain approval first_available other_mandatory "
                 "overlap pools reappeared starts strict_chain veto_return").split())
        counts(y, available)
        check(y["starts"] + y["overlap"] <= available and bool(y["pools"]) == bool(y["starts"])
              and y["pools"] <= y["starts"], "follow-up eligibility")
        check(y["strict_chain"] <= y["any_chain"] <= y["first_available"] <= y["reappeared"] <= y["starts"],
              "follow-up chronology")
        check(y["approval"] <= y["actual_pattern"] <= y["other_mandatory"] <= y["strict_chain"]
              and y["all_history"] <= y["strict_chain"] and y["veto_return"] + y["other_mandatory"] <= y["strict_chain"],
              "terminal votes")
    check(sum(out[k]["starts"] + out[k]["overlap"] for k in ("focus", "others"))
          + out["unverified_or_no_time"] <= out["checked"], "follow-up population")


def verify(i, docs, hashes):
    links(i, docs, hashes)
    v, c, g, s, r, ctrl = docs[:6]
    v, c = v["summary"], c["subsets"]
    visits(v, c)
    gate_checks(v, c, g["counts"])
    venue_checks(v["all"], c["all"], s["groups"], r["counts"], ctrl)
    if i:
        followup(v, docs[6]["out"])
    return v, c, g["counts"], s["groups"], r["counts"], ctrl["diagnostics"], docs[6]["out"] if i else None


def merge(ds):
    combined = Counter()
    for item in ds:
        combined.update(item)
    return dict(sorted(combined.items()))


def peak(xs):
    return max((x for x in xs if x is not None), default=None)


def summarize(windows):
    """Descriptive row sums only. No unique pool total, trade inference or cross-window gap estimate."""
    v, c, g, split, reason, extra, chain = zip(*windows)
    main = [w["all"] for w in v]
    count = lambda k: sum(w[k] for w in main)
    first = lambda group: sum(x[group]["totals"].get("first_20m", 0) for x in g)
    negatives = lambda group: merge({k: d["rows"] for k, d in x[group]["by_cause"].items()
                                     if k != "positive"} for x in g)
    counts = merge(x["all"]["counts"] for x in c)
    hist = [sum(a) for a in zip(*(w["histogram"] for w in main))]
    waits = {k: dict(recorded=sum(w["waiting"][k] for w in main),
                     reasons=merge(x["all"][k] for x in c),
                     incomplete=sum(x["all"]["any_incomplete_values"].get(k, 0) for x in c),
                     timed=sum(x["all"]["narrow_by_role"].get(k, 0) for x in c)) for k in WAIT}
    markets = {}
    for market in VENUES:
        members = [s[market] for s in split]
        z = merge({k: val for k, val in s.items() if k not in ("yes", "best", "pools")} for s in members)
        z["pool_periods"] = sum(x["pools"] for x in members)
        z["best"] = peak(x["best"] for x in members if x["reviews"])
        z["first_approvals"] = sum(x[market]["first_approved"] for x in extra)
        markets[market] = z
    direct = merge(reason)
    direct["unclassified"] = direct["rows"] - direct["different"] - direct["verified"]
    gate = dict(no=sum(x["all"]["gate_no"]["rows"] for x in g),
                no_causes=negatives("all"), no_causes_seven=negatives("seven"),
                no_other_seven_required_yes=sum(x[MG]["gate_no"]["rows"] for x in g),
                no_with_rug_yes=sum(x["rug_yes"]["gate_no"]["rows"] for x in g),
                quote_states=merge(x["all"]["quote_state"] for x in g),
                route_same_all_three=sum(x["all"]["gate_no"].get("route_same_all_three", 0) for x in g),
                fees=merge({k: z for k, z in x["all"]["totals"].items() if k in FEES} for x in g),
                marked_20m=first("all"), marked_seven=first("seven"), marked_except_holder=first(MH))
    outcome = dict(reviews=count("rows"), pool_periods=count("pools"), repeats=count("rows") - count("pools"),
                   best=peak(w["best"] for w in main), best_full=peak(w["best_full"] for w in main),
                   votes_0_to_12=hist, seven_plus=sum(hist[7:]), ten_plus=sum(hist[10:]),
                   both_risk_yes=count("both_veto_yes"), mandatory_except_holder=sum(x[MH]["rows"] for x in v),
                   mandatory_eight=counts["full_mandatory"], actual_pattern=count("actual_pattern"),
                   stored_approvals=count("stored_approvals"), history_consistent=count("history_consistent"),
                   waiting=waits, all_three_wait=count("waiting_all"), all_three_timed=counts["all_three_timed_waits"],
                   additional_optimistic=count("new_ceiling"), additional_narrow=counts["additional_narrow"],
                   optimistic_by_waiting_count=merge(x["all"]["new_bound_by_number_of_missing_roles"] for x in c),
                   excluded=merge(w["excluded"] for w in v),
                   largest_within_window_gap_s=max(w["largest_absence_seconds"] for w in v),
                   gate=gate, venues=markets, direct_migration=direct)
    outcome["seven_waiting"] = {k: dict(recorded=sum(w["seven"]["waiting"][k] for w in v),
                                       timed=sum(x["seven"]["narrow_by_role"].get(k, 0) for x in c),
                                       reasons=merge(x["seven"][k] for x in c)) for k in WAIT}
    outcome["seven_all_three_wait"] = sum(w["seven"]["waiting_all"] for w in v)
    if any(chain):
        check(all(chain), "mixed scopes")
        follow = dict(checked=sum(x["checked"] for x in chain), extra_slots=sum(x["extra_slots"] for x in chain),
                      unverified_or_no_time=sum(x["unverified_or_no_time"] for x in chain))
        for cohort in ("focus", "others"):
            ans = merge(x[cohort] for x in chain)
            ans["pool_periods"] = ans.pop("pools")
            follow[cohort] = ans
        outcome["followup"] = follow
    return outcome


def run(n, expect=None, show_manifest=False):
    check(type(n) is int and n in (3, 4, 5), "N must be 3, 4 or 5")
    manifest, raw = {}, []
    for i in range(n):
        docs, hashes = load(i)
        manifest.update(hashes)
        if i == 2:
            check(digest(manifest) == PREFIX, "first three releases changed")
        try:
            raw.append(verify(i, docs, hashes))
        except ValueError as e:
            raise ValueError(f"window {i} {e}") from e
    stamp = digest(manifest)
    check(expect is None or expect == stamp, "aggregate manifest changed")
    periods = [summarize([window]) for window in raw]
    report = dict(N=n, aggregate_files=len(manifest), manifest_sha256=stamp, prior_windows_0_to_2_pinned=True,
                  external_manifest_checked=expect is not None, initial=periods[0], later_windows=list(range(1, n)),
                  later_descriptive=summarize(raw[1:]))
    report["by_window"] = []
    for i, q in enumerate(periods):
        d = {k: q[k] for k in ("reviews", "pool_periods", "best", "seven_plus", "mandatory_except_holder",
                               "mandatory_eight", "stored_approvals", "additional_optimistic", "additional_narrow")}
        d.update(index=i, gate_no=q["gate"]["no"], direct=q["direct_migration"],
                 strict_focus=q["followup"]["focus"]["strict_chain"] if i else None,
                 focus_starts=q["followup"]["focus"]["starts"] if i else None)
        report["by_window"].append(d)
    if show_manifest:
        report["files"] = manifest
    return report


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("N", type=int, choices=(3, 4, 5))
    ap.add_argument("--expect", help="recheck a separately recorded manifest SHA-256")
    ap.add_argument("--manifest", action="store_true", help="also list hashes by input filename")
    args = ap.parse_args()
    try:
        print(json.dumps(run(args.N, args.expect, args.manifest), sort_keys=True, indent=2))
    except (ValueError, TypeError, KeyError, OSError, IndexError) as ex:
        print("Invalid or missing release.", str(ex) if type(ex) is ValueError else type(ex).__name__, file=sys.stderr)
        sys.exit(1)
