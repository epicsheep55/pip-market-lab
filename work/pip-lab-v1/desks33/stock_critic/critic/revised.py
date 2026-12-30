"""Independent chronology checks of the second fixed edition. No writes or main launch."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
OP = HERE.parents[1] / "operator"
LAB = OP.parents[1]
SEAL = "541cb395f6fab5e18e36e7928671d0db22b7f99601960c7918920cabb5b58241"
SAVED = "1099a5f31eeaafc0ca0966ea57664397cc938e166218fedc8b4adcf8d9499736"
ASOF = "2026-12-30T16:10:00Z"


def require(ok, label):
    if not ok:
        raise AssertionError(label)


def clocks(build):
    folder = LAB / "news33/costs"
    inputs = {d["issuer"]: d for d in build["events"] if d["category"] == "macro"}
    calendars = {c["issuer"]: c for c in build["calendar"]}
    require(len(calendars) == len(build["calendar"]) == len(inputs) == 2, "policy count")
    for issuer, calendar in calendars.items():
        event = inputs[issuer]
        require(event["state"] == "current" and event["available_utc"] == event["seen_utc"] <= ASOF
                and calendar["last_update"] <= calendar["seen_utc"][:10] and calendar["seen_utc"] <= ASOF
                and calendar["announcement_utc"] is None and not event["listings"], "policy evidence")
    fed, meeting = inputs["Federal Reserve"], calendars["Federal Reserve"]
    evidence = json.loads((folder / "FederalReserve.json").read_bytes())
    notes = {entry["receipt"]: entry["observations"] for entry in evidence["source_records"]}
    for name, row, source in (("FedCalendar.json", meeting, "source_url"), ("FedDecision.json", fed, "url")):
        receipt = json.loads((folder / name).read_bytes())
        require(receipt["url"] == row[source] and receipt["seen_utc"] == row["seen_utc"], name)
    fed_note = notes["FedDecision.json"]
    require(fed_note["release_time_as_printed"] == "2:00 p.m. EST"
            and fed_note["published_date"] == fed["published_date"] == "2026-12-09"
            and datetime.fromisoformat(fed["published_utc"]) == datetime.fromisoformat("2026-12-09T14:00:00-05:00")
            and notes["FedImplementation.json"]["effective_date"] == "2026-12-10", "Fed statement/implementation")
    require(meeting["announcement_date"] is None and [meeting["meeting_start"], meeting["meeting_end"]]
            == notes["FedCalendar.json"]["next_meeting"] == ["2027-01-26", "2027-01-27"], "Fed schedule")
    boi, announcement = inputs["Bank of Israel"], calendars["Bank of Israel"]
    notes = (folder / "reversal/Source.md").read_text(encoding="utf-8")
    require(boi["url"] in notes and announcement["source_url"] in notes and
            boi["published_date"] == "2026-11-23" and boi["published_utc"] is None
            and boi["seen_utc"] == "2026-12-30T16:05:32Z" and "16:05:32" in notes
            and announcement["seen_utc"] == "2026-12-30T16:05:16Z" and "16:05:16" in notes,
            "Bank of Israel receipt")
    require(announcement["announcement_date"] == boi["related_date"] == "2027-01-04"
            and announcement["time_as_printed"] == "16:00" and announcement["future_effective_date"] == "2027-01-07"
            and "January 4 at 16:00" in notes and "January 7" in notes, "scheduled IL dates")
    return {k: {"published": d["published_date"], "release_utc": d["published_utc"], "seen": d["seen_utc"],
                "calendar_seen": calendars[k]["seen_utc"]} for k, d in inputs.items()}


def check_pins(mod):
    manifest = OP / "Inputs2.json"
    pins = json.loads(manifest.read_bytes())
    require(len(pins) == 13 and pins == mod["pinned"](), "input membership")
    targets = [manifest] + [LAB / name for name in pins]
    require(all(sha256((LAB / name).read_bytes()).hexdigest() == val for name, val in pins.items()), "digest")
    env = mod["pinned"].__globals__
    old = env["HERE"], env["LAB"]
    failures = []
    try:
        for target in targets:
            class TestPath(type(OP)):
                def read_bytes(self):
                    return super().read_bytes() + (b" " if self == target else b"")

            env["HERE"], env["LAB"] = TestPath(OP), TestPath(LAB)
            try:
                mod["pinned"]()
            except ValueError:
                failures.append(str(target))
    finally:
        env["HERE"], env["LAB"] = old
    require(len(failures) == len(targets), "pin accepted a changed input")
    return len(failures)


def revised_probe(mod, existing):
    # Reuse the same invented records. Supply the one new required inventory cutoff
    # to the decoded in-memory fixture. The released module and every file stay intact.
    load = mod["load_cases"]
    def adapted_load():
        env = load.__globals__
        prior = env["read"]
        def get(name):
            row = read(name)
            if name == "world33/operator/Sources.json":
                return dict(row, cutoff=read("world33/operator/Listings.json")["generated_utc"])
            return row
        env["read"] = get
        try:
            return load()
        finally:
            env["read"] = prior
    global read
    read = None
    try:
        simulated = dict(mod, load_cases=adapted_load)
        panel = existing["integrated"](simulated)
        earlier = dict(id="earlier", url="https://example.invalid/earlier",
                       published_utc="2026-12-28T16:00:00Z", published_date="2026-12-28",
                       seen_utc="2026-12-28T16:05:00Z")
        later = dict(id="policy", url="https://example.invalid/policy", published_date="2026-12-30",
                     published_utc=existing["EARLIER"], seen_utc=ASOF)
        fixture = existing["fixture"]
        panel.update(earlier_policy_last=fixture(simulated, extra=[(1, earlier)]),
                     earlier_policy_first=fixture(simulated, edits={1: earlier}, extra=[(1, later)]),
                     calendar_future_update=fixture(simulated, calendars=[{"last_update": "2027-01-25"}]),
                     calendar_false_receipt=fixture(simulated, calendars=[{"seen_utc": False}]),
                     source_false=fixture(simulated, edits={0: {"source": False}}),
                     secondary_late=fixture(simulated, extra=[(0, {"id": "older", "url": "https://example.invalid/older",
                                    "published_date": "2026-12-29", "published_utc": "2026-12-29T12:00:00Z",
                                    "seen_utc": existing["LATE"]})]))
        return panel
    finally:
        del read


def verify():
    engine = OP / "stock_review.py"
    require(sha256(engine.read_bytes()).hexdigest() == SEAL, "new implementation")
    mod = runpy.run_path(str(engine))
    refused = check_pins(mod)
    result = mod["build"]()
    out = (OP / "StockReview.json").read_bytes()
    require(mod["encoded"](result) == out and sha256(out).hexdigest() == SAVED, "fixed result mismatch")
    require(result["live_authority"] is False and result["asof"] == ASOF, "scope")
    policy = clocks(result)
    cases, docs, cal = mod["load_cases"]()
    require(all(d["seen_utc"] == d["available_utc"] <= ASOF and d["state"] == "current" for d in docs),
            "publication timeline")
    for c, row in zip(cases, result["stocks"], strict=True):
        us = c.key[0] == "US"
        expected = ("14:30", "21:00", "regular_core_open") if us else ("07:59", "15:30", "earliest_share_auction_bound")
        schedule = c.window
        authority = "Federal Reserve" if us else "Bank of Israel"
        require(c.macro[0]["issuer"] == c.schedule["issuer"] == authority
                and c.observer == c.asof == row["first_considered_utc"] == ASOF, "wrong policy or timing")
        require(row["orders"] == 0 and not row["ready_to_trade"] and row["research_only"], "authority")
        require(schedule == dict(country=c.key[0], status="scheduled", day="2026-12-31", session_kind="standard",
                start_basis=expected[2], start_utc=f"2026-12-31T{expected[0]}:00Z",
                end_utc=f"2026-12-31T{expected[1]}:00Z"), "market window")
        by_role = {item["id"]: item for item in row["checks"]}
        require(by_role["macro"]["state"] == "context" and by_role["session"]["state"] == "checked",
                "context status")
        require(("2027-01-26" if us else "2027-01-04") in by_role["macro"]["detail"], "calendar text")
        if not us:
            require("at the earliest" in by_role["session"]["detail"] and "later" in by_role["session"]["detail"],
                    "opening overclaim")
    previous = json.loads((HERE / "Original.json").read_bytes())
    original = runpy.run_path(str(HERE / "verify.py"))
    direct = original["direct"](mod, cases)
    test = revised_probe(mod, original)
    require(direct == previous["direct"] and test == {**previous["integrated"], **previous["extra"]},
            "new behavior requires review")
    return {"engine": SEAL, "result_sha256": SAVED, "fixed_cases": len(cases), "clock_evidence": policy,
            "tampered_inputs_held_including_manifest": refused, "direct_cases": len(direct),
            "replaced_decoder_cases": len(test), "same_synthetic_results": True,
            "orders": result["summary"]["orders"], "live_authority": result["live_authority"]}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
