"""Synthetic-only challenge of aligned calculations and the joint read/write sequence."""
import collections
from copy import deepcopy
import hashlib
import itertools
import json
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace as NS

assert sys.version_info[:2] == (3, 12) and __debug__
HOME = Path(__file__).resolve().parent
T = NS(**run_path(str(HOME / "earlier.py")))
V = NS(**run_path(str(HOME / "bounds.py")))
Q, A, B = T.Q, T.A, T.B
DIGEST = "479cd153a5b41cffc2df9a9a91f9355824cc91bc3cfcd797abf8a36e2cfc64af"
RAW = T.pinned(T.ROOT / "aligned/compare.py", DIGEST)
FUNCS = {"align", "grouped", "build", "check", "half"}
M = T.isolate(RAW, FUNCS, dict(collections=collections, c=T.C, o=T.CONVERT, r=T.R))
TRANSLATE = dict(missing="missing", complete="known", late_base_only="base_only", late_end_only="end_only",
                 late_both="both_fail", aligned="aligned", won="aligned_wins", lost="aligned_losses", tied="aligned_ties")


def cross(items, direct=True):
    ref = T.aggregate(items)
    actual = M.build(T.wrap(items), collections.Counter(), A, B, ref)
    if direct:
        expected = M.grouped(items, A, B, ref["paired"])
        assert expected == {k: actual[k] for k in V.GROUPS}
    assert V.verify(actual, ref)
    independently = Q.oracle(items)
    pairs = list(Q.trace(items))
    for group, label in (("paired", "all"), ("other_risk_pass", "both")):
        members = [p for p in pairs if label == "all" or Q.P.VETO <= p[1]["start"].votes]
        assert len(members) == actual[group]["starts"]
        for key, horizon in (("primary", "early"), ("secondary", "late")):
            got, oracle = actual[group][key], independently[label][horizon]
            assert all(got[k] == oracle[t] for k, t in TRANSLATE.items())
            aligned = [p for p in members if Q.classify(p, horizon)[0] == "aligned"]
            for cost in Q.P.LIMITS:
                for i, side in enumerate(("strong", "other")):
                    hits = sum(Q.P.paid(Q.P.ratio(p[i], horizon), cost) for p in aligned)
                    assert got[side + "_" + cost] == hits
    return actual


def rejected(action):
    try:
        action()
    except ValueError:
        return True
    raise AssertionError("expected rejection")


