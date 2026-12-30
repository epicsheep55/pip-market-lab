"""Compare the revised offline reducer with the archived regressions. Never fetch."""
from pathlib import Path
from runpy import run_path
import json


HERE = Path(__file__).resolve().parent
T = run_path(str(HERE / "check.py"))
need = T["need"]


def rejected(build, observations, previous=None):
    try:
        build(observations, previous)
    except ValueError:
        return
    raise AssertionError("inconsistent transport accepted")


def check():
    api = run_path(str(HERE.parent / "collect.py"))
    controls = T["standard_checks"](api)
    need(T["adjacent_buckets"](api) == ["past_week", "older"], "fractional age misclassified")
    packet = T["local_receipt"]
    body = T["rss"](T["rss_item"](T["LINK"]))
    base, _ = packet(api, body, 0)
    build = api["build"]
    invalid = [
        dict(outcome="redirect_held", http_status=302),
        dict(http_status=403), dict(body_sha256="0"*64), dict(bytes_read=len(body)+1),
        dict(feed_url="https://www.apple.com.invalid/rss"), dict(started_utc=T["shift"](T["NOW"], 1)),
    ]
    for patch in invalid:
        rejected(build, [(base | patch, body)])
    first = build([(base, body)])
    empty = build([packet(api, T["rss"](), 1)], first)
    need(not empty["items"] and not empty["update_only"] and empty["history"] == first["items"],
         "missing item presented as current or lost")
    for changed in (False, True):
        result = T["reappears"](api, changed)
        record, = result["items"]
        summary = result["summary"]
        need(summary["new"] == 0 and summary["repeated"] == 1 and summary["changed"] == int(changed),
             "wrong reappearance count")
        need(record["first_seen_utc"] == T["NOW"] and record["seen_utc"] == T["shift"](T["NOW"], 2),
             "original receipt forgotten")
        need(record["revision_seen_utc"] == T["shift"](T["NOW"], 2 if changed else 0)
             and record["revision"] == 1 + int(changed), "wrong metadata clock")
        need(not result["history"] and not result["realtime"] and result["orders"] == 0,
             "contaminated output")
    for status, outcome in ((403, "http_unavailable"), (302, "redirect_held"), (429, "http_unavailable")):
        denied = base | dict(outcome=outcome, http_status=status, body_sha256=None, bytes_read=0)
        blocked = build([(denied, b"")])
        quiet = build([], blocked)
        need(quiet["held_sources"] == ["apple"] and not quiet["items"], "hold not carried forward")
        rejected(build, [packet(api, body, 2)], quiet)
    return controls | dict(contradictory_receipts_rejected=len(invalid), fractional_age_edges=2,
                           recovered_histories=2, carried_holds=3)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
