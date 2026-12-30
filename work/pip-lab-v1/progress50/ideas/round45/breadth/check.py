"""PIP-383. Metadata only. Print reproducible JSON, without touching price rows."""
from collections import Counter
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
FILES = (
    "sectors/Sources.md", "sectors/Source-design.json", "sectors/Downloads.json",
    "sectors/Prepared.json", "sectors/Operator.json", "teams/extension_transfer/Protocol.md",
    "teams/breadth_premium/Plan.md", "teams/breadth_premium/Source.json",
    "teams/breadth_premium/source_check/Scope.md", "teams/breadth_premium/source_check/Coverage.json",
    "teams/quantity_hold/Source.json",
)
H = timedelta(hours=1)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


def midnight(day):
    return datetime.fromisoformat(day).replace(tzinfo=UTC)


def window(first, end):
    ready = first + 168 * H
    d = ready + ((-ready.hour) % 6) * H
    reviews = []
    while d < end:
        reviews.append(d)
        d += 6 * H
    assert reviews
    eligible = [d for d in reviews if d + 25 * H < end]
    return dict(first_open_label=iso(first), first_completed_close_by=iso(first + H),
                end_exclusive=iso(end), consecutive_hours=(end-first)//H, ready=iso(ready),
                first_review=iso(reviews[0]), last_review=iso(reviews[-1]), reviews=len(reviews),
                first_review_history=[iso(reviews[0]-168*H), iso(reviews[0]-H)],
                reviews_with_25h_exit=len(eligible), last_review_with_25h_exit=iso(eligible[-1]))


