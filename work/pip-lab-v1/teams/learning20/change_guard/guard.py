"""Offline revision chronology. Pins are independent inputs, never self-issued here."""
import hashlib
import json
import re


def digest(value):
    raw = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def timestamp(value):
    return type(value) is int and 0 < value <= 253402300799


def eligible_time(ts, freeze):
    return timestamp(ts) and timestamp(freeze) and ts > freeze


def token(value):
    return type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", value)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fields(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys.split()), "schema")


def check(history, plan, register, pins):
    for key, doc in zip(("history", "plan", "register"), (history, plan, register), strict=True):
        require(digest(doc) == pins[key], key + "_changed")
    require(type(history) is list and history, "no_history")
    fields(plan, "run rule replaces change author frozen windows")
    fields(register, "plan reviewer recorded rows")
    require(plan["replaces"] == pins["history"] and register["plan"] == pins["plan"], "lineage")
    require(type(plan["change"]) is str and plan["change"].strip(), "missing_change")
    require(token(plan["author"]) and token(register["reviewer"]) and
            register["reviewer"] != plan["author"], "reviewer")

    runs, rules, seen = set(), set(), set()
    previous = 0
    for old in history:
        fields(old, "run rule status known_through events")
        require(old["status"] in ("failed", "held"), "original_status")
        known = old["known_through"]
        require(timestamp(known) and known >= previous, "history_time")
        previous = known
        require(type(old["events"]) is list and all(map(token, old["events"])), "history_events")
        seen.update(old["events"])
        runs.add(old["run"])
        rules.add(old["rule"])
    require(len(runs) == len(history) and plan["run"] not in runs and
            all(map(token, runs | {plan["run"]})), "run_identity")
    require(plan["rule"] not in rules and
            all(re.fullmatch("[0-9a-f]{64}", r) for r in rules | {plan["rule"]}), "rule_identity")
    freeze = plan["frozen"]
    require(eligible_time(freeze, previous), "freeze_after_exposure")
    periods = plan["windows"]
    require(type(periods) is list and len(periods) == 2, "window_count")
    previous = freeze
    for period in periods:
        require(type(period) is list and len(period) == 2, "window_schema")
        start, end = period
        require(eligible_time(start, previous) and eligible_time(end, start), "window_order")
        previous = end
    require(eligible_time(register["recorded"], previous), "partial_window")
    require(type(register["rows"]) is list, "row_schema")
    counts = [0, 0]
    previous = freeze
    for row in register["rows"]:
        fields(row, "event inputs_known decision settled net_micro_usd")
        event, decision, settled = row["event"], row["decision"], row["settled"]
        require(token(event) and event not in seen, "reused_event")
        seen.add(event)
        require(eligible_time(decision, previous), "old_or_overlapping")
        require(eligible_time(decision, row["inputs_known"]), "unavailable_inputs")
        require(eligible_time(settled, decision) and type(row["net_micro_usd"]) is int,
                "unresolved_sale")
        i = int(decision >= periods[1][0])
        require(periods[i][0] <= decision < settled <= periods[i][1], "outside_window")
        counts[i] += 1
        previous = settled
    require(min(counts) >= 100, "thin_sample")
    return counts


def inspect_revision(history, plan, register, pins):
    """No promotion path. The procedure checks records, never profitability."""
    try:
        counts = check(history, plan, register, pins)
    except (ValueError, TypeError, KeyError) as exc:
        return {"state": "hold", "reason": str(exc), "promotion": False}
    return {"state": "chronology_only", "sales": counts, "promotion": False}
