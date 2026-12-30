"""Simulate 1 ms of scheduling delay after the final proof sample inside a callback."""
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
H = runpy.run_path(str(HERE / "harness.py"))


def check():
    env = H["environment"]()
    require = H["require"]
    late_entry = late_reverse = stale_full = valid_review = 0
    for method in ("Order", "Build"):
        for ordinal in (2, 4, 6):
            # Age 30 on the first dispatch, or age 30 at 2.1 s on the reverse.
            age = 30. if ordinal == 2 else 27.9
            exact = H["exercise"](env, method, mint_age=age)
            paused = H["exercise"](env, method, mint_age=age, after_guard={ordinal: 1_000_000})
            require(paused.review is False, "late evidence survived review")
            if ordinal == 2:
                require(exact.starts == [0] and not exact.row.quote_full, "first exact start")
                require(paused.starts == [1_000_000] and not paused.row.quote_full
                        and paused.row.quote_status == "entry expired market evidence", "late entry")
                late_entry += 1
                continue
            require(exact.starts == [0, 2_100_000_000] and exact.review and exact.row.quote_full,
                    "exact receipt was lost")
            valid_review += 1
            if ordinal == 4:
                require(paused.starts == [0, 2_101_000_000] and not paused.row.quote_full
                        and paused.row.quote_status == "exit expired market evidence", "late reverse")
                late_reverse += 1
            else:
                require(paused.starts == exact.starts and paused.row.quote_full
                        and paused.row.quote_status == "verified", "publication behavior changed")
                stale_full += 1
    return dict(controls=6, pauses=6, late_entry_reader_calls=late_entry,
                late_reverse_reader_calls=late_reverse, verified_then_rejected_at_review=stale_full,
                exact_review_passes=valid_review, expired_review_passes=0, network_requests=0)


if __name__ == "__main__":
    print(check())
