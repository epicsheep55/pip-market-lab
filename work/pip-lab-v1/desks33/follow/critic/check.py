"""Independent two-session follow-up controls. Synthetic prices only, kept in memory."""
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[1]
DESKS = ROOT.parent
WORLD = DESKS.parent / "world33"
DECISION = "2026-12-30T16:10:00Z"
FIRST = "2026-12-31"
SECOND = {"IL": "2027-01-01", "US": "2027-01-04"}
IL_END = "2027-01-01T11:50:00Z"
US_END = "2027-01-04T21:00:00Z"
PRICE = (WORLD / "close_pair" / "header.csv").read_text(encoding="ascii").strip().split(",")
ROSTER = (WORLD / "year_turn" / "roster_header.csv").read_text(encoding="ascii").strip().split(",")


def need(ok, label):
    if not ok:
        raise AssertionError(label)


def census():
    raw = (DESKS / "operator" / "StockReview.json").read_bytes()
    need(sha256(raw).hexdigest() ==
         "1099a5f31eeaafc0ca0966ea57664397cc938e166218fedc8b4adcf8d9499736", "review changed")
    report = json.loads(raw)
    need(report["asof"] == DECISION, "decision moved")
    events = {r["id"]: r for r in report["events"]}
    expected = {}
    for item in report["stocks"]:
        where = tuple(item[k] for k in ("country", "venue", "symbol"))
        ids = set()
        for uid in item["documents"]:
            matched = [q["instrument_id"] for q in events[uid]["listings"]
                       if (q["country"], q["venue"], q["symbol"]) == where]
            need(len(matched) == 1 and events[uid]["available_utc"] <= DECISION, "document mapping")
            ids.update(matched)
        need(len(ids) == 1 and item["first_considered_utc"] == DECISION
             and item["session"]["day"] == FIRST and item["session"]["start_utc"] > DECISION,
             "decision session")
        key = where + (ids.pop(),)
        need(key not in expected, "duplicate slot")
        expected[key] = item["stage"]
    need(len(expected) == 20 and Counter(expected.values()) ==
         {"context": 9, "investigate": 1, "archive": 6, "risk_hold": 4}, "denominator")
    return expected


KEYS = census()


def lookup(symbol, market):
    key, = [key for key in KEYS if key[0] == market and key[2] == symbol]
    return key


