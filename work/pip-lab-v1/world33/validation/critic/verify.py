"""Offline US equity schedule challenge. Expected dates come from Proof.md."""
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from collections import Counter
from hashlib import sha256
import json
import runpy

HERE = Path(__file__).resolve().parent
DAY = timedelta(days=1)
TICK = timedelta(microseconds=1)
MONTHS = (20, 19, 22, 21, 20, 21, 22, 21, 21, 22, 20, 22)
HOLIDAYS = {101, 119, 216, 403, 525, 619, 703, 907, 1126, 1225}
EARLY = {1127, 1224}
FEED_CHECKS = (("2026-11-27", "0001-01-01T00:00:00Z", "invalid_time"),
               ("2026-11-27", "2026-11-27T04:59:59.999999Z", "future_date"),
               ("2026-11-27", "2026-11-27T05:00:00Z", "delayed"),
               ("2026-07-02", "2026-07-02T03:59:59.999999Z", "future_date"),
               ("2026-07-02", "2026-07-02T04:00:00Z", "delayed"))


def oracle():
    """Construct all core sessions in local time. Convert to UTC only after dating each."""
    year = {}
    for n in range(365):
        d = date(2026, 1, 1) + n * DAY
        code = 100 * d.month + d.day
        if d.weekday() >= 5 or code in HOLIDAYS:
            continue
        offset = -4 if 308 <= code < 1101 else -5
        ny = timezone(timedelta(hours=offset))
        end = datetime(d.year, d.month, d.day, 13 if code in EARLY else 16, tzinfo=ny)
        year[d.isoformat()] = end.astimezone(UTC)
    months = Counter(t.month for t in year.values())
    if tuple(months[m] for m in range(1, 13)) != MONTHS or len(year) != 251:
        raise AssertionError("calendar source reconciliation")
    return year


def z(t):
    return t.isoformat().replace("+00:00", "Z")


def sample(day, venue="XNAS", kind="close"):
    return dict(source="fixture", country="US", venue=venue, symbol="SYNTHETIC",
                name="Artificial calendar fixture", kind="common", isin=None, issuer_id=None,
                sector=None, asof=day, currency="USD", price="12.34", price_kind=kind,
                prior=None, prior_asof=None, volume=None)


