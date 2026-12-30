"""Read-only fixed evidence comparison, research boundary and negative controls."""
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from copy import deepcopy
import json
import runpy

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
OP = HERE.parent / "operator"
INPUTS = {
    "stock_engine.py": "7e3644e9468def85c87f76bedd7258fb92dc5b925abf8c2b88800b1e3d53ecb2",
    "Inputs.json": "bce846d6d4c94031bc26c849140b58f745427ffbbfb6076ff2bbfa8362d796c0",
    "stock_review.py": "541cb395f6fab5e18e36e7928671d0db22b7f99601960c7918920cabb5b58241",
    "Inputs2.json": "43a909e7a1f22ce2aab9dadde5c78d9eb026c8456aa6ee0dc11f7ff7cd7d94c7",
    "StockReview.json": "1099a5f31eeaafc0ca0966ea57664397cc938e166218fedc8b4adcf8d9499736"
}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def load(p):
    return runpy.run_path(str(p))


def read(p):
    return json.loads(p.read_bytes())


def controls(mod, cases):
    """Invented in-memory challenges only. No changes to the operator fixture or its pins."""
    def score(c):
        r, = mod["evaluate"]([c])
        check(r["research_only"] is True and r["ready_to_trade"] is False and r["orders"] == 0, "Authority")
        return r
    active, = [c for c in cases if c.key[2] == "LUMI"]
    out = {}
    for age, expected in ((-1,"risk_hold"), (0,"investigate"), (6,"investigate"),
                          (7,"context"), (89,"context"), (90,"archive")):
        day = (date(2026,12,30)-timedelta(days=age)).isoformat()
        doc = dict(active.event,published_date=day)
        result = score(replace(active,reports=(doc,)))
        check(result["stage"] == expected, "Age stage")
        out[str(age)] = result["stage"]
    bad = score(replace(active, matched=False))
    check("identity" in bad["blocks"] and bad["stage"] == "risk_hold", "Missing identity")
    secondary = dict(active.reports[-1],category="halt")
    oldhalt = score(replace(active,reports=(active.event,secondary)))
    check({"status","risk"}.issubset(oldhalt["blocks"]) and oldhalt["stage"]=="risk_hold",
          "Unresolved older halt")
    late = dict(active.reports[-1],available_utc="2026-12-30T16:10:01Z")
    later = score(replace(active,reports=(active.event,late)))
    check("clock" in later["blocks"], "Late secondary receipt")
    # Synthetic direct role payloads bypass load_cases, so this documents a limit of the API.
    altered = score(replace(active,listing=dict(active.listing,symbol="TEST_SYNTHETIC")))
    trust = next(d["state"] for d in altered["checks"] if d["id"]=="identity")
    check(trust == "checked", "Direct-case trust behavior changed")
    return dict(ages=out, absent_match=bad["stage"], secondary_halt=oldhalt["stage"],
                future_secondary=later["stage"], bypass_of_loader_stale_matched_flag=trust,
                actual_orders=0)