def main():
    pins, data = {}, {}
    for file in FILES:
        path = ROOT / file
        assert path == path.resolve() and path.is_relative_to(ROOT)
        blob = path.read_bytes()
        pins[file] = sha256(blob).hexdigest()
        if file.endswith(".json"):
            data[file] = json.loads(blob)
    design = data[FILES[1]]["data"]
    downloads, prepared, operator = (data[k] for k in FILES[2:5])
    assert design["sources"]["Sources.md"] == pins[FILES[0]]
    assert design["plan"] == prepared["plan"]
    assert pins[FILES[1]] == downloads["pin"] == prepared["source"] == operator["source"]
    assert pins[FILES[2]] == prepared["downloads"] == operator["downloads"]
    assert pins[FILES[3]] == operator["prepared"]
    months = design["dates"]
    assert len(set(months)) == len(months) == 35 and (months[0], months[-1]) == ("2024-01","2026-11")
    files = {(r["symbol"], r["month"]): r for r in downloads["files"]}
    universe = {s for g in design["groups"].values() for s in g}
    assert len(files) == len(downloads["files"]) == 490
    assert files.keys() == {(s, m) for s in universe for m in months}
    statuses = Counter(r["status"] for r in files.values())
    assert statuses == {"verified": 452, "missing": 38} and statuses["verified"] == operator["verified"]
    issue_months = {}
    cohorts = {}
    for name, syms in design["groups"].items():
        usable = {}
        for s in syms:
            c = prepared["groups"][name]["coverage"][s]
            present = [files[s,m]["info"] for m in months if files[s,m]["status"] == "verified"]
            assert c["files"] == len(present)
            assert c["active"] == sum(z["usable"] for z in present)
            assert c["hours"] == 25560
            assert all(z["unit"] in (1000, 1000000) and
                       len(z["sha256"]) == len(z["proof_sha256"]) == 64 for z in present)
            usable[s[:-4]] = c["active"]
            if c["active"] < c["hours"]:
                issue_months[s[:-4]] = [m for m in months if files[s,m]["status"] == "missing"]
                assert len(issue_months[s[:-4]]) == c["missing_months"] == operator["missing"][s]
        sums = operator["groups"][name]
        assert sum(usable.values()) == sums["usable"]
        assert sums["hours"] == 7 * 25560
        cohorts[name] = dict(symbols=sorted(usable), hours=usable, expected=sums["hours"], usable=sums["usable"],
                             missing=sums["hours"]-sums["usable"], derived_table_sha256=prepared["groups"][name]["sha256"])
    assert set(issue_months) == {"MATIC", "TON"}
    # Prove the common hour span from the archive boundaries and usable counts.
    # A reported complete day alone would conceal the incomplete endpoint days.
    def endpoints(sym, month):
        info = files[sym+"USDT", month]["info"]
        unit = info["unit"]
        a, start_rem = divmod(info["first_open"], unit)
        b, end_rem = divmod(info["last_close"]+1, unit)
        assert a % 3600 == b % 3600 == start_rem == end_rem == 0
        assert info["usable"] == info["bars"] == (b-a)//3600 and not info["discarded"]
        return datetime.fromtimestamp(a, UTC), datetime.fromtimestamp(b, UTC)
    left, middle = endpoints("TON", "2024-08")
    sep, right = endpoints("MATIC", "2024-09")
    assert middle == sep == endpoints("TON", "2024-09")[0] == endpoints("MATIC", "2024-08")[1]
    assert issue_months["MATIC"] == months[9:] and issue_months["TON"] == months[:7] + months[30:]
    assert cohorts["next"]["hours"]["MATIC"] == (right-midnight("2024-01-01"))//H
    assert files["TONUSDT", "2026-06"]["info"]["discarded"] == {"truncated": 1}
    start, end = midnight("2024-01-01"), midnight("2026-12-01")
    assert (end-start)//H == 25560
    cohorts["upper"]["complete_seven"] = window(start, end)
    cohorts["next"]["complete_seven"] = window(left, right)
    broad = data[FILES[7]]
    audit = data[FILES[9]]
    assert audit["plan"] == pins[FILES[6]] and audit["scope"] == pins[FILES[8]]
    assert pins[FILES[2]] == broad["pins"][FILES[2]] == audit["pinned_receipts"]["pip-lab-v1/"+FILES[2]]
    assert broad["symbols"].keys() == audit["per_source"].keys() and len(broad["symbols"]) == 26
    by_interval = {}
    details = {}
    for symbol, row in broad["symbols"].items():
        other = audit["per_source"][symbol]
        for a, b in (("interval","cadence"),("complete_days","days_complete"),("first","first_complete"),
                      ("last","last_complete"),("incomplete_or_absent","days_missing")):
            assert row[a] == other[b]
        assert row["complete_days"] + row["incomplete_or_absent"] == audit["days"] == 1065
        by_interval.setdefault(row["interval"], []).append(symbol)
        rec = {key: row[key] for key in ("interval","first","last","complete_days","active")}
        if row["interval"] != "1d":
            assert other["active_intervals"] == row["active"]
        if row["interval"] == "5m":
            assert other["active_in_all_hours_days"] == 699
            rec.update(inactive=row["inactive"], days_with_activity_every_hour=699)
        if row["interval"] == "1h" and symbol not in ("TON", "MATIC"):
            assert midnight(row["first"]) + row["active"] * H == end
            assert row["complete_days"]*24 == row["active"]
            rec["first_168h_review"] = iso(midnight(row["first"])+168*H)
        elif row["interval"] == "1h":
            rec["first_168h_review"] = window(left, right)["first_review"] if symbol == "TON" else "2024-01-08T00:00Z"
        details[symbol] = rec
    assert {k:len(v) for k,v in by_interval.items()} == {"1d":12, "1h":11, "5m":3}
    assert all(midnight(details[s]["first"]) <= left for s in by_interval["1h"] if s not in ("TON","MATIC"))
    assert sum(x["complete_days"] for x in details.values()) == audit["complete_symbol_days"] == 24203
    assert audit["symbol_days"] == 27690
    sector = {s[:-4] for s in universe}
    assert sector <= details.keys()
    same_hour = sorted(set(by_interval["1h"]) & sector)
    same_day = sorted(set(by_interval["1d"]) & sector)
    for sym in same_hour:
        assert details[sym]["active"] == next(v["hours"][sym] for v in cohorts.values() if sym in v["hours"])
    for sym in same_day:
        proof = audit["cross_checks"][sym+" daily_hourly"]
        assert proof["pairs"] == 1065 and proof["differences"] == 0
    kucoin = set(data[FILES[10]]["sha256"])
    assert len(kucoin) == 7 and not data[FILES[10]]["stopped"]
    for group in cohorts.values():
        names = set(group["symbols"])
        group.update(shared_with_kucoin=sorted(names & kucoin), absent_from_kucoin=sorted(names-kucoin),
                     independent_two_feed_complete=names <= kucoin)
    return dict(
        study="PIP-383", scope="Metadata and coverage only. No price rows, scoring or orders.",
        inputs=pins, utc=True, warmup_hours=168, review_step_hours=6,
        sectors=dict(source="Binance spot USDT. Two seven-name groups from 31 Dec 2023 rank excluding USDT and USDC.",
                     months=35, slots=len(files), statuses=statuses, missing_archive_months=issue_months,
                     discarded="One truncated TON hour in June 2026.", groups=cohorts,
                     prior_use="PIP-48 used January 2024 warmup, then February 2024 through November 2026, splitting July 2025. Its minimum was four complete histories.",
                     first_prior_protocol_review="2024-02-01T00:00Z", previously_studied=True),
        breadth_premium=dict(source="PIP-249 historically assembled Binance spot USDT union. Weekly selection on daily records.",
            prior_use="Earlier Feb 2024 through Jul 2025. Later Aug 2025 through Nov 2026. Familiar dates and names.",
            symbols_by_input_interval={k:sorted(v) for k,v in by_interval.items()},
            per_symbol=details, first_complete_day_label="first", last_complete_day_label="last",
            complete_symbol_days=audit["complete_symbol_days"], calendar_symbol_days=audit["symbol_days"],
            same_venue_hourly_sector_inputs=same_hour, same_venue_daily_overlap=same_day,
            additional_daily_only_names=sorted(set(by_interval["1d"])-sector),
            matched_daily_pairs=1065*len(same_day), differing_daily_pairs=0,
            all_26_hourly_review=None, eleven_hourly_subset_common_window=window(left, right),
            five_minute_limit="699 days per symbol had a print in each hour. Counts cannot certify 12 active five-minute intervals in each hour or an exact opening fill.",
            limitation="Twelve original inputs are daily. Eight have hourly sector records, leaving four unsupported. MATIC ends before the three five-minute inputs start. No 26-name hourly test is supported.",
            missing_minimum_reference=audit["without_reference"],
            liquidity="Daily low times base volume was a turnover proxy. It does not establish intraday depth, historical minimums or executable small orders."),
        kucoin_manifest_symbols=sorted(kucoin),
        caveats=["An absent month cannot establish delisting. Do not fill, rename or substitute missing pairs.",
                 "Both studies share one venue. Same-source aggregates are not independent price evidence.",
                 "Conditioning on surviving symbols with complete data would change the fixed cohorts.",
                 "Historic use is documented. No clean holdout or training split is established by these manifests."])


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps(main(), indent=2, sort_keys=True))