def challenge(api):
    year = oracle()
    counts = Counter()
    failures = []

    def expect(group, label, got, wanted):
        counts[group] += 1
        if type(got) is not type(wanted) or got != wanted:
            failures.append([group, label, repr(got)[:100], repr(wanted)[:100]])

    def invoke(name, *args, **kwargs):
        try:
            return api[name](*args, **kwargs)
        except Exception as error:
            return {"exception": type(error).__name__}

    prev = None
    for n in range(365):
        day = (date(2026, 1, 1) + n * DAY).isoformat()
        answer = invoke("session", "US", day)
        if day in year:
            end = year[day]
            expect("core", day, answer.get("end_utc", False) if isinstance(answer, dict) else answer, z(end))
            for t, wanted in ((end - TICK, prev), (end, day), (end + TICK, day)):
                expect("edge", z(t), invoke("latest", "US", z(t)), wanted)
            for off in (-5, -4, 2, 9):
                t = end.astimezone(timezone(timedelta(hours=off))).isoformat()
                expect("offset", t, invoke("latest", "US", t), day)
            prev = day
        else:
            expect("closed", day, answer, None)
        expect("carry", day, invoke("latest", "US", day + "T23:59:59Z"), prev)
    for bad in ("2026-02-29", "2026-11-31", "2026-04-00", "2026-05-3",
                "2026-11-27T18:00:00Z", "20261127", "2026-W48-5", "", None, 0, True):
        expect("bad_date", repr(bad), invoke("session", "US", bad), None)
    invalid = ("2026-11-27", "2026-11-27T18:00:00", "2026-11-27T18:00:00+24:00",
               "2026-11-27T18:00:00-00:60", "2026-11-27X18:00:00Z",
               "2026-11-27T18:00:60Z", "2026-11-31T18:00:00Z", "", None, True, 1,
               "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:00-14:00")
    for bad in invalid:
        expect("bad_clock", repr(bad), invoke("latest", "US", bad), None)
    def observed(group, label, row, cutoff, state=None, eligible=False, lag=None, latest=None, **kw):
        result = invoke("assess", row, cutoff, **kw)
        counts[group] += 1
        expected = {"realtime": False, "close_eligible": eligible}
        if state is not None:
            expected["state"] = state
        if lag is not None:
            expected["lag_sessions"] = lag
        if latest is not None:
            expected["latest"] = latest
        if not isinstance(result, dict):
            failures.append([group, label, "non-dict", "dict"])
            return
        for key, value in expected.items():
            if key not in result or type(result[key]) is not type(value) or result[key] != value:
                failures.append([group, label, key, repr(result.get(key))[:100], repr(value)])
        return result

    prev = None
    for day, end in year.items():
        now, stamp = z(end + 2*TICK), z(end + TICK)
        for venue in ("XNAS", "XNYS"):
            observed("current", venue+day, sample(day, venue), now, "latest_close",
                     True, 0, day, retrieved_utc=stamp)
            observed("exact", venue+day, sample(day, venue), z(end), "latest_close",
                     False, 0, day, retrieved_utc=z(end))
            if prev:
                observed("previous", venue+day, sample(prev, venue), now, "stale_close",
                         False, 1, day, retrieved_utc=stamp)
                observed("earlier_receipt", venue+day, sample(prev, venue), now, "stale_close",
                         False, 1, day, retrieved_utc=z(year[prev]+TICK))
        prev = day

    day = "2026-11-27"
    now = "2026-11-27T18:02:00Z"
    seen = "2026-11-27T18:01:00Z"
    early = "2026-11-27T17:59:59.999999Z"
    later = "2026-11-27T18:02:00.000001Z"
    middle = "2026-11-27T18:01:00.000001Z"
    for field, val, wanted in (("asof", "2026-11-26", "non_session"),
                               ("asof", "2026-11-30", "future_date"),
                               ("asof", None, "missing_date"), ("asof", "2026-11-31", "invalid_date"),
                               ("price", None, "missing_price"), ("price", "-2", "invalid_price"),
                               ("price", "0", "invalid_price"), ("price", "NaN", "invalid_price"),
                               ("price", "Infinity", "invalid_price"), ("price", True, "invalid_price"),
                               ("price_kind", "holding", "holding"), ("price_kind", "reference", "reference"),
                               ("price_kind", "delayed", "undated_feed")):
        observed("classification", field+repr(val), {**sample(day), field:val}, now, wanted,
                 retrieved_utc=seen)
    for venue in ("XNAS", "XNYS"):
        row = sample(day, venue)
        observed("timing", venue+" before end", row, early, "before_close", retrieved_utc=early)
        observed("timing", venue+" future retrieval", row, now, "future_retrieval", retrieved_utc=later)
        observed("timing", venue+" future feed", row, now, "future_feed", retrieved_utc=seen, feed_utc=later)
        observed("timing", venue+" missing receipt", row, now, "latest_close")
        observed("timing", venue+" receipt before end", row, now, retrieved_utc=early)
        observed("timing", venue+" feed before end", row, now, retrieved_utc=seen, feed_utc=early)
        observed("timing", venue+" feed after receipt", row, now, retrieved_utc=seen, feed_utc=middle)
        observed("timing", venue+" local date next day", row, "2026-11-28T03:02:00+09:00",
                 "latest_close", True, 0, day, retrieved_utc="2026-11-27T13:01:00-05:00")
        observed("timing", venue+" sub-microsecond future", row, now,
                 retrieved_utc="2026-11-27T18:02:00.0000001Z")
        for value in invalid:
            observed("malformed", venue+" cutoff "+repr(value), row, value, "invalid_time",
                     retrieved_utc=seen)
            if value is not None:
                observed("malformed", venue+" received "+repr(value), row, now, "invalid_time",
                         retrieved_utc=value)
                observed("malformed", venue+" feed "+repr(value), row, now, "invalid_time",
                         retrieved_utc=seen, feed_utc=value)
    for kind in ("holding", "delayed", "reference"):
        observed("other", kind+" dated", sample(day,kind=kind), now, retrieved_utc=seen,
                 feed_utc="2026-11-27T18:00:30Z")
    for country, venue in (("IL", "XNAS"), ("US", "XTAE"), ("JP", "XNYS"), ("US", "XTKS")):
        observed("mismatch", country+venue, {**sample(day, venue), "country":country}, now,
                 retrieved_utc=seen)
    for holiday, previous in (("2026-04-03", "2026-04-02"), ("2026-07-03", "2026-07-02")):
        for venue in ("XNAS", "XNYS"):
            observed("limited_dtc", venue+holiday, sample(holiday, venue), holiday+"T23:00:00Z",
                     "non_session", retrieved_utc=holiday+"T22:00:00Z")
            observed("limited_dtc", venue+previous, sample(previous, venue), holiday+"T23:00:00Z",
                     "latest_close", True, 0, previous, retrieved_utc=holiday+"T22:00:00Z")
    for day, old in (("2026-10-12", "2026-10-08"), ("2026-11-11", "2026-11-09")):
        for venue in ("XNAS", "XNYS"):
            observed("no_settlement", venue+day, sample(old, venue), day+"T23:00:00Z",
                     "stale_close", False, 2, day, retrieved_utc=z(year[old]+TICK))
    for stamp in ("2026-12-27T21:00:00-05:00", "2026-12-28T02:00:00Z",
                  "2026-12-28T09:30:00-05:00"):
        expect("overnight", stamp, invoke("latest", "US", stamp), "2026-12-24")
    for day, effective in (("2026-03-09", "2026-03-05"), ("2026-11-02", "2026-10-29"),
                           ("2026-11-27", "2026-11-24"), ("2026-12-28", "2026-12-23")):
        for venue in ("XNAS","XNYS"):
            observed("transition", venue+day, sample(effective,venue), z(year[day]+TICK),
                     "stale_close", False, 2, day, retrieved_utc=z(year[effective]+TICK))
    for value, state in (("0001-01-01T00:00:00Z", "invalid_time"),
                         ("0001-01-01T04:59:59.999999Z", "invalid_time"),
                         ("0001-01-01T05:00:00Z", "future_date")):
        observed("year_floor", value, sample("2026-11-27"), "2026-11-27T23:00:00Z",
                 state, retrieved_utc=value)
    for venue in ("XNA\u017f", "XNY\u017f"):
        observed("lookalike", ascii(venue), sample("2026-11-27", venue), now,
                 "unsupported", retrieved_utc=seen)
    for day, stamp, state in FEED_CHECKS:
        observed("delayed_local_day", stamp, sample(day,kind="delayed"), day+"T23:00:00Z",
                 state, retrieved_utc=day+"T22:00:00Z", feed_utc=stamp)
    return dict(cases=sum(counts.values()), groups=dict(counts), failures=failures,
                scheduled_sessions=len(year), closing_utc_hour_counts={
                    str(k):v for k,v in sorted(Counter(t.hour for t in year.values()).items())})


