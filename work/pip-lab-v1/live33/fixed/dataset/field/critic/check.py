"""Synthetic one-pair misuse checks. No public reader, study, scoring or transport."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path


HERE = Path(__file__).resolve().parent
CONTROL = HERE.parents[2] / "evidence50/field/second.py"
MARKER = "synthetic_private_marker"
HEAD = {"method", "bps", "amount", "event", "reason"}
PAIR = HEAD | {"begin_us", "buy_us", "sale_us", "finish_us", "batch_us", "pair_us",
               "minimum", "exact_lot", "checks_ok", "fresh_now"}
UNIT = 500000


def need(condition, what):
    if not condition:
        raise AssertionError(what)


def reject(action, what):
    try:
        action()
    except ValueError as exc:
        need(MARKER not in str(exc), "exception echoed input")
    else:
        raise AssertionError(what)


def first_failure():
    # A field grammar is not a privacy boundary. Do not invoke the study reader.
    source = CONTROL.read_bytes()
    need(sha256(source).hexdigest() == "122e9a2582f5bfbbe4df505e6b0c2a7ea1fcbf6ddee7b5e40557caeb270262fa",
         "public schema drift")
    grammar = "[a-z][a-z0-9_]{0,47}"
    need(grammar.encode() in source and b'first_code=obs["reason"]' in source
         and re.fullmatch(grammar, MARKER), "unrestricted reason counterexample")
    old = HERE / "First.txt"
    need(sha256(old.read_bytes()).hexdigest() ==
         "c4a0d108787cf771829246a2de7d24a5fb56005171e73f7e6ce62f146e1598bc",
         "original collector changed")
    first = run_path(str(old))["Pair"]
    p = first("build", UNIT, *stamp(0))
    p.start("entry", "build", 75, UNIT, *stamp(100_000))
    p.receive("entry", UNIT, 1000000, 992500, *stamp(200_000))
    p.start("sale", "build", 75, 992500, *stamp(2_200_000))
    need(p.fail("entry_refused", "split_refused")["event"] == "entry_refused",
         "retained pending sale counterexample")
    p = first("order", UNIT, *stamp(0))
    p.start("entry", "order", 74, UNIT, *stamp(100_000))
    need(p.fail("unsupported", "exit_candidate_bad_bps")["reason"] == "exit_candidate_bad_bps",
         "retained generic event counterexample")


class Tagged(str):
    """Even an apparent approved code cannot carry a caller's object."""
    private = MARKER

    def __hash__(self):
        raise AssertionError("hashed arbitrary caller object")

    def __repr__(self):
        raise AssertionError("formatted arbitrary caller object")


def stamp(offset):
    return 1_800_000_000_000_000 + offset, (60_000_000 + offset)*1000


