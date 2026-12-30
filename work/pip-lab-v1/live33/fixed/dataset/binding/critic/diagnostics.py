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


