"""Check every subset of the 12 declared slots and several timing contradictions."""

from pathlib import Path
import runpy


def check():
    module = runpy.run_path(str(Path(__file__).with_name("check.py")))
    validate, require = module["check"], module["require"]
    first, ready, rows = module["synthetic"]()
    complete = 0
    for mask in range(1 << 12):
        selected = [rows[i] for i in range(12) if mask & (1 << i)]
        report = validate(first, ready, selected)
        edge = mask.bit_length()
        gaps = [17738 + i for i in range(edge) if not mask & (1 << i)]
        tail = list(range(17738 + edge, 17750))
        require(report["interior_or_leading_gaps"] == gaps and report["unobserved_tail"] == tail
                and report["missing"] == gaps + tail and report["first_count"] == (mask & 1)
                and report["observed"] == mask.bit_count(), "gap misclassified")
        require(report["complete_sequence"] == (mask == 4095), "wrong completion")
        complete += report["complete_sequence"]
    reversed_clock = dict(rows[-1], at=rows[-2]["at"] - .01)
    baseline_changed = dict(ready, first_observed_cycle=17739)
    cases = [
        (ready, rows[:-1] + [reversed_clock]),
        (ready, [rows[1], rows[0], *rows[2:]]),
        (ready, rows[:-1] + [rows[-2]]),
        (baseline_changed, rows),
        (ready, rows[:-1] + [dict(rows[-1], cycle=17750)]),
        (ready, [dict(rows[0], cycle=17737), *rows[1:]]),
        (ready, [dict(rows[0], at=first["at"]), *rows[1:]]),
    ]
    for r, packet in cases:
        try:
            validate(first, r, packet)
        except ValueError:
            continue
        raise AssertionError("contradiction accepted")
    return {"subsets": 4096, "complete": complete, "incomplete": 4096 - complete,
            "contradictions_rejected": len(cases)}


if __name__ == "__main__":
    print(check())
