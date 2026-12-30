"""Synthetic review-only checks against the corrected PIP-464 derive function.

Only one to three nominee rows differ from the required blank calendar in
each case. Opening results are outside the review schema. An admission is
reserved for the same length regardless of what happens at D+1.
"""

from pathlib import Path
from hashlib import sha256
import json
import runpy

SOURCE = Path(__file__).resolve().parents[3] / "ideas/next/validated.py"
PIN = "22fce0433550d555be6c5bbff5e0d6a8659287c896e17dad0249a34c9407796a"
END = 8736


def require(ok, detail):
    if not ok:
        raise ValueError(f"Admission clock mismatch: {detail}")


def fixture(hold, sparse):
    rows = []
    for d in range(0, END, 6):
        status = sparse.get(d, "blank")
        pick = ("", 0) if status == "blank" else ("BNB", hold)
        row = dict(d=d, known_by=3600 * d + 1800, kucoin=pick, binance=pick, status=status)
        if status in ("admitted", "prior_refusal", "open_refusal"):
            row["prior_ok"] = (True, True, True, status != "prior_refusal")
        rows.append(row)
    return rows


def verify():
    require(sha256(SOURCE.read_bytes()).hexdigest() == PIN, "recheck changed source")
    module = runpy.run_path(str(SOURCE))
    require((module["WARM"], module["END"], module["BLOCK"]) == (168, END, 2184), "calendar")
    derive = module["derive"]
    accepted, rejected = [], []

    def test(name, rows, expected_error=None):
        try:
            derive(rows)
        except ValueError as error:
            require(expected_error and str(error) == expected_error, (name, str(error)))
            rejected.append(name)
        else:
            require(expected_error is None, ("accepted invalid case", name))
            accepted.append(name)

    bad = "inconsistent disposition"
    first = fixture(24, {0: "admitted"})
    test("first_D_zero", first)
    test("missing_first_label", first[1:], "incomplete review calendar")
    test("warmup_is_not_a_review", [dict(first[0], d=-6, known_by=-19800), *first[1:]],
         "wrong review time")
    test("wrong_D_plus_30_receipt", [dict(first[0], known_by=1799), *first[1:]],
         "wrong receipt bound")
    cases = {}
    for hold, last_blocked, first_free, last, late in ((24, 24, 30, 8706, 8712),
                                                        (72, 72, 78, 8658, 8664)):
        tag = str(hold) + "h_"
        require(last_blocked < 1 + hold < first_free and first_free - last_blocked == 6, tag)
        require(last + 1 + hold == END - 5 and late + 1 + hold == END + 1, tag)
        test(tag + "first_free", fixture(hold, {0: "admitted", last_blocked: "reserved",
                                                first_free: "admitted"}))
        test(tag + "premature_release", fixture(hold, {0: "admitted", last_blocked: "admitted"}), bad)
        # The initial test assumed a disposition error first. A purported
        # reserved/late row also omitted the four checks owed on a free clock.
        # Retain those exact cases and separately alter just the status field.
        missing = "four typed prior checks required"
        test(tag + "free_but_no_checks", fixture(hold, {0: "admitted", first_free: "reserved"}), missing)
        excess = fixture(hold, {0: "admitted", first_free: "admitted"})
        excess[first_free // 6]["status"] = "reserved"
        test(tag + "excess_reservation", excess, bad)
        test(tag + "prior_refusal_releases", fixture(hold, {0: "prior_refusal", 6: "admitted"}))
        test(tag + "admission_still_reserved_at_6", fixture(hold, {0: "admitted", 6: "reserved"}))
        test(tag + "opening_outcome_as_disposition", fixture(hold, {0: "open_refusal", 6: "admitted"}), bad)
        test(tag + "opening_outcome_as_override",
             [dict(first_row, opening_refusal=True) if first_row["d"] == 0 else first_row
              for first_row in fixture(hold, {0: "admitted", 6: "admitted"})], bad)
        # Test cutoff on a free clock, separately from the precedence of an active slot.
        test(tag + "last_legal", fixture(hold, {last: "admitted"}))
        test(tag + "last_no_checks", fixture(hold, {last: "late"}), missing)
        false_late = fixture(hold, {last: "admitted"})
        false_late[last // 6]["status"] = "late"
        test(tag + "last_mislabeled_late", false_late, bad)
        test(tag + "first_illegal", fixture(hold, {late: "late"}))
        test(tag + "first_illegal_admitted", fixture(hold, {late: "admitted"}), bad)
        test(tag + "reserved_precedes_late", fixture(hold, {last: "admitted", late: "reserved"}))
        test(tag + "late_before_reserved", fixture(hold, {last: "admitted", late: "late"}), bad)
        cases[str(hold)] = dict(through=hold + 1, last_blocked=last_blocked, first_free=first_free,
                                last_legal=last, first_late=late, last_expiry=last + 1 + hold)
    require(len(accepted) == 13 and len(rejected) == 21, "case counts")
    return dict(first_D=0, hours=cases, valid_accepted=accepted, invalid_rejected=rejected,
                opening_outcomes_in_decision_schema=False, bookings_checked=0, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
