"""Study positions, source order and anonymous appearances only. No price evaluation."""
from hashlib import sha256
import json
import re


def _wire(x):
    return (json.dumps(x, ensure_ascii=True, sort_keys=True, indent=1, allow_nan=False)
            + "\n").encode("ascii")


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _nat(x):
    return type(x) is int and x > 0


def _selected(health, count):
    return "selected" not in health or (type(health["selected"]) is int and health["selected"] == count)


def check(envelope, detail, rounds, registration_sha):
    """Use decoded study objects. Authenticate the registration and raw file hashes externally."""
    try:
        return _check(envelope, detail, rounds, registration_sha)
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("incomplete ledger fields") from exc


def _check(envelope, detail, rounds, prior):
    start, end, cycles = (envelope[k] for k in ("start_us", "until_us", "cycles"))
    _need(_nat(start) and _nat(end) and start < end <= start + 900_000_000, "window")
    _need(type(cycles) is list and len(cycles) == 12 and type(rounds) is list and len(rounds) == 3,
          "position count")
    _need(type(prior) is str and re.fullmatch("[0-9a-f]{64}", prior), "registration")
    halt, screens, requests = (detail[k] for k in ("halt", "screens", "requests"))
    _need(type(screens) is list and len(screens) <= 12 and type(requests) is list, "detail")
    stop = 13
    if halt is not None:
        stop = halt["position"]
        _need(_nat(stop) and stop <= 12 and type(halt["reason"]) is str and halt["reason"], "halt")
    for p, s in enumerate(screens, 1):
        _need(_nat(s["position"]) and s["position"] == p <= stop, "source order")
    for last, actual in zip((4, 8, 12), rounds, strict=True):
        expected = dict(previous=prior, cycles=cycles[last-4:last],
                        requests=[r for r in requests if last-4 < r["position"] <= last],
                        halt=halt if stop <= last else None)
        _need(_wire(actual) == _wire(expected), "round record or previous seal")
        prior = sha256(_wire(actual)).hexdigest()
    _need(prior == detail["terminal"], "terminal seal")

    result = {k: [] for k in ("first", "repeat", "missing", "empty", "partial", "late",
                              "unresolved", "unresolved_slots", "unassigned_observations",
                              "interrupted_price", "unverified_source", "ranking_unresolved",
                              "potential_slots")}
    mints, pools = set(), {}
    previous, reviewed, last_ns, closed = None, start, 0, False
    for p, cycle in enumerate(cycles, 1):
        _need(_nat(cycle["position"]) and cycle["position"] == p, "cycle order")
        at, review, rows = (cycle[k] for k in ("screen_us", "review_us", "rows"))
        tick, done = cycle.get("screen_ns"), cycle.get("review_ns")
        s = screens[p-1] if p <= len(screens) else None
        _need(not (closed or p > stop) or (rows is None and s is None), "screen after stop")
        h = s["health"] if s is not None else {}
        if s is not None:
            _need("position" not in h or (_nat(h["position"]) and h["position"] == p), "health position")
            _need(("interrupted_known_rows" in s) == ("actual_late_us" in s)
                  and ("actual_late_us" not in s or rows is None), "conflicting interruption")
        if s is not None and "ranking_unresolved" in s:
            # Incomplete universe. These are three potential places, not a known ranking.
            _need(s["ranking_unresolved"] is True and rows is None and p == stop
                  and "interrupted_known_rows" not in s, "unresolved source must stop")
            missing, known = s["unresolved_slots"], s["unassigned_observations"]
            _need(type(missing) is type(known) is list, "unverified source evidence")
            slots = [r["slot"] for r in known]
            _need(_selected(h, len(slots)) and all(_nat(x) for x in slots + missing) and slots == sorted(slots)
                  and missing == sorted(missing) and sorted(slots + missing) == [1, 2, 3],
                  "unverified source complement")
            _need(all(r.get("preflight") is None and r.get("attempt") is None
                      and r.get("started", False) is False for r in known), "unverified source activity")
            result["unverified_source"].append(p)
            result["ranking_unresolved"].append(p)
            result["potential_slots"].extend([p, i] for i in missing)
            result["unassigned_observations"].extend([p, i] for i in slots)
        elif s is not None and ("unresolved_slots" in s or "unassigned_observations" in s):
            _need(rows is None and "interrupted_known_rows" not in s, "refilled source gap")
            missing, known = s["unresolved_slots"], s["unassigned_observations"]
            _need(type(missing) is type(known) is list and missing and _nat(h["ranked"])
                  and h["ranked"] <= 3, "unknown rank evidence")
            slots = [r["slot"] for r in known]
            _need(all(r.get("preflight") is not True and r.get("attempt") is None for r in known),
                  "claimed assignment despite missing rank")
            _need(all(_nat(x) for x in slots + missing) and slots == sorted(slots)
                  and sorted(slots+missing) == list(range(1, h["ranked"]+1))
                  and _selected(h, len(slots)) and h["slots"] == ",".join(map(str, slots)),
                  "source gap mismatch")
            result["unresolved_slots"].extend([p, slot] for slot in missing)
            result["unassigned_observations"].extend([p, slot] for slot in slots)
        if h.get("state") == "partial":
            result["partial"].append(p)
        if rows is None:
            # The native producer omits the monotonic pair only on missing positions.
            _need(at is review is tick is done is None and
                  ("screen_ns" in cycle) == ("review_ns" in cycle)
                  and cycle.get("enrolled_us") is cycle.get("enrolled_ns") is None
                  and cycle.get("assigned_slots", []) == [], "missing clocks or enrollment")
            result["missing"].append(p)
            closed = True
            if s is None or "interrupted_known_rows" not in s:
                if s is not None and "unresolved_slots" not in s:
                    result["unverified_source"].append(p)
                continue
            rows = s["interrupted_known_rows"]
            _need(_nat(s["actual_late_us"]) and s["actual_late_us"] >= end, "late review")
            result["late"].append(p)
        else:
            _need(_nat(at) and _nat(review) and reviewed <= at <= review < end
                  and (previous is None or at > previous), "screen overlap or window")
            _need(type(tick) is int and type(done) is int and last_ns <= tick <= done,
                  "monotonic screen overlap")
            if review-at >= 30_000_000 or done-tick >= 30_000_000_000:
                result["late"].append(p)
            previous, reviewed, last_ns = at, review, done
            if rows == []:
                result["empty"].append(p)
        _need(type(rows) is list and len(rows) <= 3 and s is not None, "original slots")
        _need(h["state"] in (("selected", "partial") if rows else ("empty",)), "screen state")
        _need(type(h["ranked"]) is int and h["ranked"] == len(rows) and _selected(h, len(rows))
              and h["slots"] == ",".join(str(i+1) for i in range(len(rows))), "source slots")
        unknown = False
        for slot, row in enumerate(rows, 1):
            coin, pool, rank = row["coin"], row["pool"], row["slot"]
            if unknown or coin is None or rank is None or pool is None:
                unknown = closed = True
                result["unresolved"].append([p, slot])
                continue
            _need(_nat(rank) and rank == slot and _nat(coin) and _nat(pool), "identity or order")
            _need(coin in mints or coin == len(mints)+1, "mint ordinal")
            _need(pool in pools or pool == len(pools)+1, "pool ordinal")
            _need(pools.setdefault(pool, coin) == coin, "pool changed owner")
            result["repeat" if coin in mints else "first"].append([p, slot])
            mints.add(coin)

    prev = None
    for req in requests:
        p, slot, us, ns = (req[k] for k in ("position", "slot", "us", "ns"))
        _need(_nat(p) and p <= min(stop, 12) and p not in result["ranking_unresolved"]
              and type(slot) is int and slot >= 0
              and (slot == 0) == (req["kind"] == "price"),
              "request position")
        _need(slot == 0 or [p, slot] in result["first"], "route on repeated or missing slot")
        _need(_nat(us) and type(ns) is int and ns >= 0 and start <= us < end, "request clocks")
        c = cycles[p-1]
        if c["rows"] is not None:
            _need(c["screen_us"] <= us <= c["review_us"] and us-c["screen_us"] < 30_000_000
                  and c["screen_ns"] <= ns <= c["review_ns"] and ns-c["screen_ns"] < 30_000_000_000,
                  "dispatch outside position")
        else:
            _need(p == stop and p <= len(screens)+1, "unplaced request after interruption")
            if p > 1:
                prior_cycle = cycles[p-2]
                _need(prior_cycle["rows"] is not None and us >= prior_cycle["review_us"]
                      and ns >= prior_cycle["review_ns"], "interrupted position overlap")
            if slot == 0:
                result["interrupted_price"].append(p)
        if prev:
            _need(p >= prev[0] and us-prev[1] >= 2_125_000 and ns-prev[2] >= 2_125_000_000,
                  "request order or spacing")
        prev = p, us, ns
    return dict(result, positions=12, distinct_mints=len(mints), distinct_pools=len(pools),
                stopped_at=None if halt is None else stop, selected=len(result["first"])+len(result["repeat"]))