def check():
    first_failure()
    pair = run_path(str(HERE.parent / "collector.py"))["Pair"]
    totals = dict(valid_pairs=0, blocked_terminal_reuse=0, retained_dispatches=0,
                  withheld_arbitrary_reasons=0, invalid_transitions=0, independent_copies=0,
                  legacy_wrong_direction=2, opposite_reasons_masked=0, indistinguishable_origins=0,
                  blocked_completed_rewrites=0, generic_wrong_leg_masked=0,
                  split_without_dispatch_masked=0, matching_split_preserved=0)
    for method, bps in (("order", 74), ("build", 75)):
        other, other_bps = ("build", 75) if method == "order" else ("order", 74)
        nominal = 1_000_000
        lot = nominal - nominal*bps//10000
        sale = lot//2
        back = sale - sale*bps//10000
        header = dict(method=method, bps=bps, amount=UNIT)

        def open_pair():
            return pair(method, UNIT, *stamp(0))

        def entry(p):
            p.start("entry", method, bps, UNIT, *stamp(100_000))

        def received(p):
            p.receive("entry", UNIT, nominal, lot, *stamp(200_000))

        def reverse(p):
            p.start("sale", method, bps, lot, *stamp(2_200_000))

        def returned(p):
            p.receive("sale", lot, sale, back, *stamp(2_300_000))

        def finish(p):
            return p.finish(*stamp(2_400_000), True, True)

        def ready(stage):
            p = open_pair()
            for action in (entry, received, reverse, returned)[:stage]:
                action(p)
            return p

        positive = ready(4)
        need(positive.measures() is None, "measurements visible before finish")
        visible = finish(positive)
        # Two independent assignments with the same supplied values have no
        # observable provenance difference. Only the caller can bind the asset.
        twin = ready(4)
        need(finish(twin) == visible and twin.measures() == positive.measures(),
             "unexpected outward identity")
        totals["indistinguishable_origins"] += 1
        need(type(visible) is dict and set(visible) == PAIR and visible["event"] == "pair"
             and visible["minimum"] == back and visible["minimum"] != sale
             and all(visible[k] == v for k, v in header.items())
             and all(visible[k] is True for k in ("checks_ok", "exact_lot", "fresh_now")),
             "nominal output leaked or minimum changed")
        totals["valid_pairs"] += 1
        expected_legs = {}
        for name, raw, quoted, minimum, start, end in (
            ("entry", UNIT, nominal, lot, 100_000, 200_000),
            ("sale", lot, sale, back, 2_200_000, 2_300_000)
        ):
            expected_legs[name] = dict(amount=raw, nominal=quoted, minimum=minimum,
                                       dispatch_us=stamp(start)[0], dispatch_ns=stamp(start)[1],
                                       receipt_us=stamp(end)[0], receipt_ns=stamp(end)[1])
        views = positive.measures()
        need(type(views) is dict and views == expected_legs and
             all(type(leg) is dict and all(type(n) is int for n in leg.values())
                 for leg in views.values()), "wrong leg alias")
        views["entry"]["minimum"] = 0
        views["sale"].clear()
        views["raw"] = MARKER
        visible["reason"] = MARKER
        visible["minimum"] = 0
        need(positive.measures() == expected_legs, "mutable result exposed internals")
        totals["independent_copies"] += 1
        for event in ("entry_refused", "sale_refused", "unsupported", "aborted", "timeout",
                      "invalid", "expired"):
            # Each call attacks a newly completed pair, without another prior misuse.
            done = ready(4)
            final = finish(done)
            sealed = json.dumps(final, sort_keys=True)
            reject(lambda: done.fail(event, "split_refused"), "completed pair rewritten")
            need(sealed == json.dumps(final, sort_keys=True) and done.measures() == expected_legs
                 and done.last_dispatch == stamp(2_200_000), "terminal evidence changed")
            totals["blocked_completed_rewrites"] += 1
        reject(lambda: finish(positive), "pair emitted twice")
        totals["blocked_terminal_reuse"] += 1

        for code in ("entry_candidate_bad_bps", "exit_bridge_alternatives3", "split_refused"):
            need(open_pair().fail("unsupported", code)["reason"] == "unknown",
                 "undispatched split retained")
            totals["split_without_dispatch_masked"] += 1
        for side, stage, at in (("entry", 1, 100_000), ("sale", 3, 2_200_000)):
            refusal = side + "_refused"
            wrong_label = ("exit" if side == "entry" else "entry") + "_candidate_bad_bps"
            for incorrect in (wrong_label, Tagged("split_refused"), [MARKER], {MARKER: 1}):
                out = ready(stage).fail(refusal, incorrect)
                need(out == dict(header, event=refusal, reason="unknown") and
                     type(out["reason"]) is str, "crossed or tagged reason")
            totals["opposite_reasons_masked"] += 1
            for code in (wrong_label, wrong_label.replace("candidate", "bridge"),
                         wrong_label.split("_")[0] + "_split_refused"):
                prefix = "entry" if side == "entry" else "exit"
                correct = prefix + "_" + code.split("_", 1)[1]
                for current in (stage, stage + 1):
                    out = ready(current).fail("unsupported", code)
                    need(out == dict(header, event="unsupported", reason="unknown"),
                         "generic event retained impossible leg")
                    totals["generic_wrong_leg_masked"] += 1
                    valid = ready(current).fail("unsupported", correct)
                    need(valid == dict(header, event="unsupported", reason=correct),
                         "matched split discarded")
                    totals["matching_split_preserved"] += 1
            for reason in ("split_refused", MARKER, "unsupported_"+MARKER, "arbitrary text",
                           "timeout\n", "X"*100, "π", "0"):
                p = ready(stage)
                result = p.fail(refusal, reason)
                expected = "split_refused" if reason == "split_refused" else "unknown"
                need(type(result) is dict and result == dict(header, event=refusal, reason=expected),
                     "failure projection leaked or changed")
                totals["withheld_arbitrary_reasons"] += int(reason != expected)
                need(p.measures() is None, "refused leg details visible")
                saved = json.dumps(result, sort_keys=True)
                for retry in (lambda: p.start("entry", method, bps, UNIT, *stamp(4_500_000)),
                              lambda: p.fail(refusal, "unsupported"), lambda: finish(p)):
                    reject(retry, "closed attempt reused")
                    totals["blocked_terminal_reuse"] += 1
                need(p.last_dispatch == stamp(at) and json.dumps(result, sort_keys=True) == saved,
                     "refusal or spacing overwritten")
                totals["retained_dispatches"] += 1

        # One changed observation must close this attempt. Later correct callbacks
        # cannot repair the failed sequence or unlock an entry retry.
        wrong = (
            (0, lambda p: p.start("sale", method, bps, UNIT, *stamp(100_000))),
            (0, lambda p: p.start("entry", other, other_bps, UNIT, *stamp(100_000))),
            (0, lambda p: p.start("entry", method, other_bps, UNIT, *stamp(100_000))),
            (0, lambda p: p.start("entry", method, bps, 820000, *stamp(100_000))),
            (0, lambda p: received(p)),
            (1, lambda p: p.start("entry", method, bps, UNIT, *stamp(2_300_000))),
            (1, lambda p: p.receive("sale", UNIT, nominal, lot, *stamp(200_000))),
            (1, lambda p: p.receive("entry", UNIT+1, nominal, lot, *stamp(200_000))),
            (1, lambda p: p.receive("entry", UNIT, nominal, nominal+1, *stamp(200_000))),
            (1, lambda p: p.receive("entry", UNIT, nominal, True, *stamp(200_000))),
            (1, lambda p: p.receive("entry", UNIT, 2**64, lot, *stamp(200_000))),
            (1, lambda p: p.fail("sale_refused", "split_refused")),
            (1, lambda p: p.fail(MARKER, "unknown")),
            (2, lambda p: p.start("sale", method, bps, nominal, *stamp(2_200_000))),
            (2, lambda p: p.start("sale", method, bps, lot-1, *stamp(2_200_000))),
            (2, lambda p: p.start("sale", other, other_bps, lot, *stamp(2_200_000))),
            (2, lambda p: p.start("entry", method, bps, UNIT, *stamp(2_200_000))),
            (2, lambda p: p.start(MARKER, method, bps, lot, *stamp(2_200_000))),
            (2, lambda p: received(p)),
            (2, lambda p: finish(p)),
            (3, lambda p: p.receive("entry", lot, sale, back, *stamp(2_300_000))),
            (3, lambda p: p.receive("sale", nominal, sale, back, *stamp(2_300_000))),
            (3, lambda p: p.receive("sale", lot, back-1, back, *stamp(2_300_000))),
            (3, lambda p: p.receive("sale", lot, sale, 0, *stamp(2_300_000))),
            (3, lambda p: p.fail("entry_refused", "split_refused")),
            (4, lambda p: returned(p)),
        )
        for phase, bad in wrong:
            p = ready(phase)
            reject(lambda: bad(p), "wrong callback at stage " + str(phase))
            need(p.measures() is None, "partial measures escaped")
            reject(lambda: p.fail("invalid", "unknown"), "contradiction recovered")
            totals["invalid_transitions"] += 1
    return totals


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))

