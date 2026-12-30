"""PIP-467. Exercise the frozen health reader using in-memory fixtures only."""
import ast
import hashlib
import sys
from pathlib import Path


ORIGINAL = "f590fbdcf1001f6ebc6189f6d9af090e4a3c876b45bfc5646ef7235eb70fe1dd"
NOW = 1_800_000_000
NAMES = tuple(f"test{i}" for i in range(12))


class MemoryPath:
    def __init__(self, name=""):
        self.name = name

    def __truediv__(self, key):
        if self.name or key not in {"STOP", "DISARM", "supervisor.json", "guardian.json", "status.json"}:
            raise AssertionError(key)
        return MemoryPath(key)

    def exists(self):
        if self.name not in ("STOP", "DISARM"):
            raise AssertionError(self.name)
        return self.name == "DISARM"


def functions(records):
    data = Path(__file__).with_name("original_health.txt").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != ORIGINAL:
        raise AssertionError("Frozen health source changed")
    tree = ast.parse(data)
    expected = ["_integer", "_fresh", "_timing", "_returned", "health"]
    if not all(type(node) is ast.FunctionDef for node in tree.body) or [node.name for node in tree.body] != expected:
        raise AssertionError("Unexpected definitions")
    env = {
        "__builtins__": {fn.__name__: fn for fn in (
            any, bool, dict, float, int, isinstance, len, list, max, min, set, str, type
        )},
        "Path": MemoryPath,
        "read": lambda path: records[path.name],
        "AGENTS": NAMES,
        "healthy": lambda row, now: bool(row and row["mock_online"]),
        "live_count": lambda workers, now: len({x["pid"] for x in workers.values() if x["mock_online"]}),
    }
    exec(compile(tree, "original_health.txt", "exec"), env)
    return env["_fresh"], env["health"]


def verify():
    if sys.version_info[:2] != (3, 12):
        raise AssertionError("Use Python 3.12")
    records = {}
    fresh, health = functions(records)
    totals = {}

    def check(group, case, actual, expected):
        if actual != expected:
            raise AssertionError((group, case, actual, expected))
        totals[group] = totals.get(group, 0) + 1

    def sample(*, status_at=NOW, row_at=NOW, interval=30, coverage=True, pulse_age=0):
        records["guardian.json"] = dict(pid=10, supervisor_pid=11, guardian_id="g",
                                        state="running", at=NOW - pulse_age)
        records["supervisor.json"] = dict(pid=11, guardian_pid=10, worker_pid=12,
                                          guardian_id="g", run_id="r", state="running",
                                          at=NOW - pulse_age)
        workers = {name: dict(pid=n, last_pid=n, ballots=1, last_vote="NO", last_source="live",
                              last_at=NOW, started_at=NOW - 900, mock_online=True)
                   for n, name in enumerate(NAMES, start=50)}
        records["status.json"] = dict(
            pid=12, run_id="r", phase="watching", paper=False, mode="live", at=status_at,
            interval=interval, cycle=5, workers=workers, sources={}, risk_outage=False,
            feed_outages=0, fault_streak=0,
            scans=[dict(at=row_at, quote_coverage=coverage, source="live", cycle=5)],
        )
        result = health(MemoryPath(), now=NOW)
        return tuple(result[key] for key in ("connected", "recent_market_batch",
                                             "healthy", "jupiter_recent_quotes"))

    all_good = (True, True, True, True)
    no_quote = (True, True, True, False)
    old_status = (True, False, False, False)
    disconnected = (False, False, False, False)
    for limit in (10, 60, 135, 420):
        for age, accepted in ((-3, False), (-2, True), (limit, True), (limit + 1, False)):
            check("fresh", (limit, age), fresh(NOW - age, NOW, limit) is accepted, True)
    for age, ok in ((-3, False), (-2, True), (10, True), (11, False)):
        check("pulse", age, sample(pulse_age=age), all_good if ok else disconnected)
    for age, ok in ((-3, False), (-2, True), (60, True), (61, False), (60.5, False), (59.5, True)):
        check("scan", age, sample(row_at=NOW - age), all_good if ok else no_quote)
    for interval, limit in ((30, 135), (0, 135), (31, 136), (315, 420), (600, 420),
                            (None, 135), (True, 135), (315.0, 135), ("315", 135),
                            (-1, 135), (2**63, 135)):
        for age, ok in ((-3, False), (-2, True), (limit, True), (limit + 1, False)):
            check("status", (interval, age), sample(status_at=NOW - age, interval=interval),
                  all_good if ok else old_status)
    bad = (None, "1800000000", False, True, 0, -1, 10**11, float("inf"), float("-inf"),
           float("nan"), [], {})
    for value in bad:
        check("bad_scan", value, sample(row_at=value), no_quote)
        check("bad_status", value, sample(status_at=value), old_status)
    for value, now in ((True, 1), (0, 1), (10**11, 10**11), ("1", 1)):
        check("bad_direct", value, fresh(value, now, 60) is False, True)
    for value in (True, False, 1, 0, 1.0, "True", "true", None, {}, [True]):
        check("coverage", value, sample(coverage=value), all_good if value is True else no_quote)
    # Direct counterexample. The scan is fresh, but its entry leg has expired.
    check("leg_age", (55, 50, 10),
          (sample(row_at=NOW - 10), fresh(NOW - 65, NOW, 60), fresh(NOW - 60, NOW, 60)),
          (all_good, False, True))
    return totals


if __name__ == "__main__":
    counts = verify()
    print(sum(counts.values()), counts)