def seal(envelope, detail, registration_sha):
    """Synthetic fixture helper only. Set the terminal and return three decoded round objects."""
    prior, rounds = registration_sha, []
    for end in (4, 8, 12):
        halt = detail["halt"]
        block = dict(previous=prior, cycles=envelope["cycles"][end-4:end],
                     requests=[r for r in detail["requests"] if end-4 < r["position"] <= end],
                     halt=halt if halt and halt["position"] <= end else None)
        raw = _wire(block)
        rounds.append(json.loads(raw))
        prior = sha256(raw).hexdigest()
    detail["terminal"] = prior
    return rounds


def make_case():
    """One invented no-request case. Known empty 3, partial 4, repeats 5 and 9."""
    start = 1_700_000_000_000_000
    envelope = dict(start_us=start, until_us=start+900_000_000, cycles=[])
    detail = dict(halt=None, screens=[], requests=[], diagnostics=[], details=[])
    mints = pools = 0
    for p in range(1, 13):
        rows = []
        for i in range(3 if p == 1 else 0 if p == 3 else 1):
            if p not in (5, 9):
                mints += 1
            if p != 5:
                pools += 1
            rows.append(dict(slot=i+1, coin=1 if p in (5, 9) else mints, pool=1 if p == 5 else pools,
                             amount=600000, selected=True, started=False, preflight=None, attempt=None))
        t = start + 30_000_000*(p-1)
        n = 1_000_000_000 + 30_000_000_000*(p-1)
        envelope["cycles"].append(dict(position=p, screen_us=t, review_us=t+10_000_000,
                                        screen_ns=n, review_ns=n+10_000_000_000, rows=rows))
        state = "partial" if p == 4 else "selected" if rows else "empty"
        health = dict(position=p, state=state, ranked=len(rows), selected=len(rows),
                      slots=",".join(str(i+1) for i in range(len(rows))))
        detail["screens"].append(dict(position=p, health=health))
    registration = sha256(b"synthetic registration").hexdigest()
    return envelope, detail, seal(envelope, detail, registration), registration


