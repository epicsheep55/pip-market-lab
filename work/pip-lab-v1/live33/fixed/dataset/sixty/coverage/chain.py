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