def plus(instant, seconds):
    return (datetime.fromisoformat(instant) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def fake_issue(n):
    raw = f"BBG0TST{n:04d}"
    need(len(raw) == 11, "fictional identifier")
    digit = -sum(int(v) for i, value in enumerate(raw)
                 for v in str(int(value, 36) * (1 + i % 2))) % 10
    return raw + str(digit)


def sample(symbol="LUMI", market="IL", number=0, current="10.25", prior="10",
           unit="major", close=None, earlier=FIRST):
    country, venue, symbol, ident = lookup(symbol, market)
    stamp = close or (IL_END if country == "IL" else US_END)
    day = stamp[:10]
    code = ident if country == "IL" else fake_issue(number)
    common = dict(country=country, venue=venue, symbol=symbol, instrument_id=ident,
                  asof=day, prior_asof=earlier, currency="ILS" if country == "IL" else "USD",
                  continuity="verified_no_actions", authorized="yes")
    p = dict(**common, unit=unit, price=current, prior=prior, source_id="synthetic",
             source_ref=f"test_pair_{number}", published_utc=plus(stamp, 1), retrieved_utc=plus(stamp, 2),
             price_kind="close", adjustment="unadjusted")
    r = dict(**common, issue_id=code, prior_issue_id=code, kind="adr" if symbol == "LGHL" else "common",
             status="active_regular", prior_status="active_regular", action_from=earlier, action_through=day,
             source_id="synthetic_roster", source_ref=f"test_roster_{number}", action_ref=f"test_actions_{number}",
             published_utc=plus(stamp, 3), retrieved_utc=plus(stamp, 4))
    return p, r


def encode(header, rows):
    lines = [",".join(header)] + [",".join(row[k] for k in header) for row in rows]
    return ("\n".join(lines) + "\n").encode("ascii")


def packet(*pairs):
    return encode(PRICE, [p for p, _ in pairs]), encode(ROSTER, [r for _, r in pairs])


def independently_importable(body, cutoff):
    path = WORLD / "year_turn" / "importer.py"
    need(sha256(path.read_bytes()).hexdigest() ==
         "8f1073129407c6166c6c0c95f90686e97152c0f0ca7194e653f1a9c8f3ce40f7", "reader changed")
    result = run_path(str(path))["_batch"](*body, cutoff, synthetic=True)
    need(result["synthetic"] and result["status"] == "ok" and result["rows"], "invalid witness")


def assess(result, status, observed=None):
    observed = observed or {}
    need(result["status"] == status, "unexpected status " + result["status"] + " wanted " + status)
    observations = result["observations"]
    need(len(observations) == 20, "missing investigations")
    indexed = {(r["country"], r["venue"], r["symbol"], r["instrument_id"]): r for r in observations}
    need(set(indexed) == set(KEYS), "wrong listing identity")
    tally = Counter()
    for key, stage in KEYS.items():
        item = indexed[key]
        state = stage if stage in ("archive", "risk_hold") else "observed" if key in observed else "gap"
        need(item["stage"] == stage and item["state"] == state, "stage or state changed: " + key[2])
        tally[state] += 1
        if key not in observed:
            need(item["pair"] is None, "missing price fabricated")
            continue
        pair = item["pair"]
        need(state == "observed" and pair is not None, "unavailable observation")
        country = key[0]
        old, new, stamp = observed[key]
        need((pair["prior_asof"], pair["asof"]) == (FIRST, SECOND[country]), "wrong pair")
        need((pair["prior"], pair["price"], pair["currency"]) ==
             (old, new, "ILS" if country == "IL" else "USD"), "price or unit changed")
        need(datetime.fromisoformat(pair["available_utc"]) == datetime.fromisoformat(stamp),
             "available before final evidence")
    need(result["summary"]["denominator"] == 20 and
         all(result["summary"][k] == tally[k] for k in ("archive", "risk_hold", "observed", "gap")),
         "denominator changed")
    payload = json.dumps(result, sort_keys=True, allow_nan=False)
    need(not any(s in payload for s in ("test_pair_", "test_actions_", "test_roster_",
                                         "untrusted.csv", "sensitive.csv")), "input leaked")
    need(result["orders"] == 0 and result["live_authority"] is False and result["research_only"] is True
         and result["independently_verified"] is False, "authority change")
    for item in observations:
        need(item["research_only"] is True and not any(k in item for k in
             ("return", "return_pct", "profit", "signal", "score", "trade", "pnl")), "invented return")
        if item["pair"] is not None:
            pair = item["pair"]
            need(result["synthetic"] is True and pair["evidence"] == "synthetic"
                 and not pair["independently_verified"] and pair["unit"] == "major", "fixture promoted")
    return indexed


def valid_windows(test):
    accepted = 0
    rejected = 0
    for symbol, country, end, expires in (
        ("LUMI", "IL", IL_END, "2027-01-04T15:30:00Z"),
        ("AAPL", "US", US_END, "2027-01-05T21:00:00Z"),
    ):
        key = lookup(symbol, country)
        p, r = sample(symbol, country)
        packet_bytes = packet((p, r))
        for cutoff in (DECISION, plus(end, -1), end, plus(end, 3), expires, plus(expires, 1)):
            assess(test(*packet_bytes, cutoff), "rejected")
            rejected += 1
        for cutoff in (plus(end, 4), plus(expires, -1)):
            assess(test(*packet_bytes, cutoff), "reviewed", {key: ("10", "10.25", plus(end, 4))})
            accepted += 1
        for price_last in (True, False):
            later = plus(end, 4).replace("Z", ".000001Z")
            a = p | {"retrieved_utc": later if price_last else plus(end, 4)}
            b = r | {"retrieved_utc": plus(end, 4) if price_last else later}
            data = packet((a, b))
            assess(test(*data, later), "reviewed", {key: ("10", "10.25", later)})
            assess(test(*data, plus(end, 4)), "rejected")
            accepted += 1
            rejected += 1
        # Publication can be at the scheduled end. Receipt must come later.
        immediate = end.replace("Z", ".000001Z")
        exact = dict(published_utc=end, retrieved_utc=immediate)
        assess(test(*packet((p | exact, r | exact)), immediate), "reviewed",
               {key: ("10", "10.25", immediate)})
        accepted += 1
        for field, value in (("retrieved_utc", end), ("published_utc", plus(end, -1))):
            for p0, r0 in ((p | exact | {field: value}, r | exact),
                           (p | exact, r | exact | {field: value})):
                assess(test(*packet((p0, r0)), immediate), "rejected")
                rejected += 1
    # These are valid adjacent pairs for other windows, unsuitable for this fixed test.
    for pair, cutoff in (
        (sample(close="2027-01-04T15:30:00Z", earlier="2027-01-01"), plus(US_END, 5)),
        (sample("AAPL", "US", close="2027-01-05T21:00:00Z", earlier="2027-01-04"),
         "2027-01-05T21:00:05Z"),
        (sample("AAPL", "US", close="2026-12-31T21:00:00Z", earlier="2026-12-30"),
         "2027-01-01T01:00:00Z"),
    ):
        independently_importable(packet(pair), cutoff)
        assess(test(*packet(pair), cutoff), "rejected")
        rejected += 1
    return dict(valid_windows=accepted, rejected_windows=rejected)


def stages(test):
    il = [sample("TSEM", "IL", 0, "990", "1000", "agorot"),
          sample("TEVA", "IL", 1, "10", "10"),
          sample("LUMI", "IL", 2, "1025", "1000", "agorot")]
    us = [sample("LGHL", "US", 3), sample("ABAT", "US", 4),
          sample("TSEM", "US", 5, "11", "10"), sample("GOOGL", "US", 6)]
    ti, tu = plus(IL_END, 4), plus(US_END, 4)
    expected_il = {lookup("LUMI", "IL"): ("10", "10.25", ti),
                   lookup("TSEM", "IL"): ("10", "9.9", ti),
                   lookup("TEVA", "IL"): ("10", "10", ti)}
    expected_us = {lookup("TSEM", "US"): ("10", "11", tu),
                   lookup("GOOGL", "US"): ("10", "10.25", tu)}
    for items, at, expected in ((il, ti, expected_il), (us, tu, expected_us)):
        first = assess(test(*packet(*items), at), "reviewed", expected)
        second = assess(test(*packet(*items[::-1]), at), "reviewed", expected)
        need(first == second, "order-dependent observations")
    independently_importable(packet(*us[:2]), tu)
    assess(test(*packet(*us[:2]), tu), "reviewed")
    assess(test(*packet(*us, *il), tu), "rejected")
    assess(test(*packet(*il, *us), ti), "rejected")
    return dict(stage_controls=5, mixed_market_windows_rejected=2)


def invalid_records(test):
    p, r = sample()
    anchor = sample("TSEM", "IL", 1)
    cutoff = plus(IL_END, 5)
    changes = [
        ("country", "US"), ("venue", "XNAS"), ("symbol", "TSEM"),
        ("instrument_id", lookup("TSEM", "IL")[-1]), ("currency", "USD"),
        ("unit", "cents"), ("unit", "ILS"), ("asof", FIRST), ("prior_asof", "2026-12-30"),
        ("price", ""), ("price", "-10"), ("price", "NaN"), ("prior", "0"),
        ("prior", "1e-3"), ("prior", "0.000000001"), ("price_kind", "reference"),
        ("authorized", "no"), ("continuity", "unknown"), ("adjustment", "adjusted"),
        ("source_ref", "../sensitive.csv"), ("source_ref", "https://example.invalid/q"),
    ]
    changes_r = [
        ("status", "halt"), ("prior_status", "inactive"), ("kind", "adr"),
        ("action_from", "2026-12-30"), ("action_through", FIRST),
        ("prior_issue_id", lookup("TSEM", "IL")[-1]), ("issue_id", lookup("TEVA", "IL")[-1]),
        ("source_id", "synthetic"), ("source_ref", p["source_ref"]),
        ("action_ref", "../sensitive.csv"), ("authorized", "no"), ("continuity", "unknown"),
    ]
    for bad in ([(p | {field: value}, r) for field, value in changes] +
                [(p, r | {field: value}) for field, value in changes_r]):
        assess(test(*packet(anchor, bad), cutoff), "rejected")
    # A structurally valid pair for an unrelated symbol must not be silently accepted or dropped.
    unrelated = {"symbol": "PLRM", "instrument_id": "BBG000BBBCF7"}
    foreign = (p | unrelated, r | unrelated | {"issue_id": unrelated["instrument_id"],
                                             "prior_issue_id": unrelated["instrument_id"]})
    off = packet(anchor, foreign)
    independently_importable(off, cutoff)
    assess(test(*off, cutoff), "rejected")
    price, roster = packet((p, r))
    malformed = [
        (price, None), (None, roster), (price, b""), (b"", roster), (roster, price),
        (b"\xef\xbb\xbf" + price, roster), (price, roster + b"\n"),
        (price + b"incomplete\n", roster), (price, roster + b"incomplete\n"),
        (price + price.splitlines()[1] + b"\n", roster), (price, roster + roster.splitlines()[1] + b"\n"),
        ("untrusted.csv", roster), (price, Path("untrusted.csv")), (b"../untrusted.csv", roster),
        ("https://example.invalid/untrusted.csv", roster), (price, "//offline.invalid/untrusted.csv"),
        (b"untrusted.csv", b"untrusted.csv"), (bytearray(price), roster),
    ]
    for left, right in malformed:
        assess(test(left, right, cutoff), "rejected")
    return dict(mixed_mutations=len(changes)+len(changes_r), out_of_scope_rejected=1,
                malformed_envelopes=len(malformed))


def joined(windows):
    ti, tu = plus(IL_END, 4), plus(US_END, 4)
    il = (*packet(sample()), ti)
    us = (*packet(sample("AAPL", "US")), tu)
    left, right = lookup("LUMI", "IL"), lookup("AAPL", "US")
    li = {left: ("10", "10.25", ti)}
    lu = {right: ("10", "10.25", tu)}
    both = windows(us=us, il=il, cutoff=tu, synthetic=True)
    result = assess(both, "reviewed", li | lu)
    need(result[left]["pair"]["batch_cutoff_utc"] == ti and result[right]["pair"]["batch_cutoff_utc"] == tu,
         "receipt windows merged")
    assess(windows(us=il, il=us, cutoff=tu, synthetic=True), "rejected")
    assess(windows(us=us, il=il, cutoff=ti, synthetic=True), "partial", li)
    assess(windows(us=(us[0], il[1], tu), il=il, cutoff=tu, synthetic=True), "partial", li)
    assess(windows(us=us, il=(il[0], il[1], tu), cutoff=tu, synthetic=True), "partial", lu)
    assess(windows(us=(None, us[1], tu), il=(il[0], None, ti), cutoff=tu, synthetic=True), "rejected")
    return 6


def boundary_controls(api):
    public = api["follow"]
    initial = public(None, None, DECISION)
    need(initial["synthetic"] is False and initial["decision_utc"] == DECISION, "decision time")
    pristine = json.dumps(initial, sort_keys=True)
    original = assess(initial, "missing")
    for k in KEYS:
        if KEYS[k] in ("investigate", "context"):
            need(original[k]["reason"] == "not_yet_available", "missing date reason")
    original[lookup("LUMI", "IL")]["gaps"].clear()
    initial["windows"]["IL"]["second"]["day"] = "2027-02-01"
    need(json.dumps(public(None, None, DECISION), sort_keys=True) == pristine, "mutable cached decision")
    missing = assess(public(None, None, plus(US_END, 5)), "missing")
    need(missing[lookup("LUMI", "IL")]["reason"] == "fixed_window_missed" and
         missing[lookup("AAPL", "US")]["reason"] == "missing_pair", "market-specific gaps")
    bad_cutoffs = (plus(DECISION, -1), None, "2027-01-01", "2027-01-01T11:50:00+00:00",
                   "2027-01-01T11:50:00.0000001Z", "2027-02-29T00:00:00Z")
    for cutoff in bad_cutoffs:
        assess(public(None, None, cutoff), "rejected")
    il = (*packet(sample()), plus(IL_END, 4))
    us = (*packet(sample("AAPL", "US")), plus(US_END, 4))
    assess(public(*il), "rejected")
    assess(public(*us), "rejected")
    assess(api["follow_windows"](us=us, il=il, cutoff=us[-1]), "rejected")
    return dict(invalid_cutoffs=len(bad_cutoffs), public_fixtures_rejected=3)


def identity_and_scale(test):
    p, r = sample("GOOGL", "US")
    need(lookup("GOOGL", "US")[-1] == lookup("GOOG", "US")[-1], "share-class control")
    invalid = [
        (p | {"symbol": "GOOG"}, r | {"symbol": "GOOG"}),
        (p | {"symbol": "googl"}, r | {"symbol": "googl"}),
        (p | {"venue": "NASDAQ"}, r | {"venue": "NASDAQ"}),
        (p | {"unit": "agorot"}, r),
        (p | {"currency": "ILS"}, r | {"currency": "ILS"}),
        (p, r | {"prior_issue_id": fake_issue(9)}),
    ]
    for bad in invalid:
        assess(test(*packet(bad), plus(US_END, 5)), "rejected")
    # A consistent false unit assertion is undetectable from a pair of decimal strings alone.
    for unit, prior, current in (("major", "1000", "1025"), ("agorot", "10", "10.25")):
        example = sample(unit=unit, current="1025", prior="1000")
        at = plus(IL_END, 4)
        assess(test(*packet(example), at), "reviewed", {lookup("LUMI", "IL"): (prior, current, at)})
    return dict(identity_or_unit_rejected=len(invalid), valid_unit_interpretations=2)


def check():
    api = run_path(str(ROOT / "follow.py"))
    test = api["_follow"]
    def fictional(p, r, at):
        return test(p, r, at, synthetic=True)
    return dict(denominator=len(KEYS), observed_without_inputs=0, **boundary_controls(api),
                **valid_windows(fictional), **stages(fictional), **invalid_records(fictional),
                **identity_and_scale(fictional),
                joined_packets=joined(api["_follow_windows"]))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
