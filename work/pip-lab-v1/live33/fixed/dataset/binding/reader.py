"""Offline binding of a single public-only comparison. Input bytes, no paths or callbacks."""
from collections import Counter
from hashlib import sha256
import json
import re


_FILES = ("Research.json", "Round1.json", "Round2.json", "Round3.json", "Observations.json", "Detail.json")
_SCHEDULE = "ABBA" "BAAB" "ABBA"
_TRIAL = "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"
_PINS = {
    "discover": "97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c",
    "safety": "ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9",
    "observe": "6a56de246f8459e4e9c18c816b0e314fae08a356cba31c6ae30113f6478152c8",
    "route": "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
    "collector": "205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e"}
_READERS = {
    "protocol/Protocol.md": "281ac7f9d9c6f324f4a55b1232d7e61abae8be82e54e243eca23ed114fd8990e",
    "protocol/accounting.py": "b13c277427fdc65104757c73e97dcca73a6952ba658a812042a06901dc569b27",
    "protocol/controls/schedule.py": "9408ecd6d75b312162c55033071310a511de578f2779dda077fc3d3a0634ecb5",
    "field/Reader.json": "d37b473fd023109d026b9367e06cf1a187029720e147f920bc1a8216aa9f050c",
    "field/Input.md": "df043901da583a5d554d22694fd082801c707935f41c1fa702aa0e99583e32c2",
    "field/second.py": "122e9a2582f5bfbbe4df505e6b0c2a7ea1fcbf6ddee7b5e40557caeb270262fa",
    "field/controls/adapter.py": "e800db6c042e01de5c5e66d69a2fe6b5db969048e71b89db62ac57c61c3a9287"}
_LIMITS = dict(listing=2, dex_quotes=6, gecko_lists=2, rug=3, sales=3, price=1,
               mint=1, migration=3, entry=3, sale=3, macro=2)
_GUARD = {"provider_suspended", "scope_or_time", "malformed", "envelope", "headers"}
# The sales adapter retains no large-buyer, creator-history, social or buyer-mix evidence.
_ABSENT_INPUTS = ("WHALE_TRACKER", "DEV_WATCHER", "TG_SCANNER", "X_SENTIMENT", "VOLUME_ANALYST")
_INTERRUPTS = {"time", "unresolved_", "unresolved_discovery", "unresolved_safety",
               "unresolved_observations", "unresolved_pricing", "unresolved_review"}
_HALTS = _INTERRUPTS | {"guard_closed", "unknown_screen", "unknown_original_rank", "window_closed"}
_KNOWN = {"entry_refused", "sale_refused", "invalid", "expired", "timeout"}
_HEAD = set("method bps amount event reason".split())
_EXTRA = set("begin_us buy_us sale_us finish_us batch_us pair_us minimum exact_lot checks_ok fresh_now".split())
_DELTA = {"begin_ns", "finish_ns", "review_ns"}
_DETAIL = {"position", "slot", "measures", "dispatches"}
_LEG = set("amount nominal minimum dispatch_us dispatch_ns receipt_us receipt_ns".split())
_REASONS = set(("""
    unknown aborted unsupported invalid expired timeout cooldown rate_limit http unavailable
    stale_or_invalid malformed split_refused wrong_pool route_refused amount_mismatch impact
    price_band preflight market_expired clock batch_elapsed pair_elapsed rate_changed check_failed
    account chart deferral impact_unknown invalid_input no_reader pair_expired pair_mismatch
    pair_missing pair_time quantity_missing rate_invalid reader_error recency safety setup size_changed
""").split()) | {side + "_" + code for side in ("entry", "exit") for code in """
    asset_or_amount bridge bridge_impact cooldown direct_required estimate_impact expired_or_missing
    fee_invalid http http_400 impact impact_unknown intermediate invalid_amount malformed market_expired
    preview_inputs preview_invalid preview_price preview_refused rate_limit response route_inconsistent
    route_refused setup slippage split_refused stale_or_invalid timeout unavailable unexpected_fields
    wrong_pool""".split()} | {
        side + "_" + edge + "_" + code for side in ("entry", "exit") for edge in ("candidate", "bridge")
        for code in ("bad_bps", "alternatives3", "alternatives_other", "both3", "both_other", "malformed", "unknown")}


