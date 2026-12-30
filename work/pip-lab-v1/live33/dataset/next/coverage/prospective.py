"""PIP-468. Synthetic UTC arithmetic only. No registration or release function."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

PIN = "9024aba2e51bd267f7e68d351aa324946760ad0c9657eaba2b7a140741ef56af"
H = timedelta(hours=1)
DAY = 24 * H
HALF = H / 2
PREREQUISITES = ("independently_dated_final_freeze", "signed_complete_access_and_attempt_registry",
                 "embargo_end", "last_prior_exposure_end", "last_prior_outcome_end",
                 "independent_custodian", "exclusive_reserved_window")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def policy():
    with Path(__file__).resolve().parents[1].joinpath("Prospective.json").open("rb") as stream:
        data = stream.read(4096)
    require(hashlib.sha256(data).hexdigest() == PIN, "prospective specifications changed")
    spec = json.loads(data)
    require(spec["id"] == "PIP-468-prospective-v1" and spec["status"] == "HOLD", "not held")
    require(spec["purpose"] == "Prospective calendar and custody prerequisites for a synthetic-only PIP-464 follow-up",
            "scope changed")
    require(spec["authority"] == dict.fromkeys(("collect", "unseal", "price", "trade"), False)
            and spec["historical_inputs_allowed"] is False, "authority mismatch")
    require(spec["utc_first_date"] is None and spec["prerequisites"] == dict.fromkeys(PREREQUISITES)
            and spec["fresh_sale_credit"] == spec["verified_future_records"] == 0, "assigned or credited")
    require("Even a midnight prerequisite excludes its own day" in spec["start"]
            and "conflict invalidates" in spec["start"], "start rule")
    require(all(text in clause for clause, text in zip(spec["custody"], (
        "before the first warmup hour", "first-receipt records", "sealed through end plus 30 minutes",
        "No imputation", "grants no permission"), strict=True)), "custody clauses")
    cal, clock, bar = (spec[k] for k in ("calendar", "clock", "bar"))
    require(cal["warmup_consecutive_hours"] == 168 and cal["prior_bars_allowed"] == 0
            and cal["reset_between_blocks"] is False, "warmup or reset")
    require(cal["consecutive_blocks"] == 4 and cal["weeks_per_block"] == 13
            and cal["decision_days"] == 4 * 13 * 7 and cal["decision_grid_utc_hours"] == [0, 6, 12, 18],
            "block or phase")
    require(bar["first_receipt_seconds_after_close_inclusive"] == [0, 1800]
            and bar["seconds"] == 3600 and bar["all_symbols_both_feeds_every_hour"]
            and bar["final_required"] and bar["first_revision_only"]
            and bar["real_publication_and_first_receipt_timestamps_required"], "receipt policy")
    require(clock["latest_signal_bar_relative_open_hour"] == -1
            and clock["decision_minutes_after_D"] == clock["custody_until_minutes_after_exclusive_end"] == 30
            and clock["scheduled_entry_open_hours_after_D"] == 1
            and clock["paired_inputs_must_be_received_by_decision"]
            and clock["permitted_hold_hours"] == [24, 72] and clock["extension_or_substitution"] is False
            and "strictly earlier than the overall exclusive end" in clock["last_admission"], "timing policy")
    return spec


def _synthetic_window(events, spec):
    # Test the latest prerequisite on either side of midnight. The embargo
    # ends before warmup starts and contributes no bar to its seven full days.
    require(set(events) == set(PREREQUISITES), "missing prerequisite")
    anchor = max(event.astimezone(UTC) for event in events.values())
    start = (anchor + DAY).replace(hour=0, minute=0, second=0, microsecond=0)
    require(anchor < start <= anchor + DAY and start.date() == anchor.date() + DAY, "strict next day")
    cal = spec["calendar"]
    first = start + cal["warmup_consecutive_hours"] * H
    end = first + cal["decision_days"] * DAY
    require(first == start + 7 * DAY and end == start + 53 * 7 * DAY
            and first.weekday() == start.weekday() == end.weekday(), "whole-week drift")
    require((end - start) // H == cal["hours_per_feed_symbol_including_warmup"] == 8904,
            "hourly record count")
    require((end - start) // H * len(set(spec["feeds"])) * len(set(spec["symbols"]))
            == cal["unique_hourly_records"] == 124656, "two-feed universe")
    boundaries = [first + i * 13 * 7 * DAY for i in range(1, 4)]
    grid = [first + day * DAY + hour * H for day in range(cal["decision_days"])
            for hour in cal["decision_grid_utc_hours"]]
    require(len(grid) == cal["review_times"] == 1456 and grid[-1] == end - 6 * H, "review count")
    require(all(t == first + i * 6 * H and t - 168 * H >= start and t + HALF < t + H
                for i, t in enumerate(grid)), "decision clock")
    require(all(grid[i * 364] == b for i, b in enumerate(boundaries, 1)), "block clock")
    out = {}
    for hold, count, lead in ((24, 1452, 30), (72, 1444, 78)):
        def in_time(d):
            return d + (1 + hold) * H < end
        # An exact equality cannot occur on this six-hour phase. Challenge it
        # off-grid so changing the cutoff from strict to inclusive also fails.
        require(not in_time(end - (1 + hold) * H), "admission at exclusive end")
        admitted = [d for d in grid if in_time(d)]
        require(len(admitted) == count and admitted[-1] == end - lead * H, "last admitted D")
        require(admitted[-1] + (1 + hold) * H == end - 5 * H
                and grid[count] + (1 + hold) * H == end + H, "off-by-one expiry")
        crossing = [sum(d < boundary <= d + (1 + hold) * H for d in admitted)
                    for boundary in boundaries]
        require(crossing == [hold // 6] * 3, "internal boundary incorrectly truncated")
        out[str(hold)] = {"admissible_slots": count, "too_late": len(grid) - count,
                          "last_D_hours_before_end": lead, "last_entry_hours_before_end": lead - 1,
                          "last_expiry_hours_before_end": 5,
                          "eligible_across_internal_boundaries": crossing}
    return start, first, end, out


def check():
    spec = policy()
    # Seven weekdays, warmup containing Feb 29, decision period containing
    # Feb 29, a leap century and a non-leap century. All fixtures are synthetic.
    cases = [datetime(2001, 1, 1, tzinfo=UTC) + i * DAY for i in range(7)]
    cases += [datetime.fromisoformat(s) for s in ("2000-02-28T00:00Z", "2004-02-26T23:59:59Z",
              "1999-12-31T06:00Z", "2100-02-28T00:00Z", "2004-03-01T01:00+02:00")]
    tested = []
    for i, t in enumerate(cases):
        events = {name: t - DAY for name in PREREQUISITES}
        events[PREREQUISITES[i % len(PREREQUISITES)]] = t
        result = _synthetic_window(events, spec)
        require(result[0].date() == t.astimezone(UTC).date() + DAY, "not latest prerequisite")
        tested.append(result)
    require({r[0].weekday() for r in tested[:7]} == set(range(7)), "incomplete weekday set")
    require(tested[7][0] == datetime(2000, 2, 29, tzinfo=UTC)
            and tested[8][0] < datetime(2004, 2, 29, tzinfo=UTC) < tested[8][1]
            and tested[9][1] < datetime(2000, 2, 29, tzinfo=UTC) < tested[9][2]
            and tested[10][0] == datetime(2100, 3, 1, tzinfo=UTC)
            and tested[11][0] == datetime(2004, 3, 1, tzinfo=UTC), "leap or UTC conversion")
    require(all(report == tested[0][3] for _, _, _, report in tested), "date-dependent slots")
    lo, hi = spec["bar"]["first_receipt_seconds_after_close_inclusive"]
    require([lo <= t <= hi for t in (-1, 0, 1800, 1801)] == [False, True, True, False], "receipt edges")
    return {"pin": PIN, "status": "HOLD", "utc_first_date": None, "synthetic_cases": len(cases),
            "weekday_count": 7, "warmup_hours_after_embargo": 168, "review_labels": 1456,
            "decision_phase_minutes_after_label": 30, "sealed_minutes_after_end": 30,
            "records_required": 124656, "by_hold": tested[0][3],
            "verified_future_records": 0, "fresh_sale_credit": 0}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
