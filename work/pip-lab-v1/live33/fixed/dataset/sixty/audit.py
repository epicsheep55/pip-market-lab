"""Read-only, single-window Order chronology. Original bytes in, aggregate counts out."""
from collections import Counter


class _Contradiction(Exception):
    pass


def _need(ok, code):
    if not ok:
        raise _Contradiction(code)


def _int(n, lo=0, hi=2**64-1):
    return type(n) is int and lo <= n <= hi


def _point(us, ns):
    _need(_int(us,1,2**63-1) and _int(ns), "clock")
    return us, ns


def _before(a, b):
    return a[0] <= b[0] and a[1] <= b[1]


def _elapsed(a, b):
    _need(_before(a,b), "clock_reversal")
    return max((b[0]-a[0])*1000,b[1]-a[1])


def _bits(obj, keys):
    return type(obj) is dict and set(keys) <= obj.keys()


def _sequence(actual, expected):
    return type(actual) is list and all(_int(x,1,3) for x in actual) and actual == expected


def _registration(research):
    transport = dict(mode="live", execution="real", risk_mode="fixed", cash=10., equity=10., budget=10.,
                     connected=False, armed=False, authorized=False, pending=False, funded=False, stale=[],
                     reference_only=True, positions=[], halt_until=0, protective_stops_active=False)
    sizing = dict(transport, cash=7.4, equity=8., capital=8., capital_exact="8.00", funded=True,
                  risk_mode="balance_no_pause", halt_policy="no_pause")
    _need(_chain_bytes(research.get("transport")) == _chain_bytes(transport)
          and _chain_bytes(research.get("profile")) == _chain_bytes(sizing)
          and _int(research.get("first"),1,1) and _int(research.get("network_retries"),0,0), "profile")


_BLOCK = (401,403,418,429,451)
_REQUEST = {"position","slot","kind","us","ns","send_us","send_ns","send_wall_ns","status"}
_EARLY = {"client_refused","duplicate_mint","prior_refusal","batch_in_progress",
          "noncanonical_pool","creator_missing","repeat","unknown"}
_LATE = {"market_missing","report_missing","adverse_warning","safety_refused",
         "issuer_alias_unresolved","issuer_scope_unknown","issuer_warning"}
_LOW = {"unsupported_amount"}
_AFTER_REFERENCE = {"assigned","common_preflight","preflight_unknown","macro_missing",
                    "risk_or_stale","disconnected"} | _LOW
_OTHER = {"cycle_expired","market_mismatch","mint_unverified","rate_missing","migration_refused",
          "migration_missing","migration_invalid","check_timeout","invalid_evidence","prior_hold","sale_missing"}
_FAILURE = {"entry_refused","sale_refused","invalid","timeout","expired"}
_BODY = set("asset_or_amount bridge fee_invalid impact impact_unknown invalid_amount route_refused "
            "slippage split_refused unexpected_fields wrong_pool".split()) | {
                route+"_"+failure for route in ("candidate","bridge")
                for failure in ("bad_bps","alternatives3","alternatives_other","both3","both_other",
                                "malformed","unknown")}
_SERVICE = set("cooldown http http_400 malformed preview_refused rate_limit response stale_or_invalid unavailable".split())


