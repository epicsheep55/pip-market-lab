"""PIP-461. Isolate a stricter HTTP freshness gate after the body is read.

Require the original header guard first. Add only an ASCII Age syntax check
and elapsed time from header observation to the end of the response. The
Date and Age values describe the HTTP message, not the quote's market time.
"""
from collections import Counter
from itertools import product
import json
from pathlib import Path
from runpy import run_path


NS = 1_000_000_000


def post_read_ok(*, age, date_ns, wall_ns, header_mono_ns, finish_mono_ns, ttl=8):
    """Inputs are captured values. None for Age means the field was absent."""
    if type(ttl) is not int or ttl < 0 or any(type(n) is not int for n in
            (date_ns, wall_ns, header_mono_ns, finish_mono_ns)):
        return False
    raw = "0" if age is None else age
    if type(raw) is not str:
        return False
    raw = raw.strip(" \t")
    if not (raw.isascii() and raw.isdecimal()):
        return False
    digits = raw.lstrip("0") or "0"
    if len(digits) > len(str(ttl)):
        return False
    elapsed = finish_mono_ns - header_mono_ns
    date_age = wall_ns - date_ns
    # Both estimates refer to the same header instant. Never add one age to the other.
    initial = max(int(digits) * NS, date_age)
    return elapsed >= 0 and date_age >= -5 * NS and initial + elapsed <= ttl * NS


def check():
    archived = run_path(str(Path(__file__).with_name("headers.py")))
    original, _ = archived["guards"]()
    verdict, anchor = archived["verdict"], archived["T"]

    def compare(age, date_age, transfer_ns, jump_ns=0):
        inputs = dict(age=age, date_age=date_age)
        before = verdict(original, **inputs) == "pass"
        after = before and post_read_ok(
            age=age, date_ns=(anchor - date_age) * NS, wall_ns=anchor * NS,
            header_mono_ns=20 * NS, finish_mono_ns=20 * NS + transfer_ns)
        # For comparison only, show why rerunning the wall check can be misleading.
        wall_recheck = verdict(original, delay=(transfer_ns + jump_ns) / NS, **inputs) == "pass"
        return before, after, wall_recheck

    assert compare(None, 7, NS)[:2] == (True, True)
    assert compare("0", 7, NS + 1)[:2] == (True, False)
    assert compare("8", 0, 0)[:2] == (True, True)
    assert compare("8", 0, 1)[:2] == (True, False)
    assert compare("0", 8, 1)[:2] == (True, False)
    assert compare("7", 7, NS)[:2] == (True, True)
    assert compare("0", -5, NS)[:2] == (True, True)
    assert compare("0", -6, NS)[:2] == (False, False)
    assert compare(None, None, 0)[:2] == (False, False)
    assert compare("0", 0, -1)[:2] == (True, False)
    assert compare("0", 2, NS, 6 * NS) == (True, True, False)
    assert compare("0", 7, 2 * NS, -2 * NS) == (True, False, True)
    assert compare("7", 0, 2 * NS) == (True, False, True)

    valid = [None, "0", "00", " 0\t", "3", "7", "8", "9"]
    invalid = ["+1", "-0", "0_1", "\u0661", "1.0", "2, 2", ""]
    totals = Counter()
    for age, date_age, duration in product(valid + invalid,
                                           [-6, -5, 0, 3, 7, 8, 9], [0, 1, NS // 2, NS, 2 * NS]):
        before, after, _ = compare(age, date_age, duration)
        if age in valid:
            # Independent oracle: test each upper bound separately.
            fits = (-5 <= date_age and date_age * NS <= 8 * NS - duration
                    and int(age or 0) * NS <= 8 * NS - duration)
            assert after == fits
        else:
            assert not after
        if not before:
            assert not after
            totals["blocked_at_headers"] += 1
        elif after:
            totals["kept"] += 1
        elif age in invalid:
            totals["rejected_age_syntax"] += 1
        else:
            totals["expired_during_transfer"] += 1
    assert sum(totals.values()) == 525
    return dict(pin=archived["PIN"], synthetic_grid=dict(totals), explicit_cases=13,
                wall_jump_disagreements=2, newly_allowed=0, market_age_known=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
