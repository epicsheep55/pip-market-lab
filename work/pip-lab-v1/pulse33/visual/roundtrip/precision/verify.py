"""Offline source oracle for Pulse. Python 3.12 -B -I -S. No collection code."""
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parents[3]
VIEWS = ("overview", "prices", "news", "simulations", "teams")
PINS = {
    "operator/first/Failure.md": "26152985cde03299a5c81245357af2d9c3443d9bcba8874e619309f7b11d3405",
    "operator/second/Failure.md": "57d2e4e216ef14c7c551251674a55a28e72c974269b9a9bc604a5de2236a6336",
    "operator/HistoryVerified.json": "8aef27e9d52dc90a02e524973afbf114febd87ac48b9b3c31a1f820d04d4e900",
    "dataset/Receipt.json": "f2fb5c84b5f6e09738027dab4a5c47c5f4082a57b932db73849ab5ec4b688b5a",
    "dataset/demo/eodhd/Receipt.json": "04cbd318b2947031ab0b0bbd0c47824c6c35af1ec5e5ccac3d6187abc7b1afe5",
    "dataset/demo/twelve_data/Receipt.json": "bc1983997c2c87628dc1c3666ce63796e04fcf5bf6e956cb2eb588bcd71d6577",
    "opportunity/Catalogue.json": "b4ff0252fd29d3c9bded1e30ae31d8916a90baccc60afc6cdd5db5451a8e7018",
    "opportunity/PublicDocs.json": "0868141fda93b613f40bfe27bd347952f6fa1e2d16789c4cc5d5c6d0eb5c8eea",
    "opportunity/BOI.json": "fc9d7c215fa387603e187ba027257f596de4ba5017a8a3dc3678074c719c038e",
    "validation/Result.json": "c2a5fe1561232d5f0d52f440b3564789ce1be52330d6088e57ef3fba0bd728ec",
    "evidence50/Result.json": "554667b70e804a529269b7e510d6d18084d0ae3dd0f3047522a183e0bc3ac083",
    "routing/First.json": "b79922b9962690ac91dfb74f2b3ab218482b6f2ba69f2e4a921ecca2dd65e0d0",
    "routing/second/Initial.json": "f915189a739c94b34b68dbf8d3371c66542bba61294570bc735305691b0a6a54",
    "execution/FirstBook.json": "bd6ac051626b9c621053cbe5e9c9911e5a82808c3400d9fa27f8ee9678dcb4bb",
}


def read(name, expected=None):
    raw = (BASE / name).read_bytes()
    assert sha256(raw).hexdigest() == (expected or PINS[name]), name
    return json.loads(raw) if name.endswith(".json") else raw.decode()


def sealed_history():
    assert "Invalid job receipt" in read("operator/first/Failure.md")
    assert "never yielded a scored batch" in read("operator/second/Failure.md")
    batch = read("operator/HistoryVerified.json")
    jobs = batch["jobs"]
    assert len({x["pid"] for x in jobs}) == len(jobs) == batch["worker_count"] == 4
    assert batch["research_only"] and batch["orders"] == 0 and batch["all_overlapped"]
    overlap = min(x["finished_ns"] for x in jobs) - max(x["began_ns"] for x in jobs)
    assert round(D(overlap) / 1_000_000, 3) == D(str(batch["simultaneous_window_ms"])) == D("321.768")
    results = {}
    for j in jobs:
        data = read(j["folder"] + "/Result.json", j["reference_sha256"])
        canon = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
        assert sha256(canon.encode()).hexdigest() == j["normalized_result_sha256"]
        assert j["orders"] == data["orders"] == 0 and j["research_only"] and data["research_only"]
        assert j["reference_equal"]
        results[j["name"]] = data
    stk, coin, prop, basket = (results[x] for x in ("stocks", "crypto", "property", "combined"))
    small, large = (stk["accounts"][x]["standard"] for x in ("8", "40000"))
    assert small["strategy"]["simulated_fills"] == 0 and small["strategy"]["cash"] == 8
    stock = large["strategy"]
    assert stock["cash"] < large["equal"]["cash"] < large["spy"]["cash"] and not stk["checks"]["passes"]
    assert stock["sales"] == 255 and stock["full_closures"] == 57 and stock["months"] == 126
    crypto = {(r["budget_usd"], r["span"]): r for r in coin["cases"]
              if r["strategy"] == "Quiet" and r["cost"] == "Base"}
    assert crypto["40000.00", "Long"]["end_usd"] is None
    assert crypto["8.00", "Long"]["status"] == "unfunded"
    late = crypto["40000.00", "Late"]
    assert late["months"] == 35 and late["status"] == "settled"
    vnq = {r["budget_cents"]: r for r in prop["cases"] if r["window"] == "full" and r["fee_bps"] == 5}
    assert not vnq[800]["eligible_model"] and vnq[800]["minimum_debit_cents"] == 2602
    withdrawal = vnq[4_000_000]["target"]
    assert withdrawal["paid_months"] == 9 and withdrawal["first_miss"] == "2015-10"
    guard = {r["start"]: r for r in basket["cases"]
             if r["policy"] == "Guard" and r["budget_usd"] == 40000 and r["cost"] == "Base"}
    assert not basket["all_improved"] and not basket["all_income_benchmarks"]
    return dict(simulations=len(jobs), first_attempts_unscored=2, overlap_ms=batch["simultaneous_window_ms"],
                orders=batch["orders"], stock_end=f'{stock["cash"]:.2f}',
                stock_average=f'{stock["average_monthly_net"]:.2f}', crypto_long=None,
                crypto_late_end=late["end_usd"], crypto_late_average=late["monthly_net_usd"],
                vnq_paid_months=withdrawal["paid_months"], vnq_first_miss=withdrawal["first_miss"],
                basket_end={k: r["terminal_usd"] for k, r in guard.items()})