class _Invalid(Exception):
    pass


def _require(ok, code):
    if not ok:
        raise _Invalid(code)


def _integer(n, low=0, high=2**64-1):
    return type(n) is int and low <= n <= high


def _wall(n):
    return _integer(n, 1, 2**63-1)


def _fields(item, keys):
    return type(item) is dict and all(type(k) is str for k in item) and item.keys() == set(keys)


def _array(items, n):
    return type(items) is list and len(items) <= n


def _digest(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def _raw(obj):
    return (json.dumps(obj, indent=1, ensure_ascii=True, sort_keys=True, allow_nan=False)+"\n").encode("ascii")


def _parse(raw):
    def unique(pairs):
        result = dict(pairs)
        _require(len(result) == len(pairs), "duplicate_keys")
        return result
    parsed = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
    _require(type(parsed) is dict and _raw(parsed) == raw, "serialization")
    return parsed


def _register(research, release):
    _require(type(release) is dict and all(_digest(release.get(k)) for k in ("code", "plan")), "release")
    reference = dict(mode="live", execution="real", risk_mode="fixed", cash=10., equity=10., budget=10.,
                     connected=False, armed=False, authorized=False, pending=False, funded=False, stale=[],
                     reference_only=True, positions=[], halt_until=0, protective_stops_active=False)
    sizing = dict(reference, cash=7.4, equity=8., capital=8., capital_exact="8.00", funded=True,
                  risk_mode="balance_no_pause", halt_policy="no_pause")
    template = dict(trial=_TRIAL, code=release["code"], plan=release["plan"], pins=_PINS, readers=_READERS,
                    prior_last_scan=17769, scheduled=list(_SCHEDULE), study="public-only reference 1", first=1,
                    profile=reference, synthetic_sizing=sizing, network_retries=0, scope="no wallet, no fees, no signing")
    _require(release == template and _raw(release) == _raw(template), "release")
    stamp = research.get("sealed_us")
    _require(_wall(stamp), "registration_clock")
    lo, hi = stamp+5_000_000, stamp+1_805_000_000
    _require(_wall(hi) and _raw(research) == _raw(dict(template, sealed_us=stamp, start_us=lo, until_us=hi)),
             "registration")
    return lo, hi


def _envelope(files, release, seals):
    _require(_fields(files, _FILES) and all(type(v) is bytes and 2 <= len(v) <= 512_000
                                           for v in files.values()), "inventory")
    hashes = {k: sha256(files[k]).hexdigest() for k in _FILES}
    if seals is not None:
        _require(_fields(seals, _FILES) and all(_digest(v) for v in seals.values()) and seals == hashes,
                 "external_seals")
    lo, hi = _register(_parse(files[_FILES[0]]), release)
    obs, d = (_parse(files[k]) for k in _FILES[-2:])
    _require(_fields(obs, ("start_us", "until_us", "cycles")) and _wall(obs["start_us"])
             and _wall(obs["until_us"]) and (lo, hi) == (obs["start_us"], obs["until_us"])
             and _array(obs["cycles"], 12) and len(obs["cycles"]) == 12, "observations")
    _require(_fields(d, "terminal halt screens diagnostics details requests counts statuses guard problems scope authorization".split())
             and d["scope"] == "Anonymous reference cases only" and d["authorization"] is False
             and _array(d["screens"], 12) and _array(d["diagnostics"], 36)
             and _array(d["details"], 36) and _array(d["requests"], 84), "detail")
    halt = d["halt"]
    _require(halt is None or (_fields(halt, ("position", "reason")) and _integer(halt["position"], 1, 12)
             and halt["reason"] in _HALTS), "halt")
    stop = halt["position"] if halt else 13
    for i, end in enumerate((4, 8, 12), 1):
        expected = dict(previous=hashes[_FILES[i-1]], cycles=obs["cycles"][end-4:end],
                        requests=[r for r in d["requests"] if end-4 < r["position"] <= end],
                        halt=halt if stop <= end else None)
        # This is an exact comparison, including the producer's ASCII indentation and final LF.
        _require(files[_FILES[i]] == _raw(expected), "round")
    _require(d["terminal"] == hashes["Round3.json"], "terminal")
    return lo, hi, obs["cycles"], d, hashes


def _traffic(d, stop, reason):
    calls = {}
    previous = (0, 0, 0)
    for r in d["requests"]:
        _require(_fields(r, ("position", "slot", "kind", "us", "ns")) and _wall(r["us"])
                 and _integer(r["ns"]) and _integer(r["position"], 1, min(12, stop)), "request_shape")
        p, slot, kind = r["position"], r["slot"], r["kind"]
        _require(kind in ("price", "entry", "sale") and _integer(slot, 0, 3) and (slot == 0) == (kind == "price")
                 and (p < stop or reason == "guard_closed" or reason in _INTERRUPTS), "request_slot")
        key = (p, slot, int(kind == "sale"))
        _require(key > previous, "request_order")
        previous = key
        calls.setdefault((p,slot), []).append(r)
    return calls


def _counters(d, positions):
    counts, statuses, problems, guard = (d[k] for k in ("counts", "statuses", "problems", "guard"))
    _require(all(type(v) is dict and all(_integer(n, 1, 372) for n in v.values())
                 for v in (counts, statuses, problems, guard)), "counts")
    _require(counts.keys() <= _LIMITS.keys() and sum(counts.values()) <= 372
             and all(n <= _LIMITS[k]*positions for k,n in counts.items()) and guard.keys() <= _GUARD,
             "counter_codes")
    calls = Counter(r["kind"] for r in d["requests"])
    _require(all(counts.get(k, 0) == calls[k] for k in ("price", "entry", "sale")), "dispatch_totals")
    states = Counter()
    for tag, n in statuses.items():
        kind, _, code = tag.rpartition("_")
        _require(kind in counts and (code == "transport" or re.fullmatch("[1-5][0-9]{2}", code)),
                 "status_code")
        states[kind] += n
        if code in ("401", "403", "418", "429", "451"):
            _require(d["halt"] is not None, "suspended_without_halt")
    permitted = {k+s for k in counts for s in ("_timeout", "_network")}
    permitted |= {k+s for k in ("price", "mint") for s in ("_date_future", "_date_invalid")}
    _require(problems.keys() <= permitted, "problem_code")
    for kind in ("mint", "price"):
        _require(sum(problems.get(kind+k, 0) for k in ("_date_future", "_date_invalid"))
                 <= statuses.get(kind+"_200", 0), "problem_dates")
    for k, n in counts.items():
        _require(states[k] <= n and statuses.get(k+"_transport", 0)
                 == problems.get(k+"_timeout", 0) + problems.get(k+"_network", 0), "status_count")
    # Cancellation while awaiting a response can leave a dispatch with no status.
    return sum(counts.values()) - sum(states.values())


def _identity(row, seen):
    _require(_fields(row, "slot coin pool selected started preflight amount attempt".split())
             and _integer(row["slot"], 1, 3) and row["selected"] is True and row["started"] is False
             and (row["preflight"] is None or type(row["preflight"]) is bool)
             and _integer(row["amount"]) and row["amount"] in (500000,750000), "row")
    repeated = row["coin"] in seen["coin"]
    for name in ("coin", "pool"):
        v = row[name]
        _require(_integer(v, 1, len(seen[name])+1), "ordinal")
        seen[name].add(v)
    _require(not repeated or (row["preflight"] is None and row["attempt"] is None), "repeat_row")
    return repeated


def _pair(row, rec, calls, rescue):
    a, measures = row["attempt"], rec["measures"]
    _require(_fields(a, _HEAD|_EXTRA) and a["reason"] == "observed" and a["exact_lot"] is True
             and type(a["checks_ok"]) is bool and type(a["fresh_now"]) is bool
             and (not a["fresh_now"] or a["checks_ok"]) and (not rescue or not a["checks_ok"])
             and all(_wall(a[k]) for k in ("begin_us", "buy_us", "sale_us", "finish_us"))
             and all(_integer(a[k]) for k in ("pair_us", "batch_us")) and _integer(a["minimum"], 1),
             "pair_record")
    _require(_fields(rec, _DETAIL | _DELTA | {"entry_bps", "sale_bps"}) and len(calls) == 2
             and _fields(measures, ("entry", "sale")), "pair_detail")
    amount = row["amount"]
    for k, r, label in zip(("entry", "sale"), calls, ("buy_us", "sale_us"), strict=True):
        leg, bps = measures[k], rec[k+"_bps"]
        build = a["method"] == "build"
        _require(_fields(leg, _LEG) and _integer(bps, 75 if build else 0, 75)
                 and all(_integer(leg[x], 1) for x in ("amount", "minimum", "nominal"))
                 and _wall(leg["receipt_us"]) and _integer(leg["receipt_ns"]) and leg["amount"] == amount
                 and _wall(leg["dispatch_us"]) and _integer(leg["dispatch_ns"])
                 and leg["dispatch_us"] == r["us"] == a[label] and leg["dispatch_ns"] == r["ns"], "leg")
        nominal, amount = leg["nominal"], leg["minimum"]
        _require(amount <= nominal and amount*10000 >= nominal*9925
                 and (amount == (nominal*9925 + 9999)//10000 if build
                      else abs(amount*10000 - nominal*(10000-bps)) < 10000), "leg_amount")
    _require(a["minimum"] == amount, "sale_minimum")


def _row(row, p, rec, calls, rescue, terminal, repeated):
    slot, a = row["slot"], row["attempt"]
    _require(type(rec) is dict and _integer(rec.get("position"), p, p) and _integer(rec.get("slot"), slot, slot)
             and _integer(rec.get("dispatches"), 0, 2) and len(calls) == rec["dispatches"]
             and [r["kind"] for r in calls] == ["entry", "sale"][:len(calls)], "detail_join")
    if rec.keys() & _DELTA:
        _require(all(_integer(rec.get(k)) for k in _DELTA), "detail_ticks")
    if a is None:
        _require(_fields(rec, _DETAIL) or rescue and row["preflight"] is True
                 and _fields(rec, _DETAIL | _DELTA), "unassigned_detail")
        _require(rec["measures"] is None and (not calls or rescue and row["preflight"] is True)
                 and (row["preflight"] is not True or terminal), "unassigned")
        return "repeat" if repeated else ("unknown" if row["preflight"] is not False else "rejected")
    method, bps = ("order", 74) if _SCHEDULE[p-1] == "A" else ("build", 75)
    _require(type(a) is dict and _HEAD <= a.keys() and row["preflight"] is True and not repeated
             and a["method"] == method and _integer(a["bps"], bps, bps)
             and _integer(a["amount"]) and a["amount"] == row["amount"], "assignment")
    event, code = a["event"], a["reason"]
    if event == "pair":
        _pair(row, rec, calls, rescue)
        return "pair"
    _require(_fields(rec, _DETAIL | _DELTA) or rescue and _fields(rec, _DETAIL), "failure_detail")
    _require(rec["measures"] is None and _fields(a, _HEAD) and event in _KNOWN and code in _REASONS,
             "failure_code")
    _require(not (event == "entry_refused" and (len(calls) > 1 or code.startswith("exit_")))
             and not (event == "sale_refused" and (not calls or code.startswith("entry_"))),
             "failure_side")
    if code.endswith("split_refused") or code.startswith(("entry_candidate_", "entry_bridge_",
                                                          "exit_candidate_", "exit_bridge_")):
        _require(bool(calls) and (not code.startswith("entry_") or len(calls) == 1)
                 and (not code.startswith("exit_") or len(calls) == 2)
                 and (event != "sale_refused" or len(calls) == 2), "split_side")
    return "failure"


def _bind(lo, hi, cycles, d):
    stop, reason = (d["halt"]["position"], d["halt"]["reason"]) if d["halt"] else (13, None)
    calls = _traffic(d, stop, reason)
    try:
        diag = validate(d, cycles)
    except ValueError as exc:
        raise _Invalid(exc.args[0]) from None
    _require(not any(r["votes"][k] for r in d["diagnostics"] for k in _ABSENT_INPUTS),
             "unobserved_vote")
    missing_statuses = _counters(d, min(stop,12) - int(reason == "window_closed"))
    stats = Counter()
    seen = {"coin":set(), "pool":set()}
    index = 0
    for p, cycle in enumerate(cycles, 1):
        _require(_fields(cycle, ("position", "screen_us", "review_us", "rows"))
                 and _integer(cycle["position"], p, p), "cycle")
        terminal, rescue = p == stop, p == stop and reason in _INTERRUPTS
        rows, begin, end = cycle["rows"], cycle["screen_us"], cycle["review_us"]
        screen = d["screens"][p-1] if p <= len(d["screens"]) else {}
        if rows is None:
            _require(begin is end is None and p >= stop and not (terminal and reason == "guard_closed"),
                     "missing_cycle")
            if "interrupted_known_rows" not in screen:
                for row in screen.get("unassigned_observations", ()):
                    _identity(row, seen)
                    stats["held_rows"] += 1
                continue
            _require(rescue and screen["actual_late_us"] >= hi, "late_clock")
            rows = screen["interrupted_known_rows"]
            stats["late_rows"] += len(rows)
        else:
            _require(p < stop or (terminal and (rescue or reason == "guard_closed")), "restart")
            _require(_wall(begin) and _wall(end) and lo <= begin <= end < hi, "cycle_clock")
            _require(p == 1 or begin > cycles[p-2]["screen_us"], "position_order")
            stats["known_cycles"] += 1
            stats["original_rows"] += len(rows)
            stats["partial"] += int(screen["health"]["state"] == "partial")
        _require(_array(rows, 3), "row_count")
        price = calls.pop((p, 0), [])
        if price:
            _require(any(r["coin"] not in seen["coin"] for r in rows), "price_position")
        if any(row["preflight"] is True for row in rows):
            _require(bool(price), "assignment_without_price")
            stats["assigned_cycles"] += 1
        for slot, row in enumerate(rows, 1):
            repeated = _identity(row, seen)
            _require(slot == row["slot"] and index < len(d["details"]), "detail_count")
            status = _row(row, p, d["details"][index], calls.pop((p, slot), []),
                          rescue, terminal, repeated)
            index += 1
            stats[status] += 1
            if row["preflight"] is True and index <= len(d["diagnostics"]):
                flags = d["diagnostics"][index-1]["flags"]
                _require(all(flags[k] for k in ("report", "safety", "mint", "migration",
                                                "recent_sale", "rate")), "assignment_flags")
            if status == "pair":
                if cycle["rows"] is not None:
                    stats["projected_pairs"] += 1
    _require(not calls and index == len(d["details"]), "unbound_records")
    _require(all(d["statuses"].get(kind+"_200", 0) >= stats["pair"] for kind in ("entry", "sale"))
             and all(d["statuses"].get(kind+"_200", 0)-d["problems"].get(kind+"_date_invalid", 0)
                     >= stats["assigned_cycles"]
                     for kind in ("price", "mint")), "insufficient_receipts")
    return dict(known_cycles=stats["known_cycles"], partial_screens=stats["partial"],
                original_rows=stats["original_rows"], projected_pairs=stats["projected_pairs"],
                held_rows=stats["held_rows"], late_rows=stats["late_rows"], unknown_rows=stats["unknown"],
                diagnostics=diag["records"], missing_diagnostics=diag["missing"],
                requests=len(d["requests"]), missing_statuses=missing_statuses,
                votes=12*diag["records"], affirmative_votes=sum(x["yes"] for x in d["diagnostics"]),
                faults=sum(x["faults"] for x in d["diagnostics"]))


def check(files, release, *, seals=None):
    """Check six original byte strings against the independently retained release.

    Optional seals must cover all six names. No parsing of operator paths, network
    access, scores, or authorization. Completeness is separate from file integrity.
    """
    try:
        lo, hi, cycles, d, hashes = _envelope(files, release, seals)
        counts = _bind(lo, hi, cycles, d)
        complete = d["halt"] is None and not any(counts[k] for k in
                   ("partial_screens", "unknown_rows", "missing_diagnostics", "missing_statuses"))
        return dict(ok=True, complete=complete, seals_verified=seals is not None, errors=[],
                    counts=counts, sha256=hashes)
    except _Invalid as exc:
        code = exc.args[0]
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError, IndexError, RecursionError):
        code = "invalid_frame"
    return dict(ok=False, complete=False, seals_verified=False, errors=[code])


