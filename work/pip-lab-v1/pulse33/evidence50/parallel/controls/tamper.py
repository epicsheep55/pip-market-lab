"""Fictional endpoint challenges for the receipt clock verifier. No file reads."""

from copy import deepcopy


def _stamp(ns):
    return f"2028-04-03T10:12:45.{ns:09d}Z"


def _packet(intervals, expected):
    flags = dict(research_only=True, orders=0)
    jobs = []
    for i, (left, right) in enumerate(intervals, 1):
        jobs.append(dict(**flags, name=f"study-{i}", folder=f"fiction_{i}", pid=300 + i,
                         began_ns=left, finished_ns=right, began_utc=_stamp(left),
                         finished_utc=_stamp(right), wall_ms=round((right - left) / 1e6, 3),
                         cpu_ms=0.0, reference_equal=True))
    return dict(**flags, jobs=jobs, worker_count=len(jobs), lab_relative=True,
                start=_stamp(0), end=_stamp(800_000_000), all_overlapped=expected > 0,
                simultaneous_window_ms=round(max(expected, 0) / 1e6, 3))


def proof(test):
    """Pass in clocks.proof. Every recorded name denotes one checked case."""
    passed = []

    def accept(label, receipt, peak, common, review=False):
        untouched = deepcopy(receipt)
        result = test(receipt)
        if not (receipt == untouched and result["workers"] == len(receipt["jobs"])
                and type(result["peak"]) is int and result["peak"] == peak
                and type(result["common_ns"]) is int and result["common_ns"] == common
                and result["swept_common_ns"] == max(0, common)
                and bool(result["review_needed"]) is review):
            raise AssertionError(label)
        passed.append(label)
        return result

    def refuse(label, receipt):
        try:
            test(receipt)
        except ValueError:
            passed.append(label)
        else:
            raise AssertionError(label)

    ms = 1_000_000
    tick = 15_625_000
    two = [(10 * ms, 20 * ms), (20 * ms, 30 * ms)]
    accept("single_task", _packet(two[:1], 10 * ms), 1, 10 * ms)
    accept("strict_gap", _packet([two[0], (21 * ms, 30 * ms)], -ms), 1, -ms)
    touch = _packet(two, 0)
    accept("touching_endpoints", touch, 1, 0)
    tiny = _packet([two[0], (20 * ms - 1, 30 * ms)], 1)
    accept("one_ns_rounded_zero", tiny, 2, 1)
    refuse("rounded_zero_hides_overlap", dict(tiny, all_overlapped=False))
    refuse("touching_claimed_overlap", dict(touch, all_overlapped=True))

    # Different jobs establish the latest start (50) and earliest finish (60).
    five = [(a * ms, b * ms) for a, b in [(10, 70), (20, 60), (50, 80), (10, 65), (40, 90)]]
    sample = _packet(five, 10 * ms)
    accept("five_clipped", sample, 5, 10 * ms)
    accept("unsorted_task_list", dict(sample, jobs=sample["jobs"][::-1]), 5, 10 * ms)
    sixth = _packet(five + [(52 * ms, 57 * ms)], 5 * ms)
    sixth["jobs"][-1].update(name="extra-study", folder="illustrative_directory")
    accept("sixth_distinct_directory", sixth, 6, 5 * ms)
    refuse("sixth_keeps_old_window", dict(sixth, simultaneous_window_ms=10.0))
    accept("nonjoint_local_peaks", _packet(five + [(61 * ms, 66 * ms)], -ms), 5, -ms)
    refuse("missing_job", dict(sample, jobs=sample["jobs"][:-1]))
    refuse("count_bool", dict(sample, worker_count=True))
    refuse("empty_jobs", _packet([], 0))
    refuse("utc_outer_inversion", dict(sample, start=_stamp(900 * ms)))
    refuse("orders_bool", dict(sample, orders=False))
    refuse("batch_flag_as_int", dict(sample, all_overlapped=1))
    refuse("negative_common_ms", dict(touch, simultaneous_window_ms=-0.001))
    for label, change in (
        ("reused_pid", dict(pid=302)), ("pid_bool", dict(pid=True)),
        ("repeated_name", dict(name="study-2")), ("job_orders", dict(orders=1)),
        ("job_scope", dict(research_only=1)), ("disputed_reference", dict(reference_equal=False)),
        ("utc_epoch_substitution", dict(began_utc="1970-01-01T00:00:00.000000000Z")),
        ("utc_outside_end", dict(finished_utc=_stamp(800 * ms + 1))),
        ("utc_job_inverted", dict(finished_utc=_stamp(10 * ms - 1))),
        ("utc_invalid_calendar", dict(began_utc="2028-02-31T10:12:45.010000000Z")),
        ("utc_missing_digit", dict(began_utc="2028-04-03T10:12:45.01000000Z")),
        ("monotonic_start_bool", dict(began_ns=True)),
        ("monotonic_zero_width", dict(finished_ns=10 * ms)),
        ("monotonic_inverted", dict(finished_ns=9 * ms)),
        ("wall_mismatch", dict(wall_ms=60.001)), ("cpu_negative", dict(cpu_ms=-0.001)),
        ("cpu_nan", dict(cpu_ms=float("nan"))), ("cpu_sub_microsecond", dict(cpu_ms=0.0001)),
    ):
        modified = deepcopy(sample)
        modified["jobs"][0].update(change)
        refuse(label, modified)

    # A shifted origin is identifiable only relative to a second clock or task.
    epoch = 1_700_000_000_000_000_000
    shifted = deepcopy(sample)
    for job in shifted["jobs"]:
        job["began_ns"] += epoch
        job["finished_ns"] += epoch
    accept("common_origin_unidentifiable", shifted, 5, 10 * ms)
    shifted["jobs"][0] = sample["jobs"][0]
    refuse("mixed_origins_old_claim", shifted)
    accept("mixed_origins_flagged", dict(shifted, all_overlapped=False, simultaneous_window_ms=0.0),
           4, 20 * ms - epoch, True)
    for label, change, warning in (
        ("utc_one_tick", dict(finished_utc=_stamp(70 * ms + tick)), False),
        ("utc_tick_plus_ns", dict(finished_utc=_stamp(70 * ms + tick + 1)), True),
        ("cpu_one_tick", dict(cpu_ms=75.625), False),
        ("cpu_tick_plus_us", dict(cpu_ms=75.626), True),
    ):
        modified = deepcopy(sample)
        modified["jobs"][0].update(change)
        accept(label, modified, 5, 10 * ms, warning)
    return dict(checks=len(passed), passed=passed,
                limit="Uniform monotonic shifts preserve every duration. Task folders need separate pins.")
