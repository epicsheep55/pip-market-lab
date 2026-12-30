"""Independent in-memory round checks. Only the injected synthetic fixture is used."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json


ROOT, DETAIL, OBS = "Research.json", "Detail.json", "Observations.json"
ROUNDS = tuple(f"Round{i}.json" for i in (1, 2, 3))
FILES = (ROOT, *ROUNDS, DETAIL, OBS)


def need(value, message):
    if not value:
        raise ValueError(message)


def encode(value):
    return (json.dumps(value, indent=1, allow_nan=False, sort_keys=True,
                       ensure_ascii=True) + "\n").encode("ascii")


def digest(raw):
    return sha256(raw).hexdigest()


def parse(files):
    return {key: json.loads(raw) for key, raw in files.items()}


def seals(files):
    return {key: digest(raw) for key, raw in files.items()}


def reseal(data, *, corrupt=None, transform=None):
    """Recreate every successor link, leaving only the intended defect."""
    files = {}
    for name in FILES:
        obj = deepcopy(data[name])
        if name in ROUNDS:
            obj["previous"] = digest(files[FILES[FILES.index(name)-1]])
        if name == DETAIL:
            obj["terminal"] = digest(files[ROUNDS[-1]])
        if name == corrupt:
            key = "terminal" if name == DETAIL else "previous"
            obj[key] = ("1" if obj[key][0] == "0" else "0") + obj[key][1:]
        raw = encode(obj)
        if transform and transform[0] == name:
            raw = transform[1](raw)
            need(raw != encode(obj) and encode(json.loads(raw)) == encode(obj),
                 "serialization control changed semantics")
        files[name] = raw
    return files


def duplicate(raw):
    key, value = next(iter(json.loads(raw).items()))
    pair = json.dumps({key: value}, sort_keys=True, allow_nan=False).encode("ascii")
    return pair[:-1] + b"," + raw[1:]


def reversed_keys(raw):
    obj = dict(reversed(json.loads(raw).items()))
    return (json.dumps(obj, indent=1, allow_nan=False) + "\n").encode("ascii")


def expand(data):
    obs, detail = data[OBS], data[DETAIL]
    for block, key in enumerate(ROUNDS):
        lo, hi = block * 4, block * 4 + 4
        halt = detail["halt"]
        data[key] = dict(cycles=obs["cycles"][lo:hi],
                         requests=[r for r in detail["requests"] if lo < r["position"] <= hi],
                         halt=halt if halt and halt["position"] <= hi else None)
    return reseal(data)


def substitutions(data):
    for index, name in enumerate(ROUNDS):
        altered = deepcopy(data)
        cycles = altered[name]["cycles"]
        cycles[0], cycles[1] = cycles[1], cycles[0]
        yield "swapped_" + name, reseal(altered)
        altered = deepcopy(data)
        altered[name]["cycles"].pop()
        yield "short_" + name, reseal(altered)
        altered = deepcopy(data)
        cycle = altered[name]["cycles"][0]
        cycle["screen_us"] += 1
        yield "cycle_only_" + name, reseal(altered)
        altered = deepcopy(data)
        if altered[name]["requests"]:
            altered[name]["requests"][0]["ns"] += 1
        else:
            altered[name]["requests"].append(dict(position=4*index+1, slot=0,
                                                   kind="price", us=1, ns=1))
        yield "request_only_" + name, reseal(altered)
    for pos in (True, 1.0):
        for label in (OBS, ROUNDS[0]):
            altered = deepcopy(data)
            altered[label]["cycles"][0]["position"] = pos
            yield "position_alias_" + label + type(pos).__name__, reseal(altered)
    altered = deepcopy(data)
    altered[OBS]["cycles"][3:5] = reversed(altered[OBS]["cycles"][3:5])
    yield "cross_round_resealed_swap", expand(altered)
    altered = deepcopy(data)
    altered[OBS]["start_us"] += 1
    yield "wrong_start", reseal(altered)
    altered = deepcopy(data)
    altered[OBS]["until_us"] -= 1
    yield "wrong_cutoff", reseal(altered)
    altered = deepcopy(data)
    altered[OBS]["cycles"].pop()
    yield "compressed_last_position", expand(altered)
    if data[DETAIL]["requests"]:
        altered = deepcopy(data)
        altered[DETAIL]["requests"].pop()
        yield "missing_detail_request", reseal(altered)
    if len(data[DETAIL]["requests"]) >= 2:
        altered = deepcopy(data)
        altered[DETAIL]["requests"].reverse()
        yield "reverse_detail_requests", reseal(altered)


def malformed(data):
    for name in FILES:
        for label, change in (
                ("newline", lambda raw: raw[:-1]),
                ("crlf", lambda raw: raw.replace(b"\n", b"\r\n")),
                ("compact", lambda raw: json.dumps(json.loads(raw), sort_keys=True,
                                                  separators=(",", ":")).encode("ascii") + b"\n"),
                ("unsorted", reversed_keys),
                ("duplicate", duplicate)):
            yield label + "_" + name, reseal(data, transform=(name, change))


def closed(data):
    """Keep the last reviewed screen and close midway through the second round."""
    stop = 6
    altered = deepcopy(data)
    detail = altered[DETAIL]
    detail["halt"] = dict(position=stop, reason="guard_closed")
    for field in ("requests", "details", "screens", "diagnostics"):
        detail[field] = [r for r in detail[field] if r["position"] <= stop]
    # The injected control has the same request census at every position.
    for field in ("counts", "statuses"):
        for key, total in detail[field].items():
            need(total % 12 == 0, "fixture is not evenly distributed")
            detail[field][key] = total // 2
    for pos in range(stop+1, 13):
        altered[OBS]["cycles"][pos-1] = dict(position=pos, screen_us=None, review_us=None, rows=None)
    return expand(altered)


def halt_changes(data, stopped):
    prefix = parse(stopped)
    for label, key, halt in (
            ("premature", ROUNDS[0], prefix[DETAIL]["halt"]),
            ("delayed", ROUNDS[1], None),
            ("lost", ROUNDS[2], None),
            ("terminal", DETAIL, None),
            ("substituted", ROUNDS[2], dict(prefix[DETAIL]["halt"], reason="time"))):
        altered = deepcopy(prefix)
        altered[key]["halt"] = halt
        yield label, reseal(altered)
    restored = deepcopy(data)
    restored[DETAIL]["halt"] = prefix[DETAIL]["halt"]
    # Every record, request and checksum agrees again, except that a closed
    # study cannot resume the following screen.
    yield "resume_after_halt", expand(restored)
    altered = deepcopy(prefix)
    altered[OBS]["cycles"].pop()
    yield "collapsed_missing_tail", expand(altered)


def late(data):
    """compare.py rescue retains the interrupted rows outside the twelve-cycle ledger."""
    altered = deepcopy(data)
    obs, detail = altered[OBS], altered[DETAIL]
    detail["halt"] = dict(position=12, reason="time")
    cycle = obs["cycles"][-1]
    rows = cycle["rows"]
    need(cycle["position"] == detail["screens"][-1]["position"] == 12 and
         len(rows) == 1 and rows[0]["attempt"]["event"] == "pair", "late control setup")
    rows[0]["attempt"].update(checks_ok=False, fresh_now=False)
    detail["screens"][-1].update(interrupted_known_rows=rows, actual_late_us=obs["until_us"])
    cycle.update(rows=None, screen_us=None, review_us=None)
    return expand(altered)


def late_changes(interrupted):
    for label in ("early", "missing_rows", "changed_preflight"):
        altered = parse(interrupted)
        screen = altered[DETAIL]["screens"][-1]
        if label == "early":
            screen["actual_late_us"] -= 1
        elif label == "missing_rows":
            del screen["interrupted_known_rows"]
        else:
            screen["interrupted_known_rows"][0]["preflight"] = False
        yield label, reseal(altered)


def check(audit, fixture):
    files, release = fixture()
    need(set(files) == set(FILES), "fixture file inventory")
    data = parse(files)
    need(data[DETAIL]["halt"] is None, "complete fixture required")
    need(expand(deepcopy(data)) == files, "fixture is not the expected exact round projection")
    stats = Counter()

    def case(category, name, packet, ok=False, anchors=None, complete=None):
        submitted, registration, frozen = dict(packet), deepcopy(release), deepcopy(anchors)
        result = audit(submitted, registration, seals=frozen)
        need(submitted == packet and encode(registration) == encode(release)
             and frozen == anchors, "audit changed an input " + name)
        need(result["ok"] is ok and bool(result["errors"]) is not ok, category + " " + name)
        if ok:
            need(result["seals_verified"] is (anchors is not None)
                 and result["sha256"] == seals(packet), "digest reporting " + name)
        if complete is not None:
            need(result["complete"] is complete, "completion mismatch " + name)
        stats[category] += 1
        return result

    case("controls", "unsealed", files, True)
    case("controls", "independently sealed", files, True, seals(files), complete=True)
    for name in FILES:
        short = dict(files)
        del short[name]
        case("inventory", name, short)
        stale = seals(files)
        stale[name] = "0" * 64
        case("stale_seal", name, files, anchors=stale)
    case("inventory", "unexpected", dict(files, **{"Round4.json": files[ROUNDS[-1]]}))
    for name in (*ROUNDS, DETAIL):
        case("broken_links", name, reseal(data, corrupt=name))
    for key, alias in (("first", True), ("network_retries", False)):
        if key in release:
            altered = deepcopy(data)
            altered[ROOT][key] = alias
            case("release_alias", key, reseal(altered))
    for label, packet in substitutions(data):
        case("substitutions", label, packet)
    for label, packet in malformed(data):
        case("serialization", label, packet)
    stopped = closed(data)
    need(stopped[ROUNDS[0]] == files[ROUNDS[0]] and stopped[ROUNDS[1]] != files[ROUNDS[1]],
         "halt must preserve the sealed prefix")
    case("controls", "mid-round halt", stopped, True, seals(stopped), complete=False)
    case("stale_seal", "different valid history", stopped, anchors=seals(files))
    for name in ROUNDS[1:]:
        substituted = dict(files)
        substituted[name] = stopped[name]
        case("stale_round", name, substituted)
    for label, packet in halt_changes(data, stopped):
        case("halt", label, packet)
    interrupted = late(data)
    saved = parse(interrupted)[DETAIL]
    need(all(interrupted[k] == files[k] for k in ROUNDS[:2])
         and all(encode(saved[k]) == encode(data[DETAIL][k]) for k in ("requests", "details")),
         "late rescue altered prior rounds or request details")
    rescued = case("controls", "last review at cutoff", interrupted, True,
                   seals(interrupted), complete=False)["counts"]
    need((rescued["known_cycles"], rescued["projected_pairs"], rescued["late_rows"],
          rescued["requests"]) == (11, 11, 1, 36), "late rows must remain separate")
    for label, packet in late_changes(interrupted):
        need(all(packet[k] == interrupted[k] for k in FILES if k != DETAIL),
             "late mutation changed the round chain")
        case("late_rescue", label, packet)
    return dict(sorted(stats.items()))
