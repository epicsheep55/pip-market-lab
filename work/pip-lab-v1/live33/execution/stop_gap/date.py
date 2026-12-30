"""PIP-461. Date ambiguity in a synthetic v2 header recovery. No HTTP calls."""
from email.utils import format_datetime, formatdate, parsedate_to_datetime
import json
from pathlib import Path
from runpy import run_path


def recovery_cue(headers):
    """Permit a *new* case-only recovery cue only for one canonical GMT date.

    Diagnostic precondition, never a replacement for the v2 age and body tests.
    Lowercase and absent encodings stay on their existing path.
    """
    encoding, value = headers.get("content-encoding"), headers.get("date")
    if (type(encoding) is not str or not encoding.isascii() or encoding == "identity"
            or encoding.lower() != "identity" or type(value) is not str
            or len(value) != 29 or not value.isascii()):
        return False
    try:
        stamp = parsedate_to_datetime(value)
        return stamp.tzinfo is not None and format_datetime(stamp, usegmt=True) == value
    except (ValueError, TypeError, OverflowError):
        return False


def check():
    trial = run_path(str(Path(__file__).resolve().parents[1] / "body_trial.py"))
    before, v2 = trial["H"]["run"], trial["make_runner"]()
    clean = ("verified", 2, True)
    assert before(False, {}) == v2(True, {}) == clean
    accepted, held, additional_holds, kept = 0, 0, 0, 0
    for side in (0, 1):
        instant = trial["H"]["T"] + 2 * side
        good = formatdate(instant, usegmt=True)
        old = formatdate(instant - 60, usegmt=True)
        flat = good + ", " + old
        spaced = good + " , " + old
        assert parsedate_to_datetime(flat).tzinfo is None
        assert parsedate_to_datetime(good[:-4]).tzinfo is None
        assert parsedate_to_datetime(spaced) == parsedate_to_datetime(good)
        for value, expected in (
                (good, True), (old, False), (flat, False), (old + ", " + good, False),
                (good[:-4], False), (spaced, True), (old + " , " + good, False),
                (good + " (extra)", True), (good[:-3] + "+0000", True)):
            headers = {"content-encoding": "Identity", "date": value}
            changes = {side: {"headers": headers}}
            assert before(False, changes)[2] is False
            result = v2(True, changes)
            assert result[2] is expected
            assert result[1] == (2 if expected else side + 1)
            if expected:
                assert result == clean
                accepted += 1
            else:
                held += 1
            cue = result[2] and recovery_cue(headers)
            assert cue == (value == good)
            kept += int(cue)
            additional_holds += int(result[2] and not cue)
        for encoding in ("identity", None, "gzip", "identity, identity"):
            assert not recovery_cue({"date": good, "content-encoding": encoding})
    assert (accepted, held, additional_holds, kept) == (8, 10, 6, 2)
    return dict(mixed_cases=accepted + held, v2_passed=accepted, v2_held=held,
                canonical_recoveries=kept, additional_holds=additional_holds,
                flattened_duplicate="held", spaced_duplicate="accepted_by_v2",
                no_zone="held", live_frequency_known=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
