"""PIP-470 phase 2. Clock witnesses and in-memory mutations, no price inputs."""

from datetime import datetime
from pathlib import Path
import json
import runpy


ref = runpy.run_path(str(Path(__file__).with_name("check.py")))
read, guard = ref["indexed"], ref["require"]
review, sale = ref["check_review"], ref["check_sale"]
hour, end = ref["HOUR"], ref["END"]
utc = datetime.fromisoformat


def rejected(fn, diagnostic, *args):
    try:
        fn(*args)
    except ValueError as err:
        guard(diagnostic in str(err), ("wrong rejection", str(err)))
        return diagnostic
    raise ValueError(f"Mutation unexpectedly accepted: {diagnostic}")


def verify():
    schedule = read("Schedule", ("feed", "decision"))
    reviews = read("Reviews", ref["KEY"] + ("decision",))
    sales = read("Sales", ref["KEY"] + ("decision",))
    free = ref["WINDOWS"]["full"] - hour
    defects = {}

    # Use the two feeds once after checking that the final witnesses agree
    # between the two overlapping starts and both fee levels on each feed.
    latest = {}
    for account in ref["KEYS"]:
        window, feed, _ = account
        last = {"24": {}, "72": {}}
        for t, stamp in ref["calendar"](window):
            h = schedule[feed, stamp]["hours"]
            if not h or t + (1 + int(h)) * hour >= end:
                continue
            key = account + (stamp,)
            r = reviews[key]
            mark = [stamp, r["symbol"], r["status"]]
            last[h]["fits_clock"] = mark
            if r["status"] in ("close", "open", "bought"):
                last[h]["reached_sizing"] = mark
            if key in sales:
                last[h]["bought"] = mark
        guard(latest.setdefault(feed, last) == last, ("different last witnesses", account))
    for feed in ref["FEEDS"]:
        guard(latest[feed]["72"]["fits_clock"] == ["2026-11-26T12:00Z", "XRP", "bought"], feed)
        guard(latest[feed]["24"]["fits_clock"][-1] == "busy", feed)
        guard(latest[feed]["24"]["bought"] == ["2026-11-03T18:00Z", "XRP", "bought"], feed)

    base = ("full", "kucoin", "0")
    def at(stamp):
        return schedule["kucoin", stamp], reviews[base + (stamp,)]

    # TAO has room for 24 hours but the seven-riser branch had committed to 72.
    late = "2026-11-29T18:00Z"
    sched, row = at(late)
    prev = sales[base + ("2026-11-26T12:00Z",)]
    released = utc(prev["exit"])
    entry, expiry = review(sched, row, released)
    guard(sched["symbol"] == "TAO" and sched["hours"] == "72" and
          released < utc(late) and entry + 24 * hour < end <= expiry, "late fallback witness")
    defects["late_attempt"] = rejected(review, "insufficient horizon", sched, dict(row, status="close"), released)
    defects["shorten_hold"] = rejected(review, "scheduled hours", dict(sched, hours="24"),
                                        dict(row, status="close"), released)

    # A real signal on the restart becomes busy if the old position leaks across.
    start = ref["WINDOWS"]["restart"]
    crossing = [k for k, s in sales.items() if utc(s["entry"]) < start <= utc(s["exit"])]
    guard(len(crossing) == 2 and all(k[1] == "kucoin" and k[-1] == "2026-07-31T00:00Z"
                                    for k in crossing), "restart crossing")
    lot = sales[base + ("2026-07-31T00:00Z",)]
    signal = "2026-08-02T18:00Z"
    sched, full = at(signal)
    restart_key = ("restart", "kucoin", "0", signal)
    restart = reviews[restart_key]
    guard((lot["symbol"], sched["symbol"], full["status"], restart["status"]) ==
          ("BNB", "SOL", "busy", "bought") and restart_key in sales, "restart status")
    review(sched, full, utc(lot["exit"]))
    review(sched, restart, start - hour)
    defects["early_release"] = rejected(review, "occupied through sale hour", sched,
                                        dict(full, status="bought"), utc(lot["exit"]))
    defects["carry_into_reset"] = rejected(review, "occupied through sale hour", sched,
                                           restart, utc(lot["exit"]))

    # None of the actual exit-hour reviews has a nomination. Inclusive release
    # cannot be distinguished from premature release by these observations.
    same_hour = [reviews[k[:3] + (s["exit"],)] for k, s in sales.items()
                 if k[:3] + (s["exit"],) in reviews]
    guard(len(same_hour) == 4 and all(r["status"] == "blank" and r["decision"] == "2025-11-29T00:00Z"
                                      for r in same_hour), "exit-hour witnesses")
    decision = "2025-11-26T18:00Z"
    sched, row = at(decision)
    entry, expiry = review(sched, row, free)
    stop = sales[base + (decision,)]
    actual = sale(stop, sched["symbol"], entry, expiry)
    guard(stop["reason"] == "stop" and stop["exit"] == "2025-11-29T00:00Z", "stop witness")
    defects["stop_at_expiry"] = rejected(sale, "exit timing",
        dict(stop, exit=expiry.isoformat()), sched["symbol"], entry, expiry)
    # Synthetic stop at an actual nonblank review. No alteration of a stored row.
    tie = "2025-11-28T06:00Z"
    boundary = sale(dict(stop, exit=tie), sched["symbol"], entry, expiry)
    pick, busy = at(tie)
    review(pick, busy, boundary)
    defects["sale_hour_release"] = rejected(review, "occupied through sale hour",
                                            pick, dict(busy, status="close"), boundary)

    # A one-hour earlier stop lies in the valid window and changes no reviewed
    # status or money. Source hashes or per-sale event comparisons still catch it.
    shifted = dict(stop, exit="2025-11-28T23:00Z")
    earlier = sale(shifted, sched["symbol"], entry, expiry)
    guard(earlier + hour == actual and [f for f in stop if stop[f] != shifted[f]] == ["exit"],
          "timestamp-only mutation")
    guard(not any(earlier <= utc(r["decision"]) <= actual and r["symbol"]
                  for k, r in reviews.items() if k[:3] == base), "changed eligibility")
    return {
        "latest_by_horizon": latest, "late_72_but_24_fits": late,
        "restart": {"crossing_accounts": len(crossing), "full_BNB_exit": lot["exit"],
                    "SOL_review": signal, "full": full["status"], "restart": restart["status"]},
        "actual_sale_hour_reviews": len(same_hour), "nonblank_sale_hour_reviews": 0,
        "synthetic_sale_hour": tie, "rejected": defects,
        "summary_blind_spot": {"decision": decision, "actual_stop": stop["exit"],
                               "synthetic_stop": shifted["exit"], "cash_unchanged": True,
                               "chronology_accepts": True, "event_matches": False},
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