def first():
    receipt = json.loads((HERE / "First.json").read_text(encoding="utf8"))
    original = HERE.parent / "Original.txt"
    if receipt["sessions_sha256"] != sha256(original.read_bytes()).hexdigest():
        raise AssertionError("changed historical source")
    assess = runpy.run_path(str(original))["assess"]
    errors = []
    for retrieval, expected in receipt["retrieved_and_result"]:
        try:
            answer = assess(sample(receipt["effective"], receipt["venue"]), receipt["cutoff"],
                            retrieved_utc=retrieval)["state"]
        except OverflowError:
            answer = "OverflowError"
        if answer != expected:
            raise AssertionError("historical receipt mismatch")
        errors.append(answer)
    accepted = [assess(sample("2026-11-27", venue), "2026-11-27T18:02:00Z",
                       retrieved_utc="2026-11-27T18:01:00Z")["close_eligible"]
                for venue in ("XNA\u017f", "XNY\u017f")]
    if errors != ["OverflowError", "OverflowError", "future_date"] or accepted != [True, True]:
        raise AssertionError("historical failures lost")
    stale_feed = [assess(sample(day,kind="delayed"),day+"T23:00:00Z",
                         retrieved_utc=day+"T22:00:00Z",feed_utc=stamp)["state"]
                  for day, stamp, state in FEED_CHECKS if state!="delayed"]
    if stale_feed != ["delayed"]*3:
        raise AssertionError("historical delayed label")
    return {"old_underflow_count":errors.count("OverflowError"), "old_lookalikes_eligible":sum(accepted),
            "old_inconsistent_feed_labels":len(stale_feed)}


def verify():
    current = HERE.parent / "sessions.py"
    result = challenge(runpy.run_path(str(current)))
    if result["failures"]:
        raise AssertionError(result["failures"][:10])
    result["original"] = first()
    result["sessions_sha256"] = sha256(current.read_bytes()).hexdigest()
    return result


if __name__ == "__main__":
    print(json.dumps(verify(), allow_nan=False, sort_keys=True))