# BEGIN independent diagnostic checks
"""Anonymous Study projection validator. Pure values only. No source imports or file I/O."""
import re


ROLES = tuple("""WHALE_TRACKER DEV_WATCHER RUG_GUARD X_SENTIMENT VOLUME_ANALYST
 LIQUIDITY_WARDEN TG_SCANNER MIGRATION POSITION_SIZER SNIPER_EXEC EXIT_MANAGER MACRO_CHIEF""".split())
FLAGS = tuple("""report mint usd_mark rate safety migration adverse recent_sale tape_checked
 creator_history macro""".split())
REASONS = frozenset("""assigned unknown repeat preflight_unknown cycle_expired client_refused market_missing
 duplicate_mint prior_refusal adverse_warning batch_in_progress report_missing safety_refused
 creator_missing noncanonical_pool market_mismatch mint_unverified rate_missing migration_refused
 migration_missing migration_invalid check_timeout invalid_evidence prior_hold sale_missing
 macro_missing risk_or_stale disconnected common_preflight""".split())
RUG = frozenset("""audit_missing market_old contract_refused contract_missing mint_enabled
 mint_missing freeze_enabled freeze_missing holdings_conflict issuer_warning other""".split()) | {
    key + "_" + value for key in ("largest", "top_ten", "lp_lock", "depth", "age")
    for value in ("missing", "refused")}
