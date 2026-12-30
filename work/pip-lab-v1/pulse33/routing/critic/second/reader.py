"""Evaluate the two documented blog bindings with local invented RSS bytes only."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] / "second"
T = run_path(str(HERE.parent / "check.py"))
need = T["need"]
TIME = "2026-12-31T12:00:00Z"
ORIGINS = {"microsoft": "https://blogs.microsoft.com", "nvidia": "https://blogs.nvidia.com"}
KEYS = {"microsoft": ("MSFT", "sec:cik:0000789019"), "nvidia": ("NVDA", "sec:cik:0001045810")}


def record(slug, second=0, stamp=None, empty=False, title=None):
    url = ORIGINS[slug]
    seen = T["shift"](TIME, second)
    entry = T["rss_item"](url + "/local/example/", stamp or T["DATE"], title or T["TITLE"])
    body = T["rss"]() if empty else T["rss"](entry)
    meta = dict(source=slug, url=url + "/feed/", started_utc=seen, seen_utc=seen,
                outcome="received", bytes_read=len(body), http_status=200, body_sha256=sha256(body).hexdigest())
    return meta, body


def no_call(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid binding accepted")


def binding(api):
    parse, build = api["parse"], api["build"]
    for slug, (symbol, ident) in KEYS.items():
        receipt, body = record(slug)
        first = build([(receipt, body)])
        item, = first["items"]
        need(item["source"] == slug and item["scope"] == "corporate_blog"
             and item["listings"] == [dict(country="US", venue="XNAS", symbol=symbol, instrument_id=ident)]
             and item["manual_review_required"] and not item["known_event_id"], "invented security")
        need(first["orders"] == 0 and first["research_only"] and not first["realtime"]
             and T["TITLE"] not in json.dumps(first), "raw data or authority")
        other = next(x for x in KEYS if x != slug)
        for url in (ORIGINS[other] + "/bulletin/", ORIGINS[slug] + ".invalid/bulletin/",
                    ORIGINS[slug] + "/bulletin/?feed=unknown", ORIGINS[slug] + "/comments/feed/"):
            bad_body = T["rss"](T["rss_item"](url))
            denied = parse(slug, bad_body, TIME)
            need(not denied["items"] and denied["invalid"] == 1, "unbound link accepted")
        no_call(build, [(receipt | {"url": ORIGINS[other] + "/feed/"}, body)])
        no_call(build, [(receipt | {"http_status": 302}, body)])
        no_call(build, [(receipt | {"body_sha256": "f"*64}, body)])
        duplicate = parse(slug, T["rss"](*(T["rss_item"](ORIGINS[slug] + "/local/example/"),)*2), TIME)
        need(len(duplicate["items"]) == duplicate["duplicates"] == 1, "duplicate counted twice")
        second = build([record(slug, second=5, title="Revised synthetic label")], first)
        changed, = second["items"]
        need(changed["revision"] == 2 and not changed["date_conflict"]
             and changed["first_seen_utc"] == TIME and changed["revision_seen_utc"] == T["shift"](TIME, 5),
             "unchanged publication clock")
    for slug, origin in (("google", "https://blog.google"), ("amazon", "https://press.aboutamazon.com"),
                         ("alphabet", "https://abc.xyz"), ("other", "https://example.invalid")):
        body = T["rss"](T["rss_item"](origin + "/local/example/"))
        no_call(parse, slug, body, TIME)
    return dict(authorized_sources=2, excluded_sources=4, held_links=8, bad_receipts=6)


def changed_date(api, gap=False):
    build = api["build"]
    initial = build([record("microsoft", stamp=T["OLD"])])
    if gap:
        initial = build([record("microsoft", second=5, empty=True)], initial)
    revised = build([record("microsoft", second=10)], initial)
    return revised


def original_feeds():
    first = ROOT.parent / "revised_collect.py"
    need(sha256(first.read_bytes()).hexdigest() ==
         "6ec715f9fcd07b92172c06a090d79bc00bda29871ba546265e5cac9ca1fb9535", "original revision")
    for path, fixed in ((first, False), (ROOT.parent / "collect.py", True)):
        api = run_path(str(path))
        receipt = T["local_receipt"]
        early = T["rss"](T["rss_item"](T["LINK"], T["OLD"]))
        recent = T["rss"](T["rss_item"](T["LINK"], T["DATE"]))
        for gap in (False, True):
            prior = api["build"]([receipt(api, early, 0)])
            if gap:
                prior = api["build"]([receipt(api, T["rss"](), 1)], prior)
            for tick in (2, 3):
                prior = api["build"]([receipt(api, recent, tick)], prior)
                row, = prior["items"]
                need(row["date_conflict"] is fixed and row["freshness"] ==
                     ("date_review" if fixed else "past_day"), "original publication reassigned")
                need(row["revision"] == 2 and row["revision_seen_utc"] == T["shift"](T["NOW"], 2)
                     and row["first_seen_utc"] == T["NOW"], "lost receipt")
    return 4


def check():
    api = run_path(str(ROOT / "collect.py"))
    counts = binding(api)
    initial = ROOT / "initial_collect.py"
    need(sha256(initial.read_bytes()).hexdigest() ==
         "bc2f34502f9ace59d47bc5d916270d2c80a428c6891464afd6800c3a4c806d0c", "baseline changed")
    old = run_path(str(initial))
    for gap in (False, True):
        before, = changed_date(old, gap)["items"]
        need(before["freshness"] == "past_day" and not before["date_conflict"], "witness missing")
        revised = changed_date(api, gap)
        actual, = revised["items"]
        need(actual["freshness"] == "date_review" and actual["date_conflict"]
             and actual["first_seen_utc"] == TIME and actual["revision"] == 2, "date reset")
        replay = api["build"]([record("microsoft", second=15)], revised)
        same, = replay["items"]
        need(same["date_conflict"] and same["freshness"] == "date_review" and same["revision"] == 2,
             "repetition removed prior conflict")
    return counts | dict(initial_false_freshness=2, held_revised_dates=2, preserved_conflicts=2,
                         earlier_feed_rechecks=original_feeds())


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