def _requests(d, stop, stats, until):
    by_cycle = {}
    last = (0,0,0)
    prior = sent = None
    exact = None
    req, status, null = Counter(), Counter(), Counter()
    _need(len(d["requests"]) <= 84, "request_cap")
    for i,r in enumerate(d["requests"]):
        p, slot, kind = r["position"], r["slot"], r["kind"]
        _need(_int(slot,0,3) and kind in ("price","entry","sale") and (slot == 0) == (kind == "price"),
              "request_slot")
        extra = {"slots","recipient_slots"} if kind == "price" else {"amount","method","bps"}
        _need(r.keys() == _REQUEST | extra, "request_shape")
        key = (p,slot,int(kind == "sale"))
        _need(key > last, "duplicate_or_reordered")
        last = key
        now = _point(r["us"],r["ns"])
        dispatch = _point(r["send_us"],r["send_ns"])
        wall = r["send_wall_ns"]
        _need(_int(wall,1) and wall//1000 == dispatch[0], "wire_clock")
        _need(_elapsed(now,dispatch) < 20_000_000 and dispatch[0] < until, "send_drift")
        if prior:
            _need(now[0]-prior[0] >= 2_125_000 and now[1]-prior[1] >= 2_125_000_000, "spacing")
            _need(wall-exact >= 2_125_000_000 and dispatch[1]-sent[1] >= 2_125_000_000,
                  "send_spacing")
        prior, sent, exact = now, dispatch, wall
        if kind != "price":
            _need(r["method"] == "order" and _int(r["bps"],74,74) and _int(r["amount"],1)
                  and (kind == "sale" or r["amount"] == 600000), "alternate_or_resized")
        code = r["status"]
        req[kind] += 1
        if code is None:
            null[kind] += 1
        else:
            _need(_int(code,100,599), "http_status")
            status[f"{kind}_{code}"] += 1
            if code in _BLOCK:
                _need(p == stop and i+1 == len(d["requests"]), "dispatch_after_block")
        by_cycle.setdefault(p,{}).setdefault(slot,[]).append(r)
    for kind in ("price","entry","sale"):
        n = req[kind]
        _need(_int(d["counts"].get(kind,0),n,n), "dispatch_count")
        network = d["statuses"].get(kind+"_transport",0)
        _need(_int(network,0,null[kind]) and network ==
              sum(d["problems"].get(kind+k,0) for k in ("_timeout","_network")), "transport_count")
        if network:
            status[kind+"_transport"] = network
        stats[kind] = n
    retained = {k:v for k,v in d["statuses"].items() if k.startswith(("price_","entry_","sale_"))}
    _need(all(_int(v,1) for v in retained.values()) and retained == dict(status), "status_count")
    stats["null_status"] = sum(null.values())
    return by_cycle


def _identity(row, seen, here):
    _need(_bits(row,"slot coin pool selected started preflight amount attempt".split())
          and _int(row["slot"],1,3) and row["selected"] is True and row["started"] is False
          and _int(row["amount"]) and row["amount"] in (400000,600000,800000)
          and (row["preflight"] is None or type(row["preflight"]) is bool), "row")
    repeated = row["coin"] in seen["coin"]
    for k in ("coin","pool"):
        n = row[k]
        _need(_int(n,1,len(seen[k])+1) and n not in here[k], "ordinal")
        here[k].add(n)
        seen[k].add(n)
    return repeated


def _recipient(price, first):
    if not price:
        return []
    _need(_sequence(price["slots"], first), "candidate_cohort")
    rr = price["recipient_slots"]
    _need(type(rr) is list and rr and _sequence(rr,[s for s in first if s in rr]), "actual_recipients")
    return rr


def _reason(diag, row, repeat, recipient):
    a = row["amount"]
    _need(_int(diag["target_8"],a,a) and _int(diag["target_10"],a*5//4,a*5//4), "size_label")
    status, flags = diag["reason"], diag["flags"]
    _need(type(status) is str and type(flags) is dict and all(type(v) is bool for v in flags.values()),
          "diagnostic")
    _need(status in _EARLY | _LATE | _AFTER_REFERENCE | _OTHER, "reason")
    _need(status not in _LOW or a != 600000,"supported_size")
    _need((status == "repeat") == repeat, "first_seen")
    preflight = None if status in ("repeat","unknown","preflight_unknown") else status == "assigned"
    _need(row["preflight"] is preflight, "appointment")
    _need((diag["method"] == "order" and _int(diag["bps"],74,74)) if preflight is True
          else (diag["method"] is None and diag["bps"] is None), "method_label")
    # Several safety causes can occur again after mint or tape review. A
    # pre-screen rejection has no evidence of those later stages.
    downstream = any(flags.get(k) for k in ("rate","mint","usd_mark","migration","tape_checked"))
    if status in _EARLY or status in _LATE and not downstream:
        _need(not recipient, "price_before_eligibility")
    if status in ("repeat","unknown"):
        _need(not flags, "unscreened")
    if status in _AFTER_REFERENCE or flags.get("rate") or flags.get("tape_checked"):
        _need(recipient, "missing_price_recipient")
    if status == "assigned":
        _need(a == 600000 and all(flags.get(k) is True for k in
              ("report","mint","rate","safety","migration","recent_sale","tape_checked","macro"))
              and flags.get("adverse") is False, "assignment_inputs")


def _id(record,p,s):
    return type(record) is dict and _int(record.get("position"),p,p) and _int(record.get("slot"),s,s)


def _at(req):
    return _point(req["us"],req["ns"])


def _sent(req):
    return _point(req["send_us"],req["send_ns"])


def _amounts(info, calls):
    amounts = info.get("amounts",{})
    _need(type(amounts) is dict and amounts.keys() <= {r["kind"] for r in calls}, "unissued_result")
    for call in calls:
        kind = call["kind"]
        if kind not in amounts:
            continue
        amounts_i = amounts[kind]
        _need(call["status"] == 200 and type(amounts_i) is list and len(amounts_i) == 3
              and all(_int(x,1) for x in amounts_i) and amounts_i[0] == call["amount"]
              and amounts_i[2] <= amounts_i[1] and _int(info.get(kind+"_bps"),74,74), "raw_receipt")
        if kind == "entry":
            _need(info.get("entry_minimum") == amounts_i[2], "received_lot")
    if len(calls) == 2:
        _need("entry" in amounts, "no_entry_receipt")


def _accepted_entry(info, calls):
    _amounts(info,calls)
    ok = info.get("entry_ok_us"),info.get("entry_ok_ns")
    lot = info.get("entry_minimum")
    if len(calls) < 2:
        _need(lot is None or len(calls) == 1 and _int(lot,1)
              and "entry" in info.get("amounts",{}), "unused_lot")
        _need(ok == (None,None), "unused_clearance")
        return None
    stamp = _point(*ok)
    _need(calls[0]["status"] == 200 and _int(lot,1) and lot == calls[1]["amount"], "sale_lot")
    _need(_before(_sent(calls[0]),stamp) and _before(stamp,_at(calls[1]))
          and _elapsed(_at(calls[0]),_sent(calls[1])) <= 12_000_000_000, "sale_before_clearance")
    return stamp


def _measured(a, info, calls, approved, finish, interrupted):
    _need(len(calls) == 2 and calls[1]["status"] == 200 and a["reason"] == "observed"
          and a["exact_lot"] is True and type(a["checks_ok"]) is bool and type(a["fresh_now"]) is bool
          and (not a["fresh_now"] or a["checks_ok"]) and (not interrupted or not a["checks_ok"]), "pair")
    measures = info["measures"]
    _need(_bits(measures, ("entry","sale")), "missing_measurement")
    for name, req, tag in zip(("entry","sale"),calls,("buy_us","sale_us"),strict=True):
        unit = measures[name]
        _need(_int(unit["amount"],1) and unit["amount"] == req["amount"]
              and _int(unit["nominal"],1) and _int(unit["minimum"],1,unit["nominal"])
              and _int(info[name+"_bps"],74,74)
              and info["amounts"][name] == [unit["amount"],unit["nominal"],unit["minimum"]], "binding")
        start = _point(unit["dispatch_us"],unit["dispatch_ns"])
        receipt = _point(unit["receipt_us"],unit["receipt_ns"])
        _need(start == _at(req) and _int(a[tag],start[0],start[0]) and _before(_sent(req),receipt)
              and _before(receipt,approved if name=="entry" else finish), "receipt")
    _need(measures["entry"]["minimum"] == info["entry_minimum"]
          and _int(a["minimum"],1) and a["minimum"] == measures["sale"]["minimum"], "pair_lot")
    begin = _point(a["begin_us"],info["begin_ns"])
    duration = (finish[1]-begin[1])//1000
    pair = (finish[1]-calls[0]["ns"])//1000
    _need(begin[0] == info["begin_us"] and _before(begin,_at(calls[0])) and _int(a["finish_us"],finish[0],finish[0])
          and _int(a["batch_us"],duration,duration) and _int(a["pair_us"],pair,pair)
          and _elapsed(begin,finish) < 20_000_000_000
          and _elapsed(_at(calls[0]),finish) <= 12_000_000_000, "pair_span")


def _failure_code(a,calls):
    event, reason = a["event"], a["reason"]
    n = len(calls)
    if event == "invalid":
        _need(reason == "reader_error", "invalid_cause")
        return
    if event == "timeout":
        _need(reason in ("timeout","entry_timeout","exit_timeout") and
              not (reason == "entry_timeout" and n > 1 or reason == "exit_timeout" and n < 1), "timeout_cause")
        return
    if event == "expired":
        _need(reason in ("market_expired","entry_market_expired","exit_market_expired","batch_elapsed",
                         "pair_elapsed") and not (reason == "entry_market_expired" and n > 1)
              and (reason not in ("pair_elapsed","exit_market_expired")
                   or n > 0 and calls[0]["status"] == 200), "expiry_cause")
        return
    side, sent = ("entry",1) if event == "entry_refused" else ("exit",2)
    if reason == "unknown":
        return
    if reason == "price_band" or reason.startswith(side+"_") and reason[len(side)+1:] in _BODY:
        _need(n == sent and calls[-1]["status"] == 200, "body_without_response")
        return
    _need(reason.startswith(side+"_") and reason[len(side)+1:] in _SERVICE, "refusal_cause")
    code = reason[len(side)+1:]
    if code in ("http","http_400","rate_limit"):
        _need(n == sent and calls[-1]["status"] not in (None,200) and
              (code == "http" or calls[-1]["status"] == (400 if code == "http_400" else 429)),
              "refusal_status")


def _assignment(row, info, calls, lock, review, screen, terminal, interrupted, stats):
    a = row["attempt"]
    _need(_int(info.get("dispatches"),0,2) and info["dispatches"] == len(calls)
          and [r["kind"] for r in calls] == ["entry","sale"][:len(calls)], "dispatch_ledger")
    prepared = info.get("prepared_starts",0 if a is None and not calls else None)
    _need(_int(prepared,len(calls),min(2,len(calls)+1))
          and (prepared == len(calls) or terminal and row["preflight"] is True), "prepared_starts")
    stats["blocked_preparations"] += prepared-len(calls)
    if row["preflight"] is not True:
        _need(not calls and a is None and info.get("measures") is None and not info.get("amounts")
              and all(info.get(k) is None for k in ("entry_ok_us","entry_ok_ns","entry_minimum",
                          "finish_us","finish_ns","begin_ns","entry_bps","sale_bps")), "read_after_hold")
        return None
    if lock is None:
        _need(interrupted and not calls and a is None and not prepared and info.get("measures") is None,
              "unsealed_assignment")
        stats["provisional_only"] += 1
        return None
    stats["assignments"] += 1
    _need(row["amount"] == 600000 and (lock is not None or interrupted), "not_enrolled")
    if not calls:
        stats["assigned_without_dispatch"] += 1
    else:
        _need(lock is not None and _before(lock,_at(calls[0]))
              and _elapsed(lock,_at(calls[-1])) < 20_000_000_000, "dispatch_before_lock")
    accepted = _accepted_entry(info,calls)
    if a is None:
        _need(terminal and (not calls or interrupted) and info.get("measures") is None, "missing_result")
        stats["interrupted_assignments"] += 1
        return None
    _need(type(a) is dict and a["method"] == "order" and _int(a["bps"],74,74)
          and _int(a["amount"],600000,600000), "method")
    event = a["event"]
    if event != "pair":
        _need(event in _FAILURE and type(a["reason"]) is str and info.get("measures") is None
              and not (event == "entry_refused" and (len(calls) > 1 or a["reason"].startswith("exit_")))
              and not (event == "sale_refused" and
                       (not calls or calls[0]["status"] != 200 or a["reason"].startswith("entry_"))),
              "failure")
        _failure_code(a,calls)
        stats["failures"] += 1
    if interrupted and info.get("finish_us") is None and event != "pair":
        stats["unclocked"] += 1
        return None
    finish = _point(info["finish_us"],info["finish_ns"])
    begin = _point(info["begin_us"],info["begin_ns"])
    _need(_before(begin,lock) and _before(lock,finish) and (screen is None or _before(screen,begin))
          and (review is None or (_before(finish,review) and
               (interrupted and "review_ns" not in info or
                _int(info["review_ns"],review[1],review[1])))), "review_order")
    for key,bound in (("pair_elapsed",12_000_000_000),("batch_elapsed",20_000_000_000)):
        if a["reason"] == key:
            _need(_elapsed(begin,finish) >= bound,"expiry_upper_bound")
    if calls:
        _need(_before(_sent(calls[-1]),finish) and _elapsed(begin,_sent(calls[-1])) < 20_000_000_000,
              "finish_order")
    if event == "pair":
        _measured(a,info,calls,accepted,finish,interrupted)
        _need(type(info.get("fresh_all")) is bool and info["fresh_all"] is a["fresh_now"]
              and (not terminal or not a["fresh_now"]), "publication")
        stats["pair_records"] += 1
    else:
        _need(info.get("fresh_all") is not True,"failed_publication")
    return finish


def _slots(screen, rows, seen, stats, *, held=False):
    h = screen["health"]
    _need(type(rows) is list and len(rows) <= 3 and _int(h["ranked"],0,3)
          and _int(h.get("selected",len(rows)),len(rows),len(rows))
          and h["state"] in (("partial","selected") if rows else ("empty",)), "screen")
    first = []
    here = {"coin":set(),"pool":set()}
    for row in rows:
        if not _identity(row,seen,here):
            first.append(row["slot"])
        if held:
            _need(row["preflight"] is None and row["attempt"] is None, "held_assignment")
    recorded = [r["slot"] for r in rows]
    target = list(range(1,h["ranked"]+1))
    _need(h["slots"] == ",".join(map(str,recorded)) and
          recorded == [s for s in target if s in recorded], "slot_order")
    missing = [s for s in target if s not in recorded]
    if held:
        _need(missing and _sequence(screen["unresolved_slots"],missing), "held_slots")
        stats["unresolved_slots"] += len(missing)
        stats["unassigned_originals"] += len(rows)
    else:
        _need(not missing, "missing_slot")
        stats["first_appearances"] += len(first)
        stats["repeats"] += len(rows)-len(first)
        stats["partial_screens"] += int(h["state"] == "partial")
    return first


_INPUTS = {"position","slot","features","target_8","target_10","gas_micro","reason",
           "flags","rug","method","bps"}


def _cut_bind(cut, rows, labels, start):
    records = cut["original"]
    _need(len(records) == len(rows), "cut_size")
    for index,(original, final) in enumerate(zip(records,rows,strict=True), start):
        _need(original.keys() == {"original","inputs"} and original["inputs"].keys() == _INPUTS
              and index < len(labels), "cut_keys")
        _need(_chain_bytes(original["original"]) == _chain_bytes(dict(final,attempt=None)),
              "appointment_changed")
        _need(_chain_bytes(original["inputs"]) ==
              _chain_bytes({k:labels[index][k] for k in _INPUTS}), "inputs_changed")


def _unknown(screen,seen,stats):
    _need(screen.get("ranking_unresolved") is True, "missing_rank")
    retained = screen["unassigned_observations"]
    keys = [r["slot"] for r in retained]
    _need(_sequence(keys,sorted(set(keys))) and
          _sequence(screen["unresolved_slots"],[s for s in (1,2,3) if s not in keys]),
          "unresolved_capacity")
    for r in retained:
        _need(r.keys() == {"slot","coin","pool"},"unknown_row")
        for k in ("coin","pool"):
            _need(_int(r[k],1,len(seen[k])+1),"unassigned_ordinal")
            seen[k].add(r[k])
    stats["unassigned_originals"] += len(retained)
    stats["unresolved_capacity"] += 3-len(retained)


def _audit(cycles,d,files,until):
    _need(d["authorization"] is False and all(type(d[k]) is list for k in ("screens","details","diagnostics")),
          "scope")
    stop,why = _chain_stop(d["halt"])
    stats = Counter()
    groups = _requests(d,stop,stats,until)
    seen = {"coin":set(),"pool":set()}
    screens, details, diagnostics = d["screens"],d["details"],d["diagnostics"]
    _need(len(screens) in (stop-1,stop) and len(screens) <= 12
          and (why != "window_closed" or len(screens) == stop-1) and
          (len(screens) == stop or stop == 13 or why in _CHAIN_INTERRUPT or
           why in ("window_closed","unresolved_","unresolved_discovery")), "screen_count")
    cursor = 0
    for p, c in enumerate(cycles,1):
        if p > len(screens):
            _need(c["rows"] is None and p not in groups,"missing_screen")
            continue
        scr = screens[p-1]
        _need(_int(scr["position"],p,p) and _int(scr["health"].get("position",p),p,p), "screen_order")
        terminal = p == stop
        interrupted = terminal and why in _CHAIN_INTERRUPT
        rows = c["rows"]
        calls = groups.pop(p,{})
        name = f"Cut{p:02d}.json"
        cut = _chain_parse(files[name]) if name in files else None
        if rows is None:
            if "interrupted_known_rows" not in scr:
                _need(not calls and cut is None, "missing_dispatch")
                if terminal and why == "unknown_original_rank":
                    _slots(scr,scr["unassigned_observations"],seen,stats,held=True)
                elif why == "unknown_screen":
                    _unknown(scr,seen,stats)
                continue
            _need(interrupted, "late_record")
            rows = scr["interrupted_known_rows"]
            screen = None if cut is None else _point(cut["screen_us"],cut["screen_ns"])
            review = None
            stats["interrupted_rows"] += len(rows)
        else:
            _need(not scr.keys() & {"interrupted_known_rows","unresolved_slots","unassigned_observations",
                                    "ranking_unresolved"} and _int(scr["health"].get("invalid",0),0,0),
                  "extra_slots")
            screen = _point(c["screen_us"],c["screen_ns"])
            review = _point(c["review_us"],c["review_ns"])
            stats["known_positions"] += 1
            if _elapsed(screen,review) >= 30_000_000_000:
                stats["overrun_positions"] += 1
        for events in calls.values():
            for req in events:
                if screen is not None:
                    _need((review is None or _before(_sent(req),review)) and
                          _elapsed(screen,_at(req)) < 30_000_000_000 and
                          _elapsed(screen,_sent(req)) < 30_000_000_000,
                          "dispatch_window")
        first = _slots(scr,rows,seen,stats)
        price = calls.pop(0,[None])[0]
        recipients = _recipient(price,first)
        stats["price_recipients"] += len(recipients)
        appointed = [r["slot"] for r in rows if r["preflight"] is True]
        lock = None
        if cut is None:
            _need(interrupted and not calls,"early_interrupt")
        else:
            _cut_bind(cut,rows,diagnostics,cursor)
            lock = _point(cut["enrolled_us"],cut["enrolled_ns"])
            _need(_sequence(cut["assigned_slots"],appointed) and
                  _before(screen,lock) and (review is None or _before(lock,review))
                  and (not price or _before(_sent(price),lock)), "cohort_lock")
        last_finish, phase = None, None
        unstarted = False
        for row in rows:
            s = row["slot"]
            repeat = s not in first
            _need(cursor < len(details) and _id(details[cursor],p,s), "detail_order")
            info = details[cursor]
            events = calls.pop(s,[])
            _need(not unstarted or not events, "skipped_assignment")
            if row["preflight"] is True and row["attempt"] is None and not events:
                unstarted = True
            if cursor < len(diagnostics):
                diag = diagnostics[cursor]
                _need(_id(diag,p,s), "diagnostic_order")
                _reason(diag,row,repeat,s in recipients)
                if diag["flags"].get("rate"):
                    _need(price and price["status"] == 200, "price_status")
            else:
                _need(interrupted, "diagnostic_absent")
                stats["missing_diagnostics"] += 1
            if repeat:
                _need(row["preflight"] is None, "reused_coin")
            if row["preflight"] is True:
                _need(not repeat and s in recipients and price["status"] == 200, "price_not_observed")
            if events and last_finish is not None:
                _need(_before(last_finish,_at(events[0])), "interleaved")
            finish = _assignment(row,info,events,lock,review,screen,terminal,interrupted,stats)
            if finish is not None:
                if info.get("fresh_all") is True:
                    pub = c["batch_publish"]
                    _need(pub[0]//1000 < until and _elapsed(screen,(pub[0]//1000,pub[1])) < 30_000_000_000,
                          "fresh_after_deadline")
                started = (info["begin_us"],info["begin_ns"])
                _need((phase is None or phase == started) and
                      (not price or _before(_sent(price),started)) and
                      (last_finish is None or _before(last_finish,finish)), "cohort_order")
                last_finish, phase = finish, started
            cursor += 1
        _need(not calls,"orphan_dispatch")
    _need(not groups and cursor == len(details) and cursor >= len(diagnostics), "orphan_detail")
    _need(stats["assignments"] == stats["entry"]+stats["assigned_without_dispatch"]
          == stats["failures"]+stats["pair_records"]+stats["interrupted_assignments"], "conservation")
    counts = {k:stats[k] for k in (
        "known_positions partial_screens first_appearances repeats assignments assigned_without_dispatch "
        "price price_recipients entry sale pair_records failures missing_diagnostics null_status "
        "interrupted_assignments interrupted_rows unresolved_slots unassigned_originals unclocked overrun_positions "
        "blocked_preparations provisional_only unresolved_capacity"
    ).split()}
    counts["rows"] = cursor
    counts["cuts"] = len(d["cuts"])
    return counts


def check(files, release, *, seals=None):
    """Return anonymous chronology results. Assignment counts include zero-send failures."""
    try:
        try:
            research,cycles,d,hashes = envelope(files,release,seals)
        except ValueError as exc:
            raise _Contradiction(exc.args[0] if type(exc.args[0]) is str and
                                 exc.args[0].startswith("chain_") else "chain") from None
        _registration(research)
        counts = _audit(cycles,d,files,research["until_us"])
        complete = d["halt"] is None and not any(counts[k] for k in
                   ("null_status","missing_diagnostics","unclocked","overrun_positions"))
        return dict(ok=True, complete=complete, errors=[], counts=counts, sha256=hashes,
                    seals_verified=seals is not None)
    except _Contradiction as error:
        code = error.args[0]
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, AttributeError, RecursionError):
        code = "malformed"
    return dict(ok=False,complete=False,errors=[code],seals_verified=False)


# BEGIN INDEPENDENT CHAIN
"""Byte and chronology checks only. The caller supplies the trusted release."""
import json as _chain_json
from hashlib import sha256 as _chain_sha256


_CHAIN_FILES = ("Research.json", "Round1.json", "Round2.json", "Round3.json",
                "Observations.json", "Detail.json")
_CHAIN_BLANK = frozenset(("position", "screen_us", "review_us", "rows"))
_CHAIN_HEADER = frozenset(("position", "screen_us", "screen_ns", "enrolled_us", "enrolled_ns",
                           "assigned_slots"))
_CHAIN_CYCLE = _CHAIN_HEADER | {"review_us", "review_ns", "rows"}
_CHAIN_STAMPS = ("batch_review", "batch_publish")
_CHAIN_MISSING = frozenset(("window_closed", "unknown_screen", "unknown_original_rank",
                            "unresolved_", "unresolved_discovery"))
_CHAIN_INTERRUPT = frozenset(("time", "unresolved_safety", "unresolved_observations",
                              "unresolved_pricing", "unresolved_review"))


def _chain_need(ok, code):
    if not ok:
        raise ValueError(code)


def _chain_uint(x, lo=0, hi=2**64-1):
    return type(x) is int and lo <= x <= hi


def _chain_bytes(obj):
    return (_chain_json.dumps(obj, ensure_ascii=True, allow_nan=False, sort_keys=True,
                              indent=1) + "\n").encode("ascii")


def _chain_parse(raw):
    try:
        obj = _chain_json.loads(raw.decode("ascii"))
        exact = type(obj) is dict and _chain_bytes(obj) == raw
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise ValueError("chain_json") from None
    # A duplicate key also fails exact reserialization.
    _chain_need(exact, "chain_serial")
    return obj


def _chain_stop(halt):
    if halt is None:
        return 13, None
    _chain_need(type(halt) is dict and halt.keys() == {"position", "reason"}
                and _chain_uint(halt["position"], 1, 12) and type(halt["reason"]) is str
                and halt["reason"] in _CHAIN_MISSING | _CHAIN_INTERRUPT | {"guard_closed"},
                "chain_halt")
    return halt["position"], halt["reason"]


def _chain_cuts(files, names, hashes, detail, start, end, stop, reason):
    n = len(names)
    _chain_need(stop-1 <= n <= min(stop, 12), "chain_cut_count")
    if reason in _CHAIN_MISSING | {"unresolved_safety", "unresolved_observations"}:
        _chain_need(n < stop, "chain_early_cut")
    if reason in ("guard_closed", "unresolved_review"):
        _chain_need(n == stop, "chain_required_cut")
    cuts = {}
    links = []
    prior = hashes["Research.json"]
    for p, name in enumerate(names, 1):
        cut = _chain_parse(files[name])
        _chain_need(cut.keys() == _CHAIN_HEADER | {"original", "previous"}
                    and _chain_uint(cut["position"], p, p) and cut["previous"] == prior,
                    "chain_cut_link")
        rows, slots = cut["original"], cut["assigned_slots"]
        _chain_need(type(rows) is list and len(rows) <= 3 and all(
                    type(row) is dict and row.keys() == {"original", "inputs"}
                    and type(row["original"]) is dict and type(row["inputs"]) is dict for row in rows)
                    and type(slots) is list and all(_chain_uint(k, 1, len(rows)) for k in slots)
                    and slots == sorted(set(slots)), "chain_cut_shape")
        _chain_need(_chain_uint(cut["screen_us"], start, end-1)
                    and _chain_uint(cut["enrolled_us"], cut["screen_us"], end-1)
                    and _chain_uint(cut["screen_ns"])
                    and _chain_uint(cut["enrolled_ns"], cut["screen_ns"]), "chain_cut_clock")
        cuts[p] = cut
        prior = hashes[name]
        links.append(dict(position=p, digest=prior))
    _chain_need(_chain_bytes(detail["cuts"]) == _chain_bytes(links), "chain_cut_manifest")
    return cuts


def _chain_cycles(cycles, start, end, stop, reason, cuts):
    _chain_need(type(cycles) is list and len(cycles) == 12, "chain_length")
    prev_start, prev_review, prev_tick = 0, 0, 0
    for pos, row in enumerate(cycles, 1):
        _chain_need(type(row) is dict and _chain_uint(row.get("position"), pos, pos), "chain_position")
        cut = cuts.get(pos)
        if cut is not None:
            _chain_need(cut["screen_us"] > prev_start and cut["screen_us"] >= prev_review
                        and cut["screen_ns"] >= prev_tick, "chain_cut_overlap")
        if row.get("rows") is None:
            _chain_need(row.keys() == _CHAIN_BLANK and row["screen_us"] is row["review_us"] is None
                        and (pos > stop or pos == stop and reason != "guard_closed"),
                        "chain_missing")
            continue
        interrupted = pos == stop and reason in _CHAIN_INTERRUPT
        stamps = [k for k in _CHAIN_STAMPS if k in row]
        _chain_need(row.keys() == _CHAIN_CYCLE | set(stamps) and
                    tuple(stamps) == _CHAIN_STAMPS[:len(stamps)] and (interrupted or len(stamps) == 2),
                    "chain_cycle_shape")
        screen, review = row["screen_us"], row["review_us"]
        tick, done = row["screen_ns"], row["review_ns"]
        _chain_need(type(row["rows"]) is list and (pos < stop or
                    pos == stop and reason not in _CHAIN_MISSING), "chain_resume")
        _chain_need(_chain_uint(screen, start, end-1) and _chain_uint(review, screen, end-1)
                    and screen > prev_start and screen >= prev_review, "chain_wall")
        _chain_need(_chain_uint(tick, prev_tick) and _chain_uint(done, tick), "chain_ticks")
        if cut is None:
            _chain_need(interrupted and not stamps and row["assigned_slots"] == []
                        and row["enrolled_us"] is row["enrolled_ns"] is None, "chain_precut")
        else:
            _chain_need(all(_chain_bytes(row[k]) == _chain_bytes(cut[k]) for k in _CHAIN_HEADER)
                        and len(cut["original"]) == len(row["rows"])
                        and cut["enrolled_us"] <= review and cut["enrolled_ns"] <= done,
                        "chain_enrollment")
        wall = review*1000
        for k in stamps:
            mark = row[k]
            _chain_need(type(mark) is list and len(mark) == 2 and _chain_uint(mark[0], wall)
                        and _chain_uint(mark[1], done), "chain_batch")
            wall, done = mark
        prev_start, prev_review, prev_tick = screen, wall//1000, done


def envelope(files, release, seals=None):
    """Rebuild the ordered rounds, including every request at an interrupted position."""
    _chain_need(type(files) is dict and 6 <= len(files) <= 18, "chain_inventory")
    names = tuple(f"Cut{i:02d}.json" for i in range(1, len(files)-5))
    inventory = _CHAIN_FILES + names
    _chain_need(files.keys() == set(inventory)
                and all(type(v) is bytes and 2 <= len(v) <= 512000 for v in files.values()),
                "chain_inventory")
    hashes = {name: _chain_sha256(files[name]).hexdigest() for name in inventory}
    if seals is not None:
        _chain_need(type(seals) is dict and seals.keys() == hashes.keys()
                    and all(type(seals[k]) is str and seals[k] == v for k, v in hashes.items()),
                    "chain_seals")
    research, obs, detail = [_chain_parse(files[name]) for name in
                             (_CHAIN_FILES[0], _CHAIN_FILES[4], _CHAIN_FILES[5])]
    stamp = research.get("sealed_us")
    _chain_need(type(release) is dict and not release.keys() &
                {"sealed_us", "start_us", "until_us"} and release.get("scheduled") == ["Order"]*12
                and _chain_uint(stamp, 1, 2**63-1-905_000_000), "chain_release")
    start, end = stamp+5_000_000, stamp+905_000_000
    try:
        expected = _chain_bytes(dict(release, sealed_us=stamp, start_us=start, until_us=end))
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise ValueError("chain_release") from None
    _chain_need(files["Research.json"] == expected, "chain_registration")
    _chain_need(obs.keys() == {"start_us", "until_us", "cycles"}
                and _chain_uint(obs["start_us"], start, start)
                and _chain_uint(obs["until_us"], end, end), "chain_window")
    _chain_need({"terminal", "halt", "requests", "cuts"} <= detail.keys()
                and type(detail["requests"]) is list, "chain_detail")
    stop, reason = _chain_stop(detail["halt"])
    cycles = obs["cycles"]
    cuts = _chain_cuts(files, names, hashes, detail, start, end, stop, reason)
    _chain_cycles(cycles, start, end, stop, reason, cuts)
    blocks = [[], [], []]
    last = 1
    for req in detail["requests"]:
        _chain_need(type(req) is dict and _chain_uint(req.get("position"), last, min(12, stop))
                    and _chain_uint(req.get("us"), start, end-1), "chain_request")
        last = req["position"]
        _chain_need(last != stop or reason not in _CHAIN_MISSING, "chain_missing_request")
        _chain_need(last in cuts or req.get("kind") == "price", "chain_uncut_request")
        blocks[(last-1)//4].append(req)
    for i, block in enumerate(blocks, 1):
        expected = dict(previous=hashes[_CHAIN_FILES[i-1]], cycles=cycles[4*i-4:4*i],
                        requests=block, halt=detail["halt"] if stop <= 4*i else None)
        _chain_need(files[_CHAIN_FILES[i]] == _chain_bytes(expected), "chain_round")
    _chain_need(detail["terminal"] == hashes["Round3.json"], "chain_terminal")
    return research, cycles, detail, hashes
# END INDEPENDENT CHAIN