RUG_ORDER = ("audit", "market", "contract", "mint", "freeze", "largest", "top",
             "holdings", "lp", "depth", "age", "issuer")
PAGES = ("profiles", "boosts", "new_pools", "trending_pools")
GOOD = frozenset("ok cached deferred empty idle".split())
STATUS = GOOD | frozenset("""cooldown stale malformed oversized blocked timeout unavailable
 identity_unknown partial cached_partial""".split())
BASE = frozenset("""reads position leads watch_ids watch quotes priced expired invalid ranked
 slots selected state""".split()) | set(PAGES)
DIAG = frozenset("""position slot reason rug flags target_8 macro_observed chart_ready
 votes faults yes""".split())
HELD = frozenset(("unresolved_slots", "unassigned_observations"))
LATE = frozenset(("actual_late_us", "interrupted_known_rows"))
SIZING = {500000: 400000, 750000: 600000, 1000000: 800000}


class Rejected(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise Rejected(code)


def uint(value, low=0, high=100000):
    return type(value) is int and low <= value <= high


def exact(obj, names, label):
    need(type(obj) is dict and all(type(k) is str for k in obj) and obj.keys() == set(names), label)


def fixed(value, choices):
    return type(value) is str and value in choices


def health_fields(h, position):
    need(type(h) is dict and uint(h.get("leads"), 0, 110) and uint(h.get("watch_ids"), 0, 30),
         "health_shape")
    groups = (h["leads"] + 29)//30
    keys = {"quote_" + str(n+1) for n in range(groups)}
    exact(h, BASE | keys, "health_fields")
    for name in ("position", "reads", "quotes", "priced", "expired", "invalid", "ranked", "selected"):
        need(uint(h[name]), "health_number")
    need(h["position"] == position and h["quotes"] == groups + bool(h["watch_ids"])
         and h["reads"] <= 4+h["quotes"] and h["priced"] <= h["leads"] + h["watch_ids"]
         and h["expired"] + max(h["ranked"], h["invalid"]) <= h["priced"]
         and h["selected"] <= h["ranked"] <= 3, "health_count")
    status = [h[k] for k in (*PAGES, *keys, "watch")]
    need(all(type(v) is str and (v in STATUS or re.fullmatch(r"http_[1-5][0-9]{2}", v))
             for v in status) and (h["watch_ids"] != 0 or h["watch"] == "idle"), "health_code")
    for name in (*PAGES, *keys, "watch"):
        code = h[name]
        need((code not in ("cached", "cached_partial") or name == "trending_pools")
             and (code != "deferred" or name in ("new_pools", "trending_pools"))
             and (code != "idle" or name == "watch" and not h["watch_ids"])
             and (code != "partial" or name not in PAGES), "health_source")
    local = {"cached", "cached_partial", "deferred", "cooldown", "blocked", "idle"}
    need(h["reads"] == sum(value not in local for value in status), "health_reads")
    failed = h["invalid"] or h["expired"] or any(v not in GOOD for v in status)
    state = (("partial" if failed else "selected") if h["selected"] else
             ("unknown" if failed else "empty"))
    need(type(h["state"]) is str and h["state"] == state, "health_state")
    need(type(h["slots"]) is str and h["slots"] in ("", "1", "2", "3", "1,2", "1,3", "2,3", "1,2,3"),
         "health_slots")
    slots = [int(s) for s in h["slots"].split(",") if s]
    need(len(slots) == h["selected"] and all(s <= h["ranked"] for s in slots), "health_slots")
    return slots


def kept_observations(screen, slots):
    h = screen["health"]
    missing = sorted(set(range(1, h["ranked"] + 1)) - set(slots))
    gaps, rows = screen["unresolved_slots"], screen["unassigned_observations"]
    need(type(gaps) is list and all(uint(n, 1, 3) for n in gaps) and gaps == missing
         and type(rows) is list and len(rows) == len(slots), "held_slots")
    for slot, row in zip(slots, rows):
        exact(row, ("slot", "coin", "pool", "amount", "selected", "preflight", "started", "attempt"),
              "held_fields")
        need(uint(row["slot"], slot, slot) and uint(row["coin"], 1, 36) and uint(row["pool"], 1, 36)
             and row["selected"] is True and row["started"] is False and row["preflight"] is None
             and row["attempt"] is None and uint(row["amount"], 1, 1000000)
             and row["amount"] in SIZING, "held_row")


def ballot(d):
    votes = d["votes"]
    exact(votes, ROLES, "ballot_roster")
    need(all(type(v) is bool for v in votes.values()) and uint(d["yes"], 0, 12)
         and sum(votes.values()) == d["yes"] and uint(d["faults"], 0, 12-d["yes"]),
         "ballot_counts")
    need(not any(votes[k] for k in ("POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER")),
         "reference_vote")


def record(d, pos, row, repeated):
    exact(d, DIAG, "diagnostic_fields")
    need(uint(d["position"], pos, pos) and uint(d["slot"], 1, 3) and d["slot"] == row["slot"],
         "diagnostic_binding")
    need(uint(d["target_8"], 1, 1000000) and d["target_8"] == SIZING.get(row["amount"])
         and type(d["macro_observed"]) is bool and type(d["chart_ready"]) is bool,
         "diagnostic_size")
    ballot(d)
    reason, flags, rug = d["reason"], d["flags"], d["rug"]
    need(fixed(reason, REASONS) and type(rug) is list and len(rug) <= 12 and
         all(fixed(v, RUG) for v in rug) and len(set(rug)) == len(rug), "diagnostic_code")
    sequence = [RUG_ORDER.index(code.partition("_")[0]) for code in rug if code != "other"]
    need(sequence == sorted(set(sequence)), "diagnostic_conflict")
    need((reason == "repeat") == repeated, "repeat_status")
    if reason in ("repeat", "unknown"):
        exact(flags, (), "unscreened_flags")
        need(row["preflight"] is None and not rug and row["attempt"] is None, "unscreened_attempt")
        return
    exact(flags, FLAGS, "flag_fields")
    need(all(type(v) is bool for v in flags.values()) and not flags["creator_history"] and
         (not flags["macro"] or flags["tape_checked"] and d["macro_observed"]) and
         (not flags["recent_sale"] or flags["tape_checked"]), "flag_values")
    expected = None if reason == "preflight_unknown" else reason == "assigned"
    need(row["preflight"] is expected and (expected is True or row["attempt"] is None),
         "preflight_binding")
    if reason == "assigned":
        need(flags["macro"] and flags["tape_checked"] and not flags["adverse"], "assignment_flags")
    if reason == "macro_missing":
        need(not flags["macro"], "macro_status")


def _validate(detail, cycles):
    """Check only the screen/diagnostic fragments of a separately framed window."""
    screens, diagnostics, halt = detail["screens"], detail["diagnostics"], detail["halt"]
    need(type(screens) is list and len(screens) <= 12 and type(diagnostics) is list and
         len(diagnostics) <= 36, "diagnostic_count")
    stopped = halt["position"] if halt else None
    reason = halt["reason"] if halt else None
    rescued = reason in ("time", "unresolved_", "unresolved_discovery", "unresolved_safety",
                         "unresolved_observations", "unresolved_pricing", "unresolved_review")
    if stopped is not None:
        need(uint(stopped, 1, 12) and len(screens) in (stopped-1, stopped), "screen_prefix")
        if len(screens) < stopped:
            need(rescued or reason == "window_closed", "missing_terminal_screen")
    else:
        need(len(screens) == 12, "missing_screen")
    expected = []
    seen = set()
    for pos, cycle in enumerate(cycles, 1):
        rows = cycle["rows"]
        if pos > len(screens):
            need(rows is None and stopped is not None and pos >= stopped, "missing_screen")
            continue
        need(stopped is None or pos <= stopped, "screen_after_halt")
        screen = screens[pos-1]
        need(type(screen) is dict and uint(screen.get("position"), pos, pos), "screen_position")
        slots = health_fields(screen.get("health"), pos)
        h = screen["health"]
        held = pos == stopped and reason == "unknown_original_rank"
        late = bool(screen.keys() & LATE)
        exact(screen, {"position", "health"} | (HELD if held else LATE if late else set()),
              "screen_fields")
        if late:
            need(pos == stopped and rescued and rows is None and
                 uint(screen["actual_late_us"], 1, 2**63-1)
                 and type(screen["interrupted_known_rows"]) is list, "interrupted_screen")
            rows = screen["interrupted_known_rows"]
        if held:
            need(rows is None and h["state"] == "partial" and 0 < len(slots) < h["ranked"],
                 "held_status")
            kept_observations(screen, slots)
        elif rows is None:
            need(pos == stopped and (rescued or reason == "unknown_screen" and h["state"] == "unknown"),
                 "missing_observations")
        else:
            need(h["state"] != "unknown" and slots == list(range(1, h["ranked"]+1))
                 and slots == [r["slot"] for r in rows], "screen_rows")
            for row in rows:
                expected.append((pos, row, row["coin"] in seen))
                seen.add(row["coin"])
    need(len(diagnostics) <= len(expected), "extra_diagnostic")
    for i, (pos, row, repeated) in enumerate(expected):
        if i < len(diagnostics):
            record(diagnostics[i], pos, row, repeated)
        else:
            need(rescued and pos == stopped and
                 all(not r["attempt"] or r["attempt"]["event"] != "pair"
                     for p, r, _ in expected if p == pos), "missing_diagnostic")
    return dict(records=len(diagnostics), missing=len(expected)-len(diagnostics))


def validate(detail, cycles):
    """Never expose an input, key, exception or arbitrary message on a bad frame."""
    try:
        need(type(cycles) is list and len(cycles) == 12, "screen_count")
        return _validate(detail, cycles)
    except Rejected as exc:
        raise ValueError(exc.args[0]) from None
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, ArithmeticError):
        raise ValueError("diagnostic_shape") from None
# END independent diagnostic checks
