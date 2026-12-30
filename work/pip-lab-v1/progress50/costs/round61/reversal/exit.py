"""Verify a recorded 72-hour exit at its earliest supported confirmation time."""
from datetime import datetime, timedelta
from decimal import Decimal as D, Inexact, localcontext


STAMP = "%Y-%m-%dT%H:00Z"
HOUR = timedelta(hours=1)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _hour(text):
    stamp = datetime.strptime(text, STAMP)
    _require(stamp.strftime(STAMP) == text, "Noncanonical UTC hour")
    return stamp


def _positive(value):
    return type(value) is D and value.is_finite() and value > 0


def _price(bar, field):
    raw = bar[field]
    _require(type(raw) is str and raw.strip(), "Missing exit " + field)
    value = D(raw)
    _require(_positive(value), "Invalid exit " + field)
    return value


def confirm(sale, entry_open, exit_bar, rule):
    """No close is read. Only an unresolved intrahour stop requires the low."""
    try:
        with localcontext(prec=96) as ctx:
            ctx.traps[Inexact] = True
            entry, end = _hour(sale["entry"]), _hour(sale["exit"])
            hours = (end - entry) // HOUR
            reason = sale["reason"]
            _require((reason == "time" and hours == 72) or (reason == "stop" and 0 <= hours < 72),
                     "Exit reason and source hour disagree")
            for field in ("feed", "symbol", "hour"):
                if field in exit_bar:
                    _require(exit_bar[field] == sale["exit" if field == "hour" else field],
                             "Exit bar identity mismatch")
            tick, step, units = rule["tick"], rule["step"], sale["units"]
            _require(all(_positive(v) for v in (entry_open, tick, step, units, sale["buy"], sale["sell"])),
                     "Bad quantity, prices or increments")
            _require(all(type(rule[k]) is D and rule[k].is_finite() and rule[k] >= 0
                         for k in ("minimum", "maximum", "quote_min", "quote_max", "min_funds")),
                     "Bad quantity or value bounds")
            _require(units % step == 0 and rule["minimum"] <= units <= rule["maximum"],
                     "Invalid lot")
            ticks, remainder = divmod(entry_open * D("1.001"), tick)
            buy = tick * (ticks + int(remainder != 0))
            _require(sale["buy"] == buy, "Adjusted buy differs")
            opening = _price(exit_bar, "open")
            _require(hours or opening == entry_open, "Entry-hour opening differs")
            threshold = buy * D(".85")
            if reason == "time":
                kind, raw, delay = "time", opening, 0
            elif opening <= threshold:
                kind, raw, delay = "gap", opening, 0
            else:
                _require(_price(exit_bar, "low") <= threshold, "Stop unconfirmed")
                kind, raw, delay = "touch", threshold, 1

            bid = (raw * D(".999") // tick) * tick
            _require(bid > 0 and sale["sell"] == bid and bid % tick == 0, "Invalid adjusted sale")
            _require(max(rule["min_funds"], rule["quote_min"]) <= units * bid <= rule["quote_max"],
                     "Exit value out of bounds")
            _require(type(sale["gross"]) is D and sale["gross"].is_finite()
                     and sale["gross"] == units * (raw - entry_open), "Unadjusted gross differs")
            return dict(at=(end + delay * HOUR).strftime(STAMP), kind=kind, hours=hours, delay=delay)
    except (ArithmeticError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid or incomplete exit evidence") from exc


def tests():
    class OpeningOnly(dict):
        def __getitem__(self, name):
            if name in ("low", "close"):
                raise AssertionError("Later information was read")
            return super().__getitem__(name)

    rule = dict(tick=D(".01"), step=D(".001"), minimum=D(".001"), maximum=D(1),
                min_funds=D(".1"), quote_min=D(".1"), quote_max=D(1), quote_step=D(".17"))
    timed = dict(feed="one", symbol="ABC", entry="2026-01-29T01:00Z", exit="2026-02-01T01:00Z",
                 reason="time", units=D(".006"), buy=D("100.10"), sell=D("99.90"), gross=D(0))
    gap = dict(timed, exit="2026-01-29T04:00Z", reason="stop", sell=D("79.92"), gross=D("-.12"))
    touch = dict(gap, exit=timed["entry"], sell=D("84.99"), gross=D("-.08949"))
    opening, gap_bar = OpeningOnly(open="100"), OpeningOnly(open="80")
    touch_bar = dict(open="100", low="85.085")

    def trial(sale, bar, bounds=rule, start=D(100)):
        return confirm(sale, start, bar, bounds)

    checks = {
        "time at 72": trial(timed, opening) == dict(at=timed["exit"], kind="time", hours=72, delay=0),
        "time before low": trial(timed, dict(open="100", low="10", close="")) == trial(timed, opening),
        "timed gap remains time": trial(dict(gap, exit=timed["exit"], reason="time"), gap_bar)["kind"] == "time",
        "gap loss": trial(gap, gap_bar) == dict(at=gap["exit"], kind="gap", hours=3, delay=0),
        "gap equality": trial(dict(touch, exit=gap["exit"]), OpeningOnly(open="85.085"))["kind"] == "gap",
        "touch at entry": trial(touch, touch_bar) ==
            dict(at="2026-01-29T02:00Z", kind="touch", hours=0, delay=1),
        "last touch": trial(dict(touch, exit="2026-02-01T00:00Z"), dict(open="101", low="50")) ==
            dict(at=timed["exit"], kind="touch", hours=71, delay=1),
        "inclusive quote": trial(gap, gap_bar, dict(rule, quote_min=D(".47952"), quote_max=D(".47952")))
                           == trial(gap, gap_bar),
        "buy rounded up": trial(dict(timed, buy=D("100.11"), gross=D("-.000006")), opening,
                                start=D("100.001"))["kind"] == "time",
    }
    for name, valid in checks.items():
        assert valid, name
    count = len(checks)
    for args in (
        (dict(timed, reason="stop"), opening), (dict(gap, reason="time"), gap_bar),
        (dict(gap, exit="2026-01-29T00:00Z"), gap_bar), (dict(gap, exit="2026-01-29T01:01Z"), gap_bar),
        (dict(timed, reason="other"), opening), (dict(timed, buy=D("100.11")), opening),
        (dict(timed, sell=D("99.91")), opening), (dict(gap, gross=touch["gross"]), gap_bar),
        (dict(gap, units=D(".0061")), gap_bar), (gap, gap_bar, dict(rule, maximum=D(".005"))),
        (gap, gap_bar, dict(rule, minimum=D(".007"))), (gap, gap_bar, dict(rule, min_funds=D(".48"))),
        (gap, gap_bar, dict(rule, quote_max=D(".47"))), (gap, gap_bar, dict(rule, quote_min=D(".48"))),
        (gap, gap_bar, dict(rule, tick=D(0))), (gap, dict(open="80", feed="two")),
        (gap, dict(open="80", hour=timed["exit"])), (gap, dict(open="80", symbol="XYZ")),
        (touch, dict(open="99", low="80")), (touch, dict(open="100", low="85.0851")),
        (touch, dict(open="100")), (touch, dict(open="100", low="0")),
        (touch, dict(open="100", low="NaN")), (timed, {}), (timed, dict(open="Infinity")),
        (timed, opening, rule, D(0)), (dict(timed, gross=None), opening),
    ):
        try:
            trial(*args)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Invalid synthetic exit accepted")
    return count
