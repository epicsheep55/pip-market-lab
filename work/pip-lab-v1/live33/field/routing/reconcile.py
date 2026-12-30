"""Only public classifier codes and sanitized operator receipts are consumed."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parent
OP = ROOT.parents[1] / "operator"
CLASS = ROOT.parents[1] / "route_class" / "classify.py"
PIN = "bfa8c688bc781869899a053ff5a830123b7a8d13e5554c9b452a98dc61801e36"
FIRST = "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517"
SCREEN = "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d"
WINDOW = tuple(range(17738, 17750))
SKIP = frozenset(("safety", "recency", "account", "chart", "deferral", "setup", "no_reader"))
HTTP = {side + suffix for side in ("entry", "exit")
        for suffix in ("_http", "_http_400", "_rate_limit")}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "duplicate field")
        result[key] = value
    return result


def read(path, digest):
    data = path.read_bytes()
    need(sha256(data).hexdigest() == digest, "receipt changed")
    return json.loads(data, object_pairs_hook=unique)


def allowed_codes():
    need(sha256(CLASS.read_bytes()).hexdigest() == PIN, "classifier changed")
    module = run_path(str(CLASS))
    classify = module["classify"]
    literal = {classify(s) for s in module["_EXACT"]}
    bypass = {classify(s) for s in module["_EXACT"]
              if s.startswith(("Quote skipped ", "Quote deferred "))}
    need(bypass == SKIP and classify("Two-way quote checked") == "complete", "skip vocabulary")
    dynamic = {kind for _, _, kind in module["_IMPACT"]}
    return literal | dynamic | {"entry_http", "exit_http", "unknown"}


CODES = allowed_codes()


def count(value, limit=3):
    need(type(value) is int and 0 <= value <= limit, "invalid count")
    return value


def timestamp(value):
    need(type(value) in (int, float) and 0 < value < 253402300800, "invalid time")
    return value


def totals(screen):
    c = screen["counts"]
    n = count(c["candidates"])
    requested, complete = count(c["requested"], n), count(c["complete"], n)
    skipped, failed = count(screen["skipped"], n), count(screen["failed"], n)
    need(requested + skipped == n and failed + complete == requested, "candidate counts")
    deadline = count(c["fresh_until_ms"], 253402300800000)
    now = count(c["now_ms"], 253402300800000)
    need(now > 0 and bool(deadline) == bool(complete), "deadline or sample")
    need(type(c["risk_outage"]) is bool, "risk flag")
    if c["reports"] is None:
        need(c["omissions"] is None, "report denominator")
    else:
        need(count(c["reports"], n) + count(c["omissions"], n) == n, "report count")
    return dict(candidates=n, skipped=skipped, requested=requested, failed=failed, complete=complete)


def check_first(first, screen):
    need(type(first["cycle"]) is int and first["cycle"] == screen["cycle"] == WINDOW[0],
         "first cycle mismatch")
    need(timestamp(first["published"]) == timestamp(screen["at"]) <= timestamp(first["at"]),
         "first publication mismatch")
    need(totals(first) == totals(screen), "first totals mismatch")
    for key in ("reports", "omissions", "risk_outage", "fresh_until_ms", "workers", "holds"):
        a, b = first["counts"][key], screen["counts"][key]
        need(type(a) is type(b) and a == b, "first common field mismatch")
    row = screen["row_counts"]
    n = first["counts"]["candidates"]
    need(first["vote_counts"] == [12] * n and row["ballots"] == 12*n
         and count(first["approved"], n) == count(row["approved"], n), "first review mismatch")
    # The independent read clocks can differ. Publication identifies the first slot.
    return totals(first)


def reconcile(screen):
    figures = totals(screen)
    c, r, labels = screen["counts"], screen["row_counts"], screen["label_totals"]
    n, complete = figures["candidates"], figures["complete"]
    need(type(labels) is dict and set(labels) <= CODES, "unrecognized label key")
    need(all(count(x, n) > 0 for x in labels.values()) and sum(labels.values()) == n,
         "label total does not match candidates")
    known_skips = sum(labels.get(key, 0) for key in SKIP)
    unknown = labels.get("unknown", 0)
    known_failed = sum(x for key, x in labels.items() if key not in SKIP | {"complete", "unknown"})
    unmatched_skips = figures["skipped"] - known_skips
    unmatched_fails = figures["failed"] - known_failed
    need(labels.get("complete", 0) == complete, "label and complete count")
    need(min(unmatched_skips, unmatched_fails) >= 0 and unmatched_skips + unmatched_fails == unknown,
         "skip/failure conflict")
    matched = count(r.get("matched", 0), n)
    need(matched + count(r.get("unmatched", 0), n) == n, "unreconciled evidence")
    now, until = c["now_ms"], c["fresh_until_ms"]
    fresh = count(r.get("fresh_rows", 0), min(matched, complete))
    need(timestamp(screen["at"]) * 1000 <= now, "read predates publication")
    if complete:
        # now is rounded up and until down. A one-millisecond gap is inconclusive.
        if now <= until and matched == n:
            need(fresh > 0, "missing fresh receipt")
        if now - until >= 2:
            need(fresh == 0, "expired receipt marked fresh")
    risk_yes = count(r.get("RUG_GUARD", 0), matched)
    migration_yes = count(r.get("MIGRATION", 0), matched)
    reports = c["reports"]
    safety = labels.get("safety", 0)
    # Fréchet bounds within the screen. No assumption about which rows align.
    group = [safety, matched - risk_yes, migration_yes]
    if reports is not None:
        group.append(reports)
    lower = max(0, sum(group) - (len(group)-1)*n) if reports is not None else 0

    figures.update(fresh_matched=fresh, unmatched=n-matched, safety=safety,
                   reports=reports or 0, unreported_denominator=int(reports is None),
                   risk_outage_slots=int(c["risk_outage"]), migration_yes=migration_yes,
                   rug_guard_yes=risk_yes, reports_safety_migration_no_rug_lower=lower,
                   reports_safety_migration_no_rug_upper=min(group), unknown=unknown,
                   known_http=sum(labels.get(key, 0) for key in HTTP),
                   unresolved_skips=unmatched_skips, unresolved_failures=unmatched_fails,
                   mismatched_projection=int(screen["projected"] is not True))
    return figures


def aggregate(first, screens):
    need(screens and screens[0]["cycle"] == WINDOW[0], "missing first screen")
    first_counts = check_first(first, screens[0])
    last_cycle, last_publication = 0, 0
    labels, counts, slots = Counter(), Counter(), {}
    for screen in screens:
        cycle, at = screen["cycle"], timestamp(screen["at"])
        need(type(cycle) is int and cycle in WINDOW and cycle > last_cycle and at > last_publication,
             "duplicate, outside-window or reversed publication")
        last_cycle, last_publication = cycle, at
        data = reconcile(screen)
        counts.update(data)
        labels.update(screen["label_totals"])
        slots[str(cycle)] = {k:data[k] for k in
                             ("candidates","skipped","requested","failed","complete","fresh_matched")}
    blockers = {k:v for k,v in labels.items() if k not in ("unknown", "complete")}
    peak = max(blockers.values(), default=0)
    return dict(first=first_counts, slot_count=len(screens),
                missing=[i for i in WINDOW if str(i) not in slots],
                slots=slots, labels=dict(labels), totals=dict(counts),
                leading_observed=sorted(k for k,v in blockers.items() if v == peak))


def initial():
    first, screen = read(OP / "First.json", FIRST), read(OP / "screens/17738.json", SCREEN)
    return first, screen
