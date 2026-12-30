"""Pure metadata-only challenge. All item numbers and timestamps are invented controls."""
from copy import deepcopy
from datetime import datetime, timedelta
from itertools import permutations
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
NEWS = "2026-12-30T17:38:21Z"
QUOTE = "2026-12-30T17:38:23Z"
TARGETS = tuple("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def shift(s, seconds=0, micros=0):
    when = datetime.fromisoformat(s) + timedelta(seconds=seconds, microseconds=micros)
    return when.isoformat().replace("+00:00", "Z")


DAY = shift(QUOTE, -86400)
PUBLISHED = shift(NEWS, -600)
LATER = shift(NEWS, -60)


def chronology():
    # Publish and update must be observed before or at the news receipt. The age limit
    # must still hold when the quote packet lands two seconds later.
    return [
        ("age_inside", shift(DAY, 1), LATER, True),
        ("age_equal", DAY, LATER, True),
        ("age_outside", shift(DAY, -1), LATER, False),
        ("aged_since_receipt", shift(NEWS, -86400), LATER, False),
        ("old_recent_update", shift(DAY, -86400), NEWS, False),
        ("at_observation", NEWS, NEWS, True),
        ("after_observation", shift(NEWS, 1), shift(NEWS, 1), False),
        ("update_after_observation", PUBLISHED, shift(NEWS, 1), False),
        ("backwards_update", LATER, PUBLISHED, False),
    ]


def item(number=101, *, source="fiscal.ai", created=PUBLISHED, updated=LATER, tags=("AMD",)):
    return dict(id=number, source=source, created_at=created, updated_at=updated, symbols=list(tags))


def invoke(audit, rows, seen=NEWS, asof=QUOTE, more=False, status="ok"):
    before = deepcopy(rows)
    out = audit(rows, seen=seen, asof=asof, more=more, status=status)
    fields = set(("research_only orders received coverage partial exact_repeats superseded "
                  "conflict_ids invalid_ids omitted older expired_before_quote unrelated "
                  "within_24h source_counts mentions selectable observed review_only").split())
    need(set(out) == fields, "unapproved output field")
    need(out["research_only"] is True and type(out["orders"]) is int and out["orders"] == 0, "scope")
    need((out["coverage"] in ("partial", "unavailable")) == out["partial"], "coverage")
    need(sum(out["source_counts"].values()) == out["within_24h"], "publisher accounting")
    need(rows == before, "changed metadata")
    need(type(out["partial"]) is bool, "unmarked coverage")
    need(type(out["selectable"]) is list and out["selectable"] == sorted(set(out["selectable"]))
         and set(out["selectable"]) <= set(TARGETS), "selection outside roster")
    need(not out["partial"] or not out["selectable"], "partial selection")
    need(set(out["mentions"]) == set(TARGETS) | {"TEVA", "SPY", "VNQ"}, "missing symbols")
    need(all(type(n) is int and n >= 0 for n in out["mentions"].values()), "invalid mention count")
    hits = {k for k, v in out["mentions"].items() if v}
    need(sorted(hits.intersection(TARGETS)) == out["observed"]
         and sorted(hits.difference(TARGETS)) == out["review_only"], "observed scope")
    need(not out.get("orders") and not out.get("signal") and not out.get("score"), "action")
    json.dumps(out, sort_keys=True, allow_nan=False)
    return out


def age_edges(audit):
    seen_ns = NEWS[:-1] + ".000000001Z"
    cases = chronology() + [
        ("age_before_ns", shift(DAY, -1)[:-1]+".999999999Z", LATER, False),
        ("age_after_ns", DAY[:-1]+".000000001Z", LATER, True),
        ("future_publication_ns", seen_ns, seen_ns, False),
        ("future_update_ns", LATER, seen_ns, False),
        ("publication_offset", PUBLISHED.replace("Z", "+00:00"), LATER, True),
    ]
    for label, created, updated, valid in cases:
        result = invoke(audit, [item(created=created, updated=updated)])
        need(result["selectable"] == (["AMD"] if valid else []), label)
        need(result["mentions"]["AMD"] == int(valid), label + " unexpected count")
        if label in ("age_outside", "aged_since_receipt", "age_before_ns", "old_recent_update"):
            need(result["older"] == 1 and result["expired_before_quote"] == int(label != "old_recent_update"),
                 label + " crossed clock accounting")
    exact = invoke(audit, [item(created=DAY, updated=LATER)], asof=QUOTE[:-1]+".000000001Z")
    need(exact["older"] == 1 and not exact["selectable"], "quote advanced by one ns")
    for bad in (None, True, "yesterday", "2026-02-29T00:00:00Z", "2026-12-30T17:38:21",
                NEWS[:-1]+".1234567890Z", NEWS[:-1]+"+00:01", NEWS+"\n"):
        for when in ("asof", "seen"):
            need(invoke(audit, [item()], **{when: bad})["partial"], "receipt not withheld")
    before = invoke(audit, [item()], asof=NEWS, seen=seen_ns)
    need(before["partial"], "quote before news")
    return dict(clock_edges=len(cases)+1, invalid_receipts=17)


def canonical_revisions(audit):
    initial = item(tags=("AMD", "AAPL"), updated=PUBLISHED)
    repeated = item(tags=("AAPL", "AMD", "AMD"), updated=PUBLISHED.replace("Z", "+00:00"))
    latest = item(tags=("MSFT", "MSFT"))
    other = item(102, source="benzinga", tags=("GOOGL", "GOOG", "TEVA", "VNQ", "SPY", "GOOG"))
    loops = 0
    for data in permutations((initial, repeated, latest, other)):
        out = invoke(audit, list(data))
        need(not out["partial"] and out["selectable"] == ["GOOG", "GOOGL", "MSFT"],
             "latest tags or class selection")
        need(out["within_24h"] == 2 and out["exact_repeats"] == 1, "duplicate story counted twice")
        need(out["received"] == 4 and out["superseded"] == 1, "revision split")
        need(out["source_counts"] == {"fiscal.ai": 1, "benzinga": 1}, "wrong attribution")
        positive = {symbol: count for symbol, count in out["mentions"].items() if count}
        need(positive == {key: 1 for key in ("MSFT", "GOOG", "GOOGL", "TEVA", "VNQ", "SPY")},
             "incorrect cross-listing, stale tag or duplicate tag")
        loops += 1
    revised_ns = [item(tags=("GOOG",)), item(updated=LATER[:-1]+".000000001Z", tags=("GOOGL",))]
    for inputs in (revised_ns, revised_ns[::-1]):
        out = invoke(audit, inputs)
        need(out["selectable"] == ["GOOGL"] and out["mentions"]["GOOG"] == 0,
             "revision clocks collapsed")
        loops += 1
    return loops


def conflicts(audit):
    first = item(updated=PUBLISHED)
    newer = item(updated=LATER, tags=("NVDA",))
    other = item(102, source="benzinga", tags=("TSEM",))
    altered = [
        item(updated=PUBLISHED, tags=("AAPL",)),
        item(updated=PUBLISHED, tags=("AMD", "OUTSIDE")),
        item(updated=PUBLISHED, created=shift(PUBLISHED, -1)),
        item(updated=PUBLISHED, source="benzinga"),
    ]
    total = 0
    for patch in altered:
        for order in permutations((first, patch, newer, other)):
            out = invoke(audit, list(order))
            need(out["conflict_ids"] == 1 and not out["selectable"], "prior conflict overwritten")
            need(out["mentions"]["TSEM"] == 1 and sum(out["mentions"].values()) == 1,
                 "conflict contaminated unrelated story")
            total += 1
    return total


def outside_tags(audit):
    early = item(updated=PUBLISHED)
    external = item(tags=("OUTSIDE", "OTHER.B", "OTHER.B"))
    same = item(202, source="benzinga", tags=("AMD", "AMD", "OUTSIDE"))
    for sequence in permutations((early, external, same)):
        result = invoke(audit, list(sequence))
        need(result["selectable"] == ["AMD"] and result["mentions"]["AMD"] == 1
             and result["unrelated"] == 1 and sum(result["mentions"].values()) == 1, "old tag revived")
        need("OUTSIDE" not in json.dumps(result), "untracked labels retained")
    for variant in (item(source="benzinga"), item(created=shift(PUBLISHED, -1))):
        for sequence in permutations((early, variant)):
            result = invoke(audit, list(sequence))
            need(result["partial"] and result["conflict_ids"] == 1
                 and not any(result["mentions"].values()), "revision changed issuer or publication date")
    return 10


def pages(audit):
    count = 0
    for rows, kw in (
        ([item()], {"more": True}), ([item()], {"more": None}), ([item()], {"more": 0}),
        ([item()], {"more": "false"}), ([item()], {"status": "timeout"}),
        ([item()], {"status": "OK"}), ([item()], {"status": None}),
        ([item(i) for i in range(1, 51)], {}), ([item(i) for i in range(1, 52)], {}),
        ([item()] * 50, {}),
    ):
        need(invoke(audit, rows, **kw)["partial"], "partial page treated as complete")
        count += 1
    valid = invoke(audit, [item(i) for i in range(1, 50)])
    need(valid["mentions"]["AMD"] == 49 and valid["selectable"] == ["AMD"], "complete 49-row page")
    full = invoke(audit, [item(i) for i in range(1, 51)], more=True)
    need(full["partial"] and full["within_24h"] == 50 and full["mentions"]["AMD"] == 50,
         "full-page positives unavailable")
    count += 1
    other = invoke(audit, [item(tags=("TEVA", "SPY", "VNQ"))])
    need(not other["selectable"] and sum(other["mentions"].values()) == 3, "watch-only symbol")
    return count


def malformed(audit):
    original = item()
    control = item(102, tags=("MSFT",))
    changes = dict(id=[-1, 0, "101", True, None, 101.0, [], {}],
                   source=[True, "other", "FISCAL.AI", "benzinga ", "Benzinga", None],
                   created_at=[True, None, "2026-12-29", "2026-12-30T17:30:00-05:00", "2026-12-30T17:31:00Z "],
                   updated_at=[None, "yesterday", "2026-12-29T17:00:00Z", shift(NEWS, 1)],
                   symbols=[None, "AMD", True, ["AMD", []], ["AMD", 1], ["AMD\n"]])
    total = 0
    for label, values in changes.items():
        for value in values:
            patch = original | {label: value}
            out = invoke(audit, [control, original, patch])
            need(out["partial"], "malformed " + label + " did not block selection")
            need(out["omitted"] == 1 and out["invalid_ids"] == int(label != "id")
                 and out["conflict_ids"] == 0, "invalid ID accounting")
            need(out["mentions"]["MSFT"] == 1, "valid ID lost in malformed batch")
            if label != "id":
                need(out["mentions"]["AMD"] == 0, "downgrade to old metadata")
            total += 1
    return total


def reader_limits(audit):
    previous = run_path(str(HERE.parent / "first_metadata.py"))["audit"]
    for row in (item(2**63), item(tags=("AMD",)*257)):
        need(invoke(previous, [row])["selectable"] == ["AMD"], "missing oversized witness")
        fixed = invoke(audit, [row])
        need(fixed["partial"] and fixed["omitted"] == 1 and not any(fixed["mentions"].values()),
             "reader limit bypass")
    for row in (item(1), item(2**63-1), item(tags=("AMD",)*256)):
        need(invoke(audit, [row])["mentions"]["AMD"] == 1, "valid size lost")
    return {"first_oversize_accepts": 2, "revised_oversize_accepts": 0, "valid_size_controls": 3}


def entry_checks():
    # Only the offline checker is loaded. Hash values here are synthetic schema controls,
    # not an attestation of the producer or evidence of a real observation.
    api = run_path(str(HERE.parent / "entry.py"))
    start, clock = "2026-12-30T17:38:00Z", "2026-12-30T17:38:03Z"
    base = deepcopy(api["FIXED"]) | dict(
        research_only=True, orders=0, is_open=True, in_window=True, started=start,
        clock_seen=clock, clock_utc=clock.replace("Z", "+00:00"), news_start=shift(clock, -86400),
        news_seen=NEWS, quote_start=shift(QUOTE, -1), quote_seen=QUOTE,
        news_page={"news": [item()], "more": False}, quote_page={"quotes": {}})

    def trial(packet, *, valid=False, select=False):
        result = api["check_entry"](json.dumps(packet, allow_nan=False).encode("utf-8"))
        need(result["envelope_valid"] is valid, "unexpected entry validity")
        need(result["selectable"] == (["AMD"] if select else []), "entry selection")
        need(result["partial"] is (not select), "missing coverage flag")
        need(result["research_only"] is True and result["orders"] == 0, "scope")
        need("EXTRA_TEST" not in json.dumps(result), "unknown input echoed")

    # The first envelope checked provider skew at the clock receipt alone. Replay
    # the three original acceptances unchanged before requiring them to fail.
    prior = run_path(str(HERE.parent / "first_entry.py"))
    previous_accepted = [
        {"quote_seen": "2026-12-30T17:39:59.999999999Z"},
        {"clock_utc": shift(clock, -30)}, {"clock_utc": shift(clock, 30)},
    ]
    for patch in previous_accepted:
        packet = base | prior["FIXED"] | patch
        old = prior["check_entry"](json.dumps(packet).encode("utf-8"))
        need(old["envelope_valid"] and old["selectable"] == ["AMD"], "original clock witness")
        trial(base | patch)

    near_end = {"clock_seen": "2026-12-30T17:39:39Z", "clock_utc": "2026-12-30T17:39:39Z",
                "news_start": "2026-12-29T17:39:39Z", "news_seen": "2026-12-30T17:39:58Z",
                "quote_start": "2026-12-30T17:39:59Z"}
    instant = {"news_seen": clock, "quote_start": clock, "quote_seen": clock}
    good = [
        {}, near_end | {"quote_seen": "2026-12-30T17:39:59.999999999Z"},
        instant | {"clock_utc": shift(clock, -30)},
        {"clock_utc": shift(clock, 30), "quote_seen": shift(clock, 30)},
        {"clock_utc": QUOTE}, {"clock_utc": shift(QUOTE, -30)},
        {"clock_utc": shift(QUOTE, -30)[:-1]+".000000001Z"},
        {"clock_utc": shift(QUOTE, -1)[:-1]+".999999999Z"},
        {"clock_seen": clock[:-1] + ".999999999Z"},
        {"quote_start": NEWS, "quote_seen": NEWS},
        {"started": clock, "clock_seen": clock, "news_seen": clock,
         "quote_start": clock, "quote_seen": clock},
    ]
    for patch in good:
        trial(base | patch, valid=True, select=True)

    bad = [
        {"started": "2026-12-30T17:37:59.999999999Z"},
        near_end | {"quote_seen": "2026-12-30T17:40:00Z"},
        near_end | {"quote_seen": "2026-12-30T17:40:00.000000001Z"},
        instant | {"clock_utc": "2026-12-30T17:37:32.999999999Z"},
        {"clock_utc": "2026-12-30T17:38:33.000000001Z", "quote_seen": shift(clock, 31)},
        {"clock_utc": shift(QUOTE, -31)[:-1]+".999999999Z"},
        {"clock_utc": QUOTE[:-1]+".000000001Z"},
        {"news_start": shift(clock, -86400)[:-1]+".000000001Z"},
        {"news_start": shift(clock, -86401)[:-1]+".999999999Z"},
        {"started": clock[:-1]+".000000001Z"}, {"clock_seen": NEWS[:-1]+".000000001Z",
        "news_start": shift(NEWS, -86400)}, {"news_seen": shift(NEWS, 1)[:-1]+".000000001Z"},
        {"quote_start": QUOTE[:-1]+".000000001Z"},
    ]
    for patch in bad:
        trial(base | patch)

    missing, extra = 0, 0
    for target in (None, "news_page", "quote_page"):
        for key in (base if target is None else base[target]):
            modified = deepcopy(base)
            del (modified if target is None else modified[target])[key]
            trial(modified)
            missing += 1
        modified = deepcopy(base)
        (modified if target is None else modified[target])["EXTRA_TEST"] = True
        trial(modified)
        extra += 1
    trial(base | {"quote_page": {"quotes": {"EXTRA_TEST": {}}}})
    extra += 1
    wrong_types = [(k, v) for k in ("is_open", "research_only", "in_window")
                   for v in (1, False, None, "true")] + [("orders", x) for x in (1, False, 0.0, None)]
    for k, v in wrong_types:
        trial(base | {k: v})
    for value in (None, 0, "false"):
        trial(base | {"news_page": {"news": [item()], "more": value}})
    for page in ({"news": [item()], "more": True},
                 {"news": [item(i) for i in range(1, 51)], "more": False},
                 {"news": [item() | {"EXTRA_TEST": True}], "more": False}):
        trial(base | {"news_page": page}, valid=True)
    return dict(first_entry_horizon_accepts=len(previous_accepted), revised_entry_horizon_accepts=0,
                entry_accepted=len(good), entry_clock_rejections=len(bad),
                entry_missing=missing, entry_extra=extra, entry_bad_flags=len(wrong_types)+3,
                entry_valid_but_incomplete=3)


def check():
    audit = run_path(str(HERE.parent / "metadata.py"))["audit"]
    return dict(**age_edges(audit), valid_revision_orders=canonical_revisions(audit),
                conflicting_orders=conflicts(audit), partial_pages=pages(audit),
                cross_revision_or_untracked=outside_tags(audit), malformed=malformed(audit),
                **reader_limits(audit), **entry_checks())


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