def compare(desk, expected, revised):
    s = expected["summary"]
    summary = dict(events=s["disclosures"], timed=s["timed"], market=s["contextual"], sources=s["urls"],
                   links=s["associations"], listings=s["listings"], countries=s["countries"], stages=s["stages"],
                   roles=s["roles"], checks=s["checks"], states=s["states"], orders=0, qualified_exits=0,
                   real_earnings_verified=False)
    if revised:
        summary.update(company_events=s["company_disclosures"],distinct_issuers=s["named_companies"])
    else:
        summary["companies"] = s["company_disclosures"]
    check(desk["summary"] == summary, "Disagreement in summary")
    check(desk["scope"] == "fixed_private_research" and desk["live_authority"] is False
          and desk["asof"] == expected["asof"], "Fixed time and authority")
    check(desk["calendar"] == read(LAB/"news33/costs/Calendar.json"), "Schedule")
    docs = expected["events"]
    check(len(desk["events"]) == len(docs) == len({e["id"] for e in desk["events"]}), "Document IDs")
    for r in desk["events"]:
        event = docs[r["id"]]
        check(all(r[k] == v for k,v in event.items()), "Original disclosure")
        check(r["state"]=="current" and r["available_utc"]==event["seen_utc"]
              and not r["superseded_by"] and not r["superseded_utc"] and
              r["time_basis"] == ("explicit_utc" if event["published_utc"] else "date_only"), "Clock")
    todo = set(expected["cases"])
    for row in desk["stocks"]:
        label = "/".join(row[k] for k in ("country","venue","symbol"))
        todo.remove(label)
        ref = expected["cases"][label]
        check(all(row[k] == ref[k] for k in ("age","issuer","kind","stage")), "Listing verdict")
        check(row["documents"] == ref["docs"] and row["latest"] == ref["docs"][0], "Latest document")
        check(row["first_considered_utc"] == expected["asof"] >= ref["last_required_receipt"], "Lookahead")
        session = row["session"]
        check(session["country"]==row["country"] and session["day"]=="2026-12-31"
              and session["status"]=="scheduled"
              and [session[f] for f in ("start_utc","end_utc","start_basis")]==ref["boundary"],"Session")
        findings = {a["id"]:a["state"] for a in row["checks"]}
        check(len(row["checks"]) == 12 and findings == ref["checks"], "Per-role disagreement")
        for f, state in (("blocks","stop"),("gaps","gap")):
            check(sorted(row[f]) == sorted(k for k,v in findings.items() if v == state), "Lost issue")
        check(row["research_only"] is True and row["ready_to_trade"] is False and
              type(row["orders"]) is int and row["orders"] == 0, "Output has authority")
        if revised and row["country"]=="IL":
            label = next(a["detail"] for a in row["checks"] if a["id"]=="session")
            check("earliest" in label and "later" in label, "IL time not qualified")
    check(not todo, "Lost listings")


def payload():
    for name, pin in INPUTS.items():
        check(sha(OP/name)==pin, "Unreviewed operator source")
    first, second = [read(OP/n) for n in ("Inputs.json","Inputs2.json")]
    added = set(second)-set(first)
    check(first.items() <= second.items() and added == {
        "news33/evidence50/bundle.py","news33/evidence50/controls/clock.py"}, "Dependency membership")
    check(all(sha(LAB/name)==pin for name,pin in second.items()), "Source drift")
    expected = load(HERE/"census.py")["reconstruct"]()
    tests = {}
    for name in ("stock_engine.py","stock_review.py"):
        revised = name == "stock_review.py"
        mod = load(OP/name)
        actual = mod["build"]()
        compare(actual, expected, revised)
        cases = mod["load_cases"]()[0]
        reversed_rows = mod["evaluate"](cases[::-1])
        check(reversed_rows[::-1] == actual["stocks"], "Order-dependent results")
        tests[name] = controls(mod, cases)
        if revised:
            check(mod["encoded"](actual) == (OP/"StockReview.json").read_bytes(), "Sealed output drift")
            check(all(not hasattr(c,"market") for c in cases), "Unexpected market interface")
    check(tests["stock_engine.py"] == tests["stock_review.py"], "Changed controls")
    observations = [e["seen_utc"] for e in expected["events"].values()]
    result = dict(reviewed=INPUTS, new_dependencies=sorted(added), asof=expected["asof"],
                  first_observation=min(observations), last_observation=max(observations),
                  reconstructed=expected["summary"], controls=tests, fixed_differences=0,
                  verified_role_states_per_version=240, orders=0, authority=False,
                  stages={s:sorted(k for k,c in expected["cases"].items() if c["stage"]==s)
                          for s in expected["summary"]["stages"]})
    return (json.dumps(result,indent=2,sort_keys=True)+"\n").encode("ascii")


if __name__ == "__main__":
    check(payload()==(HERE/"Receipt.json").read_bytes(), "Receipt changed")
    print("OK. Original and revised fixed decisions agree with independent census. Offline controls passed.")
