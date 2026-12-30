"""Stock chronology audit. No main execution of the engine, no writes or network."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
DESKS = HERE.parents[1]
ENGINE = DESKS / "operator/stock_engine.py"
ORIGINAL = "7e3644e9468def85c87f76bedd7258fb92dc5b925abf8c2b88800b1e3d53ecb2"
STAMP = "2026-12-30T16:10:00Z"
LATE = "2026-12-30T16:10:01Z"
EARLIER = "2026-12-30T16:09:59Z"


def need(test, message):
    if not test:
        raise AssertionError(message)


def fixed(mod):
    cases, docs, schedules = mod["load_cases"]()
    rows = mod["evaluate"](cases)
    need(all(r["research_only"] is True and r["ready_to_trade"] is False and r["orders"] == 0
             for r in rows), "unexpected authority")
    bounds = {"IL": ("07:59", "15:30", "earliest_share_auction_bound"),
              "US": ("14:30", "21:00", "regular_core_open")}
    dates = {"IL": "2026-12-30", "US": "2026-12-29"}
    issuers = {"IL": "Bank of Israel", "US": "Federal Reserve"}
    policy = {"IL": "2027-01-04", "US": "2027-01-26"}
    for doc in docs:
        need(doc["available_utc"] == doc["seen_utc"] <= STAMP, "late or shifted receipt")
        need(doc["state"] == "current" and doc["supersedes"] is None, "review correction")
        if doc["published_utc"]:
            need(doc["published_utc"] <= doc["seen_utc"], "publication after receipt")
    for c, row in zip(cases, rows, strict=True):
        country = c.key[0]
        opening, closing, basis = bounds[country]
        need(c.observer == c.asof == STAMP and c.latest_eligible == dates[country], "comparison day")
        need(c.window == dict(status="scheduled", country=country, day="2026-12-31",
                              start_utc=f"2026-12-31T{opening}:00Z", end_utc=f"2026-12-31T{closing}:00Z",
                              session_kind="standard", start_basis=basis), "calendar mismatch")
        need(len(c.macro) == 1 and c.macro[0]["issuer"] == c.schedule["issuer"] == issuers[country]
             and c.schedule["seen_utc"] <= STAMP and c.macro[0]["category"] == "macro"
             and (c.schedule["announcement_date"] or c.schedule["meeting_start"]) == policy[country],
             "policy mismatch")
        checks = {r["id"]: r["state"] for r in row["checks"]}
        need(checks["session"] == "checked" and checks["macro"] == "context", "fixed calendar status")
        need(checks["clock"] == ("checked" if c.event["published_utc"] else "context"), "fixed clock")
    return cases, {"review": STAMP, "case_markets": dict(Counter(c.key[0] for c in cases)),
                   "latest_receipt": max(d["available_utc"] for d in docs),
                   "explicit_clocks": sum(d["published_utc"] is not None for d in docs),
                   "policy_schedules": len(schedules), "unresolved_orders": 0, "authority": False}


def direct(mod, cases):
    """Call the real role functions through evaluate on deliberately untrusted Case values."""
    c = next(x for x in cases if x.key[2] == "AMD")
    il = next(x for x in cases if x.key[0] == "IL")
    a, b = c.reports
    variants = {}

    def add(tag, role, **change):
        variants[tag] = role, replace(c, **change)

    add("valid_session", "session")
    add("cross_market", "session", window=il.window)
    add("wrong_day", "session", window=dict(c.window, day="2027-01-01"))
    add("reversed_bounds", "session", window=dict(c.window, end_utc=EARLIER))
    add("blank_end", "session", window=dict(c.window, end_utc=""))
    add("missing_basis", "session", window=dict(c.window, start_basis=None))
    add("opening_at_observer", "session", window=dict(c.window, start_utc=c.observer))
    add("absent_status", "session", window=dict(c.window, status=None))
    add("observer_earlier_than_review", "session", observer=EARLIER,
        window=dict(c.window, start_utc=STAMP))
    add("valid_source", "source")
    add("hostless_source", "source", reports=(dict(a, url="https:"),))
    add("false_source", "source", reports=(dict(a, source=False),))
    add("space_source", "source", reports=(dict(a, source=" "),))
    add("superseded_source", "source", reports=(a, dict(b, state="superseded")))
    add("primary_after_retrieval", "clock", reports=(dict(a, published_utc=LATE),))
    add("secondary_after_retrieval", "clock", reports=(a, dict(b, published_utc=LATE)))
    add("secondary_late_available", "clock", reports=(a, dict(b, available_utc=LATE)))
    add("secondary_late_seen", "clock", reports=(a, dict(b, seen_utc=LATE)))
    add("missing_publication", "clock", reports=(dict(a, published_utc=None),))
    add("macro_empty", "macro", macro=())
    add("macro_false", "macro", macro=(False,))
    add("macro_superseded", "macro", macro=(dict(c.macro[0], state="superseded"),))
    add("macro_late", "macro", macro=(dict(c.macro[0], available_utc=LATE),))
    add("macro_other_market", "macro", macro=il.macro, schedule=il.schedule)
    add("calendar_late", "macro", schedule=dict(c.schedule, seen_utc=LATE))
    add("calendar_invalid_date", "macro", schedule=dict(c.schedule, meeting_start="2027-02-30"))
    add("calendar_elapsed", "macro", schedule=dict(c.schedule, meeting_start="2026-12-30"))
    add("calendar_missing_url", "macro", schedule=dict(c.schedule, source_url=None))
    results = mod["evaluate"]([case for _, case in variants.values()])
    out = {}
    for (tag, (role, _)), result in zip(variants.items(), results, strict=True):
        need(result["orders"] == 0 and result["ready_to_trade"] is False, "synthetic authority")
        out[tag] = next(r["state"] for r in result["checks"] if r["id"] == role)
    return out


def fixture(mod, *, edits=None, calendars=None, extra=()):
    """The regular pin check still runs. Only decoded in-memory inputs are replaced."""
    listing = dict(country="US", venue="XNAS", symbol="FAKE", issuer_id="sec:cik:0000000001",
                   kind="common", timing="No verified market price", provider="nasdaq", source="us_directory")
    association = dict(country="US", venue="XNAS", symbol="FAKE", instrument_id=listing["issuer_id"])
    base = dict(id="test", issuer="Example", listings=[association], category="operations", headline="Test release",
                fact="Fictional document only", watch="No action", url="https://example.invalid/test",
                source="Fictional example", published_date="2026-12-30", published_utc=EARLIER, seen_utc=STAMP,
                related_date=None, supersedes=None)
    macro = dict(base, id="policy", listings=[], category="macro", issuer="Federal Reserve",
                 url="https://example.invalid/policy")
    cal = dict(issuer="Federal Reserve", seen_utc=EARLIER, meeting_start="2027-01-26", meeting_end="2027-01-27",
               source_url="https://example.invalid/calendar", announcement_date=None)
    docs = [base, macro]
    for index, change in (edits or {}).items():
        docs[index] = dict(docs[index], **change)
    docs.extend(dict(docs[index], **change) for index, change in extra)
    schedules = [dict(cal, **item) for item in (calendars if calendars is not None else [{}])]
    inputs = {"world33/operator/Listings.json": {"rows": [listing], "generated_utc": EARLIER},
              "world33/operator/Sources.json": {"dates": {"US": "2026-12-29"}},
              "news33/costs/Calendar.json": schedules}
    for team in mod["TEAMS"]:
        inputs[f"news33/{team}/Events.json"] = docs if team == "dataset" else []
    env = mod["load_cases"].__globals__
    old = env["read"]
    env["read"] = inputs.__getitem__
    try:
        try:
            cases, _, _ = mod["load_cases"]()
        except (ValueError, KeyError, TypeError) as exc:
            return "rejected_" + type(exc).__name__
        need(len(cases) == 1, "unexpected case count")
        result = mod["evaluate"](cases)[0]
        need(result["ready_to_trade"] is False and result["orders"] == 0, "hypothetical authority")
        return {"role": {r["id"]: r["state"] for r in result["checks"] if r["id"] in
                         {"clock", "macro", "session", "source"}}, "reports": result["documents"],
                "policy": cases[0].macro[0]["id"], "stage": result["stage"]}
    finally:
        env["read"] = old


def integrated(mod):
    correction = dict(id="revision", url="https://example.invalid/revision", supersedes="test")
    return {
        "control": fixture(mod),
        "source_url_invalid": fixture(mod, edits={0: {"url": "https:"}}),
        "source_empty": fixture(mod, edits={0: {"source": " "}}),
        "late_seen": fixture(mod, edits={0: {"seen_utc": LATE}}),
        "future_publication": fixture(mod, edits={0: {"published_utc": LATE}}),
        "late_macro": fixture(mod, edits={1: {"seen_utc": LATE}}),
        "future_calendar": fixture(mod, calendars=[{"seen_utc": LATE}]),
        "missing_calendar": fixture(mod, calendars=[]),
        "correction": fixture(mod, extra=[(0, correction)]),
        "late_correction": fixture(mod, extra=[(0, dict(correction, seen_utc=LATE))]),
        "orphan_correction": fixture(mod, edits={0: {"supersedes": "unknown"}}),
        "missing_source_calendar": fixture(mod, calendars=[{"source_url": False}]),
        "impossible_calendar": fixture(mod, calendars=[{"meeting_start": "2027-02-30"}]),
        "inverted_calendar": fixture(mod, calendars=[{"meeting_end": "2027-01-01"}]),
        "duplicate_calendar": fixture(mod, calendars=[{}, {"meeting_start": "2027-01-27"}]),
        "duplicate_macro": fixture(mod, extra=[(1, {"id": "zz", "url": "https://example.invalid/old",
                                                    "seen_utc": EARLIER, "published_utc": EARLIER})]),
    }


def verify():
    digest = sha256(ENGINE.read_bytes()).hexdigest()
    need(digest == ORIGINAL, "different engine requires separate test")
    mod = runpy.run_path(str(ENGINE))
    cases, production = fixed(mod)
    standalone, loader = direct(mod, cases), integrated(mod)
    need(loader["control"]["reports"] == ["test"] and loader["correction"]["reports"] == ["revision"],
         "synthetic control or correction")
    first = {"engine": digest, "fixed": production, "direct": standalone, "integrated": loader}
    need(first == json.loads((HERE / "Initial.json").read_bytes()), "first-run evidence moved")
    extra = {
        "earlier_policy_last": fixture(mod, extra=[(1, {"id": "earlier", "url": "https://example.invalid/earlier",
                                    "published_utc": "2026-12-28T16:00:00Z", "published_date": "2026-12-28",
                                    "seen_utc": "2026-12-28T16:05:00Z"})]),
        "earlier_policy_first": fixture(mod, edits={1: {"id": "earlier", "url": "https://example.invalid/earlier",
                                    "published_utc": "2026-12-28T16:00:00Z", "published_date": "2026-12-28",
                                    "seen_utc": "2026-12-28T16:05:00Z"}},
                                    extra=[(1, {"id": "policy", "url": "https://example.invalid/policy",
                                    "published_utc": EARLIER, "published_date": "2026-12-30", "seen_utc": STAMP})]),
        "calendar_future_update": fixture(mod, calendars=[{"last_update": "2027-01-25"}]),
        "calendar_false_receipt": fixture(mod, calendars=[{"seen_utc": False}]),
        "source_false": fixture(mod, edits={0: {"source": False}}),
        "secondary_late": fixture(mod, extra=[(0, {"id": "older", "url": "https://example.invalid/older",
                                    "published_date": "2026-12-29", "published_utc": "2026-12-29T12:00:00Z",
                                    "seen_utc": LATE})]),
    }
    need(extra["earlier_policy_last"]["policy"] == "earlier" and
         extra["earlier_policy_first"]["policy"] == "policy", "policy order sensitivity changed")
    need(extra["calendar_future_update"]["role"]["macro"] == "context", "future calendar label changed")
    need(all(str(extra[k]).startswith("rejected_") for k in
             ("calendar_false_receipt", "source_false", "secondary_late")), "time or source boundary changed")
    return dict(first, extra=extra)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