def proof():
    tested = 0
    def verify(ok):
        nonlocal tested
        _need(ok, "invented boundary")
        tested += 1
    def read(e, d, r):
        return check(e, d, seal(e, d, r), r)
    def reject(e, d, r, blocks=None):
        try:
            check(e, d, blocks if blocks is not None else seal(e, d, r), r)
        except ValueError:
            verify(True)
        else:
            raise ValueError("bad ledger accepted")
    def tail(e, d, last):
        del d["screens"][last:]
        for c in e["cycles"][last:]:
            c.update(rows=None, screen_us=None, review_us=None, screen_ns=None, review_ns=None)

    base = check(*make_case())
    verify(base["empty"] == [3] and base["partial"] == [4])
    verify(len(base["first"]) == 11 and base["repeat"] == [[5, 1], [9, 1]])
    e, d, _, r = make_case()
    for screen in d["screens"]:
        del screen["health"]["selected"]
    verify(read(e, d, r) == base)
    for bad in (True, 1.0, None, 0, 2):
        d["screens"][1]["health"]["selected"] = bad
        reject(e, d, r)
    e, d, _, r = make_case()
    e["cycles"][0]["rows"][0]["attempt"] = {"uninterpreted": True}
    verify(read(e, d, r) == base)
    for field, boundary in (("review_us", 30_000_000), ("review_ns", 30_000_000_000)):
        e, d, _, r = make_case()
        c = e["cycles"][0]
        c[field] = c[field.replace("review", "screen")] + boundary - 1
        verify(read(e, d, r)["late"] == [])
        c[field] += 1
        held = read(e, d, r)
        verify(held["late"] == [1] and held["first"] == base["first"])
    for p in range(1, 13):
        e, d, _, r = make_case()
        d["halt"] = dict(position=p, reason="blocked")
        tail(e, d, p)
        out = read(e, d, r)
        verify(out["missing"] == list(range(p+1, 13)) and out["stopped_at"] == p)
        verify(out["first"] == [x for x in base["first"] if x[0] <= p])
    e, d, _, r = make_case()
    tail(e, d, 11)
    verify(read(e, d, r)["missing"] == [12])
    c = e["cycles"][-1]
    del c["review_ns"]
    reject(e, d, r)
    del c["screen_ns"]
    verify(read(e, d, r)["missing"] == [12])
    d["screens"].append(dict(position=12, health=dict(state="partial", invalid=1)))
    verify(read(e, d, r)["unverified_source"] == [12])
    del e["cycles"][0]["screen_ns"]
    reject(e, d, r)
    e, d, _, r = make_case()
    tail(e, d, 1)
    e["cycles"][0]["rows"][1]["coin"] = None
    out = read(e, d, r)
    verify(out["first"] == [[1, 1]] and out["unresolved"] == [[1, 2], [1, 3]])
    e, d, _, r = make_case()
    interrupted = d["screens"][6]
    interrupted.update(interrupted_known_rows=e["cycles"][6]["rows"], actual_late_us=e["until_us"])
    d["halt"] = dict(position=7, reason="time")
    tail(e, d, 6)
    d["screens"].append(interrupted)
    out = read(e, d, r)
    verify(out["late"] == [7] and out["missing"][0] == 7 and out["first"][-1] == [7, 1])
    e, d, _, r = make_case()
    tail(e, d, 4)
    d["halt"] = dict(position=5, reason="unknown_original_rank")
    d["screens"].append(dict(position=5, health=dict(state="partial", ranked=3, selected=2, slots="1,3"),
                             unresolved_slots=[2], unassigned_observations=[dict(slot=1), dict(slot=3)]))
    out = read(e, d, r)
    verify(out["unresolved_slots"] == [[5, 2]] and out["unassigned_observations"] == [[5, 1], [5, 3]]
           and out["first"][-1] == [4, 1] and not out["repeat"])
    del d["screens"][-1]["health"]["selected"]
    verify(read(e, d, r) == out)
    d["screens"][-1]["unresolved_slots"] = [1]
    reject(e, d, r)
    d["screens"][-1]["unresolved_slots"] = [2]
    d["screens"][-1]["unassigned_observations"][0]["preflight"] = True
    reject(e, d, r)
    d["halt"]["reason"] = "unknown_screen"
    s = d["screens"][-1]
    s.update(ranking_unresolved=True, health=dict(state="unknown"))
    for mask in range(8):
        slots = [i for i in (1, 2, 3) if mask & (1 << (i-1))]
        s["unassigned_observations"] = [dict(slot=i, coin=i, pool=i) for i in slots]
        s["unresolved_slots"] = [i for i in (1, 2, 3) if i not in slots]
        if mask:
            s["health"]["ranked"] = len(slots)
        out = read(e, d, r)
        verify(out["ranking_unresolved"] == out["unverified_source"] == [5]
               and out["potential_slots"] == [[5, i] for i in s["unresolved_slots"]]
               and out["unassigned_observations"] == [[5, i] for i in slots]
               and not out["unresolved_slots"] and out["selected"] == 5 and not out["repeat"])
    s["unresolved_slots"] = [1]
    reject(e, d, r)
    s["unresolved_slots"] = []
    s["unassigned_observations"][0]["preflight"] = True
    reject(e, d, r)
    del s["unassigned_observations"][0]["preflight"]
    d["requests"] = [dict(position=5, slot=0, kind="price", us=e["start_us"]+121_000_000,
                          ns=122_000_000_000)]
    reject(e, d, r)
    d["screens"].pop()
    d["halt"]["reason"] = "interrupted"
    d["requests"] = [dict(position=5, slot=0, kind="price", us=e["start_us"]+121_000_000,
                          ns=122_000_000_000)]
    verify(read(e, d, r)["interrupted_price"] == [5])
    d["requests"][0].update(slot=1, kind="entry")
    reject(e, d, r)
    d["requests"][0].update(position=6, slot=0, kind="price")
    reject(e, d, r)
    for index in range(3):
        e, d, blocks, r = make_case()
        blocks[index]["previous"] = "0"*64
        reject(e, d, r, blocks)
    e, d, blocks, r = make_case()
    d["terminal"] = "0"*64
    reject(e, d, r, blocks)
    for key, bad in (("coin", True), ("coin", 5), ("pool", 1), ("slot", 1), ("slot", None)):
        e, d, _, r = make_case()
        e["cycles"][0]["rows"][1][key] = bad
        reject(e, d, r)
    for key, bad in (("position", True), ("screen_us", 1), ("review_ns", 0), ("rows", None)):
        e, d, _, r = make_case()
        e["cycles"][0][key] = bad
        reject(e, d, r)
    e, d, _, r = make_case()
    d["halt"] = dict(position=4, reason="blocked")
    reject(e, d, r)
    e, d, _, r = make_case()
    e["until_us"] += 1
    reject(e, d, r)
    e, d, _, r = make_case()
    c = e["cycles"][0]
    d["requests"] = [dict(position=1, slot=i, kind=("price", "entry")[i],
                          us=c["screen_us"]+i*2_125_000, ns=c["screen_ns"]+i*2_125_000_000)
                     for i in range(2)]
    verify(read(e, d, r) == base)
    for key in ("ns", "us"):
        d["requests"][1][key] -= 1
        reject(e, d, r)
        d["requests"][1][key] += 1
    return dict(checks=tested, first=len(base["first"]), repeats=len(base["repeat"]),
                decision="Known empty and partial positions stay in order. Preserve the original "
                         "mint across rounds and keep earlier rows when a stop closes enrollment.",
                limits="Synthetic ledger and seal checks only. No price, eligibility or outcome inference.")