def scenarios():
    n = 0
    for rows, _ in itertools.chain(Q.grid(), Q.missing()):
        cross(rows[::-1])
        n += 1
    for rows in Q.alternatives():
        cross(rows[::-1])
    for rows, _, _ in Q.reversals():
        cross(rows)
    later = cross(Q.alternatives()[2])
    assert later["other_risk_pass"]["starts"] == 0 and later["paired"]["primary"]["lost"] == 1
    # Check the opposite ordering: a veto-qualified first control must stay selected.
    first = Q.pair(veto=True, right_price=110.)
    first.extend(dict(v, at=v["at"] + 1) for v in Q.pair(rival="c", veto=False, right_price=90.)
                 if v["pool"][0] == "c0")
    kept = cross(first)
    assert kept["other_risk_pass"]["primary"]["lost"] == 1
    # Competing strong candidates cannot replace the original either.
    another = Q.pair(left_price=90.)
    another.extend(dict(v, pool=("sibling",), at=v["at"] + 1) for v in Q.pair(left_price=110.)
                   if v["pool"][0] == "a0")
    assert cross(another)["paired"]["primary"]["lost"] == 1
    # Mixed clocks, veto status, cost outcomes and exact ties.
    mixed = []
    for i, (b, end, risk, s, o) in enumerate(itertools.product((0, 31), (30, 31), (False, True),
                                                                 (98, 100, 101.5, 103.2), (98, 100, 101.5, 103.2))):
        mixed.extend(Q.pair(i, base=b, early=end, late=61 - end, veto=risk, left_price=s, right_price=o,
                            left_late=o, right_late=s))
    cross(mixed)
    for limit in Q.P.LIMITS.values():
        for shift in (-1, 0, 1):
            rows = Q.pair(left_price=limit.numerator + shift, right_price=limit.numerator - shift)
            for v in rows:
                if v["cycle"] == 1001:
                    v["price"] = float(limit.denominator)
            cross(rows)
    cross(Q.pair(left_price=100.0000001, right_price=100.00000001))
    assert cross([])["paired"]["starts"] == 0
    return {"boundary_and_missing_schedules": n, "original_membership_checks": 6, "reversals": 4,
            "mixed_pairs": len(mixed) // 8, "threshold_pairs": 6, "smaller_than_one_ppm": True}


def integrity():
    original, doubled = T.duplicate_fixture()
    previous = T.aggregate(original)
    assert rejected(lambda: M.build(T.wrap(doubled), collections.Counter(), A, B, previous))
    assert not cross(doubled, direct=False)["clean"]
    conflicted = Q.pair()
    extra = dict(conflicted[2], at=conflicted[2]["at"] + 1, cycle=2500, price=77.)
    assert not cross(conflicted + [extra])["clean"]
    missing = Q.pair()
    missing[-1]["history"] = False
    assert not cross(missing)["clean"]
    direct = T.aggregate(original)
    direct["paired"]["primary"]["wins"] = 999
    assert rejected(lambda: M.grouped(original, A, B, direct["paired"]))
    totals = cross(original)
    mutations = [("missing", 1), ("complete", 0), ("aligned", 0), ("won", 0), ("lost", 1), ("tied", 1),
                 ("late_both", 1), ("late_base_only", 1), ("late_end_only", 1),
                 ("strong_standard", 0), ("other_standard", 1), ("other_stress", 1)]
    for key, bad in mutations:
        q = deepcopy(totals)
        q["paired"]["primary"][key] = bad
        assert rejected(lambda: V.verify(q, previous))
    return dict(duplicate_change_rejected=True, same_read_duplicate_dirty=True,
                conflicts_dirty=True, missing_history_dirty=True, altered_summaries_rejected=len(mutations) + 1)


def thresholds():
    blocks = []
    # 30 pairs, 24 aligned, 16 aligned winners. Equal stress and win counts.
    for i in range(5):
        items = []
        for n in range(6):
            aligned = n < (4 if i == 0 else 5)
            hit = n < (4 if i == 0 else 3)
            items.extend(Q.pair(n, base=0 if aligned else 31, left_price=104 if hit else 98))
        blocks.append(cross(items))
    assert M.half(blocks) == V.half(blocks) and all(x["passed"] for x in M.half(blocks).values())
    cases = 0
    for n, k, win, stress, clean in itertools.product((5, 6, 7), (3, 4, 5), (3, 4), (3, 4), (True, False)):
        if max(win, stress) > k:
            continue
        candidate = deepcopy(blocks)
        candidate[0]["clean"] = clean
        for g in V.GROUPS:
            x = candidate[0][g]
            x["starts"] = n
            x["primary"].update(complete=n, aligned=k, late_base_only=n - k, won=win, lost=k - win,
                                strong_standard=stress, strong_stress=stress)
        assert M.half(candidate) == V.half(candidate)
        cases += 1
    original = M.half(blocks)
    for q in blocks:
        q["paired"]["secondary"]["won"] = 0
        q["other_risk_pass"]["secondary"]["won"] = 0
    assert M.half(blocks) == original
    return {"threshold_cases": cases + 1, "secondary_cannot_change_decision": True}


class MemoryPath:
    def __init__(self, storage, key):
        self.storage = storage
        self.key = key

    def __truediv__(self, name):
        return MemoryPath(self.storage, self.key + "/" + name)

    def exists(self):
        return self.key in self.storage


def joint(interrupt):
    # Exercise main's "joint" branch with all reads, writes, time and paths replaced by memory fixtures.
    raw = T.wrap(Q.pair())
    seen = []
    memory = {}
    base = MemoryPath(memory, "primary")
    alignment = MemoryPath(memory, "aligned")
    design = {"synthetic": True}
    memory["aligned/Design.json"] = T.encode({"spec": design})
    checksum = lambda b: hashlib.sha256(b).hexdigest()
    pin = checksum(memory["aligned/Design.json"])

    def read_rows(start, end):
        assert (start, end) == (A, B)
        seen.append("read")
        return raw, collections.Counter()

    def conversion(rows, bad, a, b):
        assert rows is raw
        seen.append("convert")
        return T.CONVERT.convert(rows, bad, a, b)

    def stage(path, name, payload):
        seen.append(path.key)
        if interrupt and path is alignment:
            raise ValueError("synthetic interruption")
        content = T.encode(payload)
        assert (path / name).key not in memory
        memory[(path / name).key] = content
        return checksum(content)

    review = NS(decode=json.loads, enc=T.encode, observe=T.R.observe, source=read_rows)
    operator = NS(convert=conversion, STARTS=[A], SECONDS=7200, validate=lambda reference: None,
                  place=lambda name, payload: stage(base, name, payload))
    namespace = dict(r=review, c=T.C, o=operator, collections=collections, sys=sys, print=lambda *a, **k: None,
                     time=NS(time=lambda: B + 30), D=alignment, E=base, REFERENCE="synthetic-design",
                     sha=checksum, design=lambda: design, blob=lambda p: memory[p.key],
                     put=lambda name, payload: stage(alignment, name, payload))
    run = T.isolate(RAW, FUNCS | {"main"}, namespace)
    call = lambda: run.main(["joint", pin, "0"])
    if interrupt:
        rejected(call)
        assert "aligned/block-0.json" not in memory
    else:
        call()
        second = json.loads(memory["aligned/block-0.json"])
        assert second["parent"] == checksum(memory["primary/block-0.json"])
    assert "primary/block-0.json" in memory
    rejected(call)
    assert seen == ["read", "convert", "primary", "convert", "aligned"]
    return True


def final_gate():
    # Independent groups can fail while the original half still passes its own test.
    def inputs(risk=True, gap=0):
        items = [q for i in range(10) for q in Q.pair(i, veto=risk, early=gap)]
        items += [Q.item("filler", t, 10000 + t, 100, set()) for t in range(0, 7200, 180)]
        return T.aggregate(items), cross(items)
    original, unrestricted = inputs()
    assert T.C.half([original] * 5)["all_met"]
    variants = {"normal": (original, unrestricted), "no_veto_subset": inputs(False), "late_primary": inputs(gap=31),
                "parent_failure": (dict(original, max_gap_seconds=181), unrestricted)}
    for scenario, length in [("normal", 10), ("normal", 5), ("no_veto_subset", 10),
                             ("late_primary", 10), ("parent_failure", 10)]:
        memory, captured = {}, []
        base, linked = MemoryPath(memory, "primary"), MemoryPath(memory, "aligned")
        design = {"synthetic": True}
        memory["aligned/Design.json"] = T.encode(dict(spec=design))
        sha = lambda obj: hashlib.sha256(obj).hexdigest()
        pin = sha(memory["aligned/Design.json"])
        ids = []
        for i in range(length):
            parent, counts = variants[scenario if i >= 5 else "normal"]
            summary = dict(parent, start=A + i * 7200, end=B + i * 7200)
            name = "block-" + str(i) + ".json"
            raw = T.encode(dict(block=i, summary=summary))
            memory[(base / name).key] = raw
            raw = T.encode(dict(key=i, parent=sha(raw), counts=counts, pin=pin))
            memory[(linked / name).key] = raw
            ids.append(sha(raw))
        fake = dict(r=NS(decode=json.loads), o=NS(half=T.C.half), collections=collections, sys=sys,
                    print=lambda *a, **k: None, D=linked, E=base, sha=sha, design=lambda: design,
                    blob=lambda path: memory[path.key], put=lambda name, payload: captured.append(payload))
        run = T.isolate(RAW, {"main", "check", "half"}, fake)
        run.main(["report", pin, *ids])
        assert captured[0]["possible_follow_up"] == (scenario == "normal" and length == 10)
        assert rejected(lambda: run.main(["report", pin, "wrong", *ids[1:]]))
    return {"positive_control": 1, "incomplete_or_failed_controls": 4, "wrong_input_hash_rejected": 5}


if __name__ == "__main__":
    print(json.dumps(dict(scope="Synthetic only", method_sha256=DIGEST, oracle_seal=T.SEAL,
                          scenarios=scenarios(), integrity=integrity(), gates=thresholds(),
                          one_read_and_original_first=joint(False), original_survives_failed_second_write=joint(True),
                          same_summary_controls=T.identical_originals(M), final_conditions=final_gate()), sort_keys=True, indent=2))
