"""Synthetic chronology controls. All mutations stay in memory."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


ROOT, OBS, DETAIL = "Research.json", "Observations.json", "Detail.json"
ROUNDS = ["Round1.json", "Round2.json", "Round3.json"]


def need(test, reason):
    if not test:
        raise ValueError(reason)


def raw(obj):
    return (json.dumps(obj, sort_keys=True, indent=1, allow_nan=False) + "\n").encode("ascii")


def digest(data):
    return sha256(data).hexdigest()


def decode(files):
    return {k: json.loads(v) for k, v in files.items()}


def reseal(data, patch=None, edit=None):
    """An independent four-position projection with optional pre-hash mutations."""
    files = {}

    def save(name, value):
        if patch:
            patch(name, value)
        content = raw(value)
        files[name] = edit(name, content) if edit else content
        return digest(files[name])

    detail, obs = data[DETAIL], data[OBS]
    halt = detail["halt"]
    prior = save(ROOT, data[ROOT])
    link = prior
    cuts = []
    for name in sorted(n for n in data if n.startswith("Cut")):
        pos = int(name[3:5])
        link = save(name, dict(deepcopy(data[name]), previous=link))
        cuts.append(dict(position=pos, digest=link))
    for num, name in enumerate(ROUNDS):
        end = num*4+4
        block = dict(previous=prior, cycles=obs["cycles"][end-4:end],
                     requests=[r for r in detail["requests"] if end-4 < r["position"] <= end],
                     halt=halt if halt and halt["position"] <= end else None)
        prior = save(name, deepcopy(block))
    save(OBS, obs)
    save(DETAIL, dict(detail, terminal=prior, cuts=cuts))
    return files


def missing(p):
    return dict(position=p, rows=None, screen_us=None, review_us=None)


def close(files, reason, p, keep, sent):
    """Build only the envelope. Per-slot counters belong to the outer audit."""
    d = decode(files)
    d[DETAIL]["halt"] = dict(position=p, reason=reason)
    d[DETAIL]["requests"] = [r for r in d[DETAIL]["requests"] if r["position"] < p+sent]
    for k in range(p+keep, 13):
        d[OBS]["cycles"][k-1] = missing(k)
    for k in range(p+int(keep or sent), 13):
        del d[f"Cut{k:02d}.json"]
    return reseal(d)


def interrupted_before_seal(files):
    d = decode(close(files, "unresolved_safety", 6, True, True))
    del d["Cut06.json"]
    d[DETAIL]["requests"] = [r for r in d[DETAIL]["requests"]
                              if r["position"] != 6 or r["kind"] == "price"]
    row = d[OBS]["cycles"][5]
    del row["batch_review"], row["batch_publish"]
    row.update(enrolled_us=None, enrolled_ns=None, assigned_slots=[])
    for original in row["rows"]:
        original.update(attempt=None, preflight=None)
    return reseal(d)


def cut_defects(files):
    for field, value in (
            ("position", 5), ("previous", "1"*64), ("assigned_slots", [True]),
            ("enrolled_ns", 0), ("original", []), ("extra", None)):
        yield "altered_cut_" + field, reseal(decode(files), patch=lambda k, obj:
            obj.update({field: value}) if k == "Cut06.json" else None)
    for field in ("inputs", "original"):
        yield "missing_wrapper_" + field, reseal(decode(files), patch=lambda k, obj:
            obj["original"][0].pop(field) if k == "Cut06.json" else None)
    for name in ("Cut01.json", "Cut06.json", "Cut12.json"):
        data = decode(files)
        del data[name]
        yield "omitted_" + name, reseal(data)
    yield "extra_cut", dict(files, **{"Cut13.json": files["Cut12.json"]})
    bad = dict(files)
    bad["Cut1.json"] = bad.pop("Cut01.json")
    yield "short_cut_name", bad
    data = decode(files)
    data["Cut06.json"]["enrolled_ns"] += 1
    yield "different_enrollment", reseal(data)
    for key in ("batch_review", "batch_publish", "assigned_slots", "enrolled_us", "enrolled_ns"):
        data = decode(files)
        del data[OBS]["cycles"][0][key]
        yield "missing_" + key, reseal(data)
    for idx in range(2):
        data = decode(files)
        c = data[OBS]["cycles"][0]
        c["batch_publish"][idx] = c["batch_review"][idx] - 1
        yield "publication_rollback", reseal(data)
    data = decode(files)
    c = data[OBS]["cycles"]
    c[3]["batch_publish"][1] = c[4]["screen_ns"] + 1
    yield "publication_overlap", reseal(data)
    for mutation in ("digest", "alias", "reverse", "empty"):
        def alter(name, obj):
            if name != DETAIL:
                return
            if mutation == "digest":
                obj["cuts"][0]["digest"] = "0"*64
            elif mutation == "alias":
                obj["cuts"][0]["position"] = True
            elif mutation == "reverse":
                obj["cuts"].reverse()
            else:
                obj["cuts"].clear()
        yield "cut_index_" + mutation, reseal(decode(files), patch=alter)


def defects(files):
    for key, value in (("screen_us", True), ("screen_ns", None), ("review_ns", False),
                       ("review_us", 1.0), ("rows", None), ("position", True)):
        data = decode(files)
        data[OBS]["cycles"][0][key] = value
        yield "invalid_" + key, reseal(data)
    data = decode(files)
    data[OBS]["cycles"][3:5] = reversed(data[OBS]["cycles"][3:5])
    yield "cross_round_swap", reseal(data)
    data = decode(files)
    data[OBS]["cycles"].pop()
    yield "short_cycle_list", reseal(data)
    for suffix in ("us", "ns"):
        data = decode(files)
        c = data[OBS]["cycles"]
        c[4]["screen_"+suffix] = c[3]["review_"+suffix] - 1
        yield "overlap_" + suffix, reseal(data)
        data = decode(files)
        tail = data[OBS]["cycles"][-1]
        tail["review_"+suffix] = tail["screen_"+suffix] - 1
        yield "rollback_" + suffix, reseal(data)
    for key in ("start_us", "until_us"):
        data = decode(files)
        data[OBS][key] += 1
        data[ROOT][key] += 1
        yield "changed_" + key, reseal(data)
    data = decode(files)
    data[OBS]["cycles"][-1]["review_us"] = data[OBS]["until_us"]
    yield "late_review", reseal(data)
    data = decode(files)
    data[DETAIL]["requests"][-1]["us"] = data[OBS]["until_us"]
    yield "late_send", reseal(data)
    data = decode(files)
    calls = data[DETAIL]["requests"]
    i = next(i for i, r in enumerate(calls) if r["position"] == 5)
    calls[i], calls[i-1] = calls[i-1], calls[i]
    yield "cross_round_request_order", reseal(data)
    for name in ROUNDS:
        for field in ("previous", "cycles", "requests"):
            def alter(key, value):
                if key == name:
                    if field == "previous":
                        value[field] = "0"*64
                    else:
                        value[field].pop()
            yield field + "_" + name, reseal(decode(files), patch=alter)
    yield "terminal", reseal(decode(files), patch=lambda k, v:
                              v.update(terminal="0"*64) if k == DETAIL else None)
    for name in files:
        yield "noncanonical_" + name, reseal(decode(files), edit=lambda k, v: v[:-1] if k == name else v)


def check(audit, fixture):
    envelope = run_path(str(Path(__file__).with_name("chain.py")))["envelope"]
    files, release = fixture()
    seals = {k: digest(v) for k, v in files.items()}
    counts = Counter()

    def run(packet, ok, label, anchors=None, outer=False):
        before = dict(packet), deepcopy(release), deepcopy(anchors)
        for fn in (envelope, audit) if outer else (envelope,):
            try:
                answer = fn(packet, release, seals=anchors)
            except ValueError as err:
                need(not ok and (fn is not envelope or str(err).startswith("chain_")), label)
            else:
                success = answer["ok"] if type(answer) is dict else type(answer) is tuple and len(answer) == 4
                need(success is ok, label)
                if fn is envelope and ok:
                    reg, cycles, detail, hashes = answer
                    need(raw(reg) == packet[ROOT] and raw(detail) == packet[DETAIL]
                         and raw(cycles) == raw(decode(packet)[OBS]["cycles"])
                         and hashes == {k: digest(v) for k, v in packet.items()}, "projection")
            need(before == (packet, release, anchors), "input mutation")
        counts["controls" if ok else "rejected"] += 1
        counts["integrated"] += int(outer)

    need(reseal(decode(files)) == files, "fixture layout")
    run(files, True, "full", outer=True)
    run(files, True, "full sealed", seals, True)
    run(files, False, "bad external seal", dict(seals, **{OBS: "0"*64}), True)
    run(files, False, "bad external cut seal", dict(seals, **{"Cut09.json": "0"*64}), True)
    for label, packet in defects(files):
        run(packet, False, label, outer=True)
    for label, packet in cut_defects(files):
        run(packet, False, label, outer=True)
    run(close(files, "window_closed", 1, False, False), True, "no cuts")
    before = interrupted_before_seal(files)
    run(before, True, "interrupted before enrollment")
    data = decode(before)
    data[DETAIL]["requests"].append(next(r for r in decode(files)[DETAIL]["requests"]
                                         if r["position"] == 6 and r["kind"] == "entry"))
    run(reseal(data), False, "entry without enrollment")
    data = decode(close(files, "unresolved_review", 6, True, True))
    del data[OBS]["cycles"][5]["batch_publish"]
    run(reseal(data), True, "interrupted publication")
    for reason in ("unknown_screen", "unknown_original_rank", "window_closed", "unresolved_discovery"):
        run(close(files, reason, 5, False, False), True, reason)
        run(close(files, reason, 5, False, True), False, "request during " + reason)
        run(close(files, reason, 5, True, False), False, "kept " + reason)
    stopped = close(files, "guard_closed", 6, True, True)
    need(stopped[ROUNDS[0]] == files[ROUNDS[0]], "changed prefix")
    run(stopped, True, "known halt")
    run(close(files, "guard_closed", 6, False, True), False, "guard without review")
    run(close(files, "time", 6, True, True), True, "retained interruption")
    interrupted = close(files, "time", 6, False, True)
    run(interrupted, True, "halt position requests preserved")
    data = decode(interrupted)
    del data["Cut06.json"]
    run(reseal(data), False, "orphaned interrupted sends")
    for k in ROUNDS:
        mark = decode(stopped)[DETAIL]["halt"] if k == ROUNDS[0] else None
        changed = reseal(decode(stopped), patch=lambda name, obj: obj.update(halt=mark) if name == k else None)
        run(changed, False, "wrong halt block")
    lost = reseal(decode(interrupted), patch=lambda name, obj:
                  obj.update(requests=[r for r in obj["requests"] if r["position"] != 6])
                  if name == ROUNDS[1] else None)
    run(lost, False, "dropped interrupted sends")
    data = decode(interrupted)
    data[DETAIL]["requests"].append(next(r for r in decode(files)[DETAIL]["requests"]
                                         if r["position"] == 7))
    run(reseal(data), False, "request after halt")
    data = decode(stopped)
    data[OBS]["cycles"][6] = decode(files)[OBS]["cycles"][6]
    run(reseal(data), False, "restart")
    data = decode(stopped)
    data[OBS]["cycles"][6]["review_ns"] = 0
    run(reseal(data), False, "partial missing")
    return dict(counts)
