"""Independent position adapter. Frozen sources and caller-supplied synthetic rows only."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path


PROTOCOL = Path(__file__).resolve().parents[2] / "protocol"
PINS = {
    "Protocol.md": "281ac7f9d9c6f324f4a55b1232d7e61abae8be82e54e243eca23ed114fd8990e",
    "controls/schedule.py": "9408ecd6d75b312162c55033071310a511de578f2779dda077fc3d3a0634ecb5",
}
for name, digest in PINS.items():
    if sha256((PROTOCOL / name).read_bytes()).hexdigest() != digest:
        raise ValueError("protocol changed")
_schedule = run_path(str(PROTOCOL / "controls/schedule.py"))["schedule"]

WINDOW_US = 1_800_000_000
ENVELOPE = {"start_us", "until_us", "cycles"}
CYCLE = {"position", "screen_us", "review_us", "rows"}
ROW = {"slot", "coin", "pool", "amount", "selected", "preflight", "started", "attempt"}


def _shape(data, names):
    if type(data) is not dict or any(type(k) is not str for k in data) or data.keys() != names:
        raise ValueError("unexpected record shape")


def schedule(envelope):
    """Validate the fixed positions and time window. Never inspect outcomes."""
    _shape(envelope, ENVELOPE)
    start, end, cycles = (envelope[k] for k in ("start_us", "until_us", "cycles"))
    if type(start) is not int or type(end) is not int or not 0 < start < end <= start + WINDOW_US:
        raise ValueError("invalid registration window")
    if type(cycles) is not list or len(cycles) != 12:
        raise ValueError("exactly twelve explicit positions required")
    previous = None
    original = []
    for i, cycle in enumerate(cycles, 1):
        _shape(cycle, CYCLE)
        if type(cycle["position"]) is not int or cycle["position"] != i:
            raise ValueError("positions must remain consecutive and in order")
        screen, review, rows = (cycle[k] for k in ("screen_us", "review_us", "rows"))
        if rows is None:
            if screen is not None or review is not None:
                raise ValueError("missing cycle has a claimed clock")
            original.append(dict(position=i, rows=None))
            continue
        if type(rows) is not list or type(screen) is not int or type(review) is not int:
            raise ValueError("incomplete cycle")
        if not start <= screen <= review < end or (previous is not None and screen <= previous):
            raise ValueError("screen or review is out of order or outside the window")
        previous = screen
        projected = []
        for row in rows:
            _shape(row, ROW)
            if row["attempt"] is not None and type(row["attempt"]) is not dict:
                raise ValueError("expected an attempt object or null")
            projected.append({key: value for key, value in row.items() if key != "attempt"})
        original.append(dict(position=i, rows=projected))
    return _schedule(original)


def _fixture():
    start = 1_700_000_000_000_000
    cycles = []
    for i in range(1, 13):
        at = start + (i - 1)*60_000_000
        row = dict(slot=1, coin=i, pool=100+i, amount=(500000, 750000, 820000)[(i-1)%3],
                   selected=True, preflight=True, started=False, attempt=None)
        cycles.append(dict(position=i, screen_us=at, review_us=at+1, rows=[row]))
    return dict(start_us=start, until_us=start+WINDOW_US, cycles=cycles)


def proof():
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def reject(envelope):
        try:
            schedule(envelope)
        except ValueError:
            require(True, "rejected malformed input")
        else:
            raise ValueError("invalid envelope admitted")

    baseline = _fixture()
    full = schedule(baseline)
    require([row["arm"] for row in full] == list("ABBABAABABBA"), "changed arms")
    for index in range(12):
        test = _fixture()
        test["cycles"][index]["rows"] = []
        empty = schedule(test)
        require(empty[index]["state"] == "skipped" and empty[index+1:] == full[index+1:],
                "empty position shifted later assignments")
        test["cycles"][index].update(rows=None, screen_us=None, review_us=None)
        missing = schedule(test)
        require(missing[:index] == full[:index] and all(x["state"] == "unresolved"
                for x in missing[index:]), "missing position replaced")
        del test["cycles"][index]
        reject(test)
    for field, value, reason in (("selected", False, "not_selected"), ("started", True, "already_started"),
                                 ("preflight", None, "preflight_unknown"),
                                 ("preflight", False, "preflight_blocked")):
        test = _fixture()
        test["cycles"][3]["rows"][0][field] = value
        test["cycles"][4]["rows"][0]["coin"] = 4
        result = schedule(test)
        require(result[3]["rows"][0]["state"] == reason and result[4]["rows"][0]["state"] == "repeat",
                "a prior skip was silently replaced")
    for field, value in (("coin", None), ("slot", None), ("slot", 1), ("slot", 3)):
        test = _fixture()
        rows = test["cycles"][5]["rows"]
        rows.append(dict(rows[0], slot=2, coin=99, pool=199))
        rows[1][field] = value
        result = schedule(test)
        require(result[5]["rows"][0]["state"] == "assigned" and
                all(item["state"] == "unresolved" for item in result[5:]), "invalid prior order")
    test = _fixture()
    for cycle in test["cycles"]:
        cycle["rows"][0]["attempt"] = dict(status="failed", selected=False, amount=1)
    require(schedule(test) == full, "attempt changed prospective schedule")
    test = _fixture()
    rows = test["cycles"][0]["rows"]
    rows.extend(dict(rows[0], slot=i, coin=50+i, pool=200+i) for i in (2, 3, 4))
    reject(test)
    rows[0]["selected"] = False
    require([r["state"] for r in schedule(test)[0]["rows"]] ==
            ["not_selected", "assigned", "assigned", "assigned"], "wrong selected cap")

    start, end = baseline["start_us"], baseline["until_us"]
    for change in (dict(start_us=True), dict(start_us=start-1), dict(start_us=end),
                   dict(until_us=end+1), dict(until_us=float(end)), dict(extra=None)):
        reject(dict(baseline, **change))
    for change in (dict(position=True), dict(position=2), dict(screen_us=start-1),
                   dict(screen_us=True), dict(review_us=start-1), dict(review_us=end),
                   dict(review_us=float(start)), dict(rows=None), dict(rows=[], extra=True)):
        test = _fixture()
        test["cycles"][0].update(change)
        reject(test)
    for change in (dict(coin=True), dict(pool=0), dict(amount=500000.0), dict(preflight=0),
                   dict(selected=1), dict(started=None), dict(attempt=[]), dict(extra=True)):
        test = _fixture()
        test["cycles"][0]["rows"][0].update(change)
        reject(test)
    for names, depth in ((ENVELOPE, 0), (CYCLE, 1), (ROW, 2)):
        for key in names:
            test = _fixture()
            first = test["cycles"][0]
            target = (test, first, first["rows"][0])[depth]
            del target[key]
            reject(test)
    test = _fixture()
    test["cycles"][1]["screen_us"] = start
    reject(test)
    test["cycles"][1].update(screen_us=None, review_us=None, rows=None)
    test["cycles"][2]["screen_us"] = start
    reject(test)
    test = _fixture()
    test["cycles"][0]["review_us"] = start
    test["cycles"][11].update(screen_us=end-1, review_us=end-1)
    require(schedule(test) == full, "inclusive screen, exclusive cutoff")
    test["cycles"][0]["review_us"] = test["cycles"][1]["screen_us"]+1
    require(schedule(test) == full, "review overlap changed assignment")
    return {
        "checks": checks,
        "decision": "Preserve all twelve positions and the original selected slots. A missing cycle, order or identity prevents later assignments.",
        "disproof": "A known empty cycle consumes one position. Refusal, later success or a change of pool and amount cannot reassign a previously seen coin.",
        "limits": "Only the supplied shape, chronology and synthetic assignments are checked. Caller verifies actual registration, preflight, identity, order and outcomes.",
    }