def prices():
    us = read("dataset/Receipt.json")
    assert us["current_verified"] == us["precise_delayed_verified"] == us["orders"] == 0
    assert us["historical_bars"] == 1 and us["identity_holds"] == 1
    for provider, seconds in (("eodhd", 971), ("twelve_data", 12)):
        item = read(f"dataset/demo/{provider}/Receipt.json")
        assert item["accepted"] == 0 and item["demo_only"]
        for row in item["rows"]:
            label = row["last_quote_at_utc"] or row["timestamp_utc"]
            elapsed = datetime.fromisoformat(item["received_utc"]) - datetime.fromisoformat(label)
            assert elapsed.total_seconds() == row["age_seconds"] == seconds
            assert row["identity_ok"] == (provider == "eodhd")
    access = [read("opportunity/" + p + ".json")["status"] for p in ("Catalogue", "PublicDocs", "BOI")]
    assert access == [404, 302, 404]
    tw = read("validation/Result.json")
    counts = tw["counts"]
    assert sum(counts["kinds"].values()) == tw["row_count"] == 1406
    assert counts["reported_closes"] - counts["withheld_currency"] == sum(counts["closes_by_kind"].values()) == 1368
    assert counts["supported_closes"] == 1368 and tw["identical_to_previous"] and not tw["realtime"]
    assert tw["additional_sessions"] == tw["verified_pairs"] == 0 and not tw["returns"]
    assert tw["asof"] == "2026-12-30" and "Open Government Data License v1.0" in tw["terms"]
    book = read("execution/FirstBook.json")
    assert book["venue"] == "Bitstamp" and book["orders"] == 0
    books = book["books"]
    assert {b["market"] for b in books} == {"BTC-USD", "ETH-USD", "SOL-USD"}
    assert len({b["source_us"] for b in books}) == 3
    return dict(us_current_verified=0, us_historical=1, demo_delay_only=us["demo_delay_range_only"],
                il_access_status=access, tw_date=tw["asof"], tw_supported=counts["supported_closes"],
                tw_common=counts["closes_by_kind"]["common"], tw_additional_sessions=0,
                tw_attribution=tw["terms"], bitstamp_opening_books=len(books))


def notices():
    source = read("evidence50/Result.json")
    nasdaq, fed, boi = (source["feeds"][x] for x in ("halts", "fed", "boi"))
    assert nasdaq["items"] == sum(nasdaq["counts"].values()) + len(nasdaq["records"]) == 42
    assert nasdaq["within_screen"] == 29 and nasdaq["corporate_actions_screened"] == 5
    assert {r["symbol"] for r in nasdaq["records"]} == {"ONCY", "LGHL"}
    for r in nasdaq["records"]:
        assert r["published_date"] == r["effective_date"] == "2026-12-29"
        assert r["available_utc"] == "2026-12-30T16:56:15Z"
        assert r["current_halt_status"] is r["resumption_confirmed"] is None
    assert fed["items"] == fed["counts"]["older_than_seven_days"] == 15 and fed["accepted"] == 0
    assert boi["items"] is boi["accepted"] is None and boi["requests"] == 0
    first, extra = read("routing/First.json"), read("routing/second/Initial.json")
    assert Counter(x["freshness"] for x in first["items"]) == {"older": 56, "date_review": 1}
    assert first["summary"]["entries"] == len(first["items"]) + len(first["update_only"]) + 3 == 80
    assert len(extra["items"]) == 28 and len(extra["incremental_ids"]) == 11
    assert all(x["freshness"] == "older" for x in extra["items"])
    return dict(halts=42, matched_halts=2, resumption=None, fed_read=15, fed_eligible=0,
                boi_eligible=None, issuer_initial_published=57, issuer_incremental_initial=11)


def run():
    return dict(history=sealed_history(), prices=prices(), news=notices())


def check_views(views: dict[str, str]):
    """Accept visible text for each individual view, without opening any draft."""
    assert set(views) == set(VIEWS)
    text = {k: " ".join(v.split()) for k, v in views.items()}
    assert all(text.values())
    for view, phrase in (("prices", r"historical|previous|prior|delayed|demonstration"),
                         ("news", r"source|report|published|observed|received"),
                         ("simulations", r"hypothetical|paper|modeled|simulat|historical"),
                         ("teams", r"team|contributor|research")):
        assert re.search(phrase, text[view], re.I), (view, phrase)
    return run()


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
