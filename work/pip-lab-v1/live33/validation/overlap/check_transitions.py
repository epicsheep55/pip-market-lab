"""One synthetic publication history. No installed modules or state files."""
import runpy
from pathlib import Path


def verify():
    source = runpy.run_path(str(Path(__file__).with_name("check_boundaries.py")))
    start = source["NOW"]
    state = source["MemoryPath"]()
    records = {}
    _, health = source["functions"](records)
    status = records["status.json"] = dict(
        run_id="r", pid=12, mode="live", paper=False, interval=30, phase="watching",
        cycle=40, at=start, progress_at=start, workers={}, sources={},
        scans=[dict(source="live", cycle=40, at=start-2, quote_coverage=True)],
        risk_outage=False, feed_outages=0, fault_streak=0,
    )
    previous = dict(cycle=40, at=start)
    tests = []

    def observe(offset):
        now = start + offset
        records["guardian.json"] = dict(pid=10, supervisor_pid=11, guardian_id="g",
                                        state="running", at=now)
        records["supervisor.json"] = dict(pid=11, guardian_pid=10, worker_pid=12,
                                          guardian_id="g", run_id="r", state="running", at=now)
        status["workers"] = {
            name: dict(pid=i, last_pid=i, ballots=1, last_vote="NO", last_source="live",
                       last_at=start-2, started_at=start-300, mock_online=True)
            for i, name in enumerate(source["NAMES"], 50)
        }
        result = health(state, now=now)
        last_coverage = any(r["cycle"] == status["cycle"] and r["quote_coverage"] is True
                            for r in status["scans"])
        old_monitor_matches = all(status[k] == v for k, v in previous.items())
        tests.append((status["phase"], status["cycle"], status.get("reserved_cycle"),
                      result["last_scan_utc_epoch"] - start, last_coverage,
                      result["jupiter_recent_quotes"], result["healthy"], old_monitor_matches))

    observe(0)
    # Mirror the start-of-scan publication and a later worker-only refresh.
    status.update(scan_started_at=start+20, reserved_cycle=41, phase="scanning", progress_at=start+20)
    observe(20)
    observe(59)
    # Both new rows are noncovered. No generic quote label is present.
    status.pop("reserved_cycle")
    status.update(cycle=41, at=start+62, progress_at=start+62, phase="watching", sources={},
                  scans=[dict(source="live", cycle=41, at=start+t, quote_coverage=False,
                              quote_status=reason)
                         for t, reason in [(60, "rejected"), (61, "skipped")]])
    observe(62)
    expected = [
        ("watching", 40, None, 0, True, True, True, True),
        ("scanning", 40, 41, 0, True, True, True, True),
        ("scanning", 40, 41, 0, True, False, True, True),
        ("watching", 41, None, 62, False, False, True, False),
    ]
    if tests != expected:
        raise AssertionError(tests)
    return tests


if __name__ == "__main__":
    for row in verify():
        print(row)
