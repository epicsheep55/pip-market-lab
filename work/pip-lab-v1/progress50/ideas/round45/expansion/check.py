"""PIP-383 archive 04. Print metadata only, without opening any candle or ledger."""
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path


lab = Path(__file__).resolve().parents[4]
files = [
    "three_places/" + f for f in ("Code.json", "Freeze.json", "Plan.md", "Source.json", "Requests.json")
] + ["progress50/ideas/expansion/round2/Note.md", "progress50/source/Plan.md", "teams/quantity_hold/Plan.md"]
raw = {f: (lab / f).read_bytes() for f in files}
inputs = {f: sha256(data).hexdigest() for f, data in raw.items()}
code, freeze, source, requests = [json.loads(raw["three_places/" + x + ".json"])
                                  for x in ("Code", "Freeze", "Source", "Requests")]
assert code["Source.json"] == inputs["three_places/Source.json"]
assert code["Plan.md"] == freeze["sha256"] == inputs["three_places/Plan.md"]
assert all(source["sources"][f] == inputs["three_places/" + f] for f in ("Requests.json", "Plan.md", "Freeze.json"))
assert inputs[files[5]] == "d0185f61f9839d54cbf3637ca50f89465a34e507237fc9f7949e170a2d639e45"
start, stop = date(2019, 11, 1), date(2026, 12, 1)
day, ms = timedelta(days=1), 86400000
names = [r["symbol"].removesuffix("USDT") for r in requests]
assert names == "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()
assert all(f"{kind}/{s}.csv" in source["sources"] for kind in ("prices", "support") for s in names)
for request in requests:
    assert request["interval"] == "1d" and request["timeZone"] == "UTC"
    cursor = (start - date(1970, 1, 1)).days * ms
    for part in request["parts"]:
        assert cursor == part["startTime"] and part["count"] == part["limit"]
        cursor += part["count"] * ms
        assert cursor == part["endTime"] + 1
    assert cursor == (stop - date(1970, 1, 1)).days * ms
assert (stop - start).days == source["calendar_days"] == 2587
assert source["price_rows"] == len(names) * source["calendar_days"] == 31044
assert source["count_over_ticket"] == len(names)


def monday(t):
    first = t + (-t.weekday() % 7) * day
    return dict(first_possible_open=first, preceding_saturday=first-2*day, comparison_saturday=first-30*day)


review = date(2025, 8, 1)
warmup = review - 7*day
days = (stop - warmup).days
assert (stop - review).days == 487 and days == 494 and start <= warmup
seven = "BNB BTC ETH SOL TAO XRP ZEC".split()
common = sorted(set(names) & set(seven))
absent = sorted(set(seven) - set(names))
print(json.dumps(dict(
    id="04", archive="three_places", inputs=inputs,
    source="Binance public spot USDT", interval="1d UTC", symbols=names,
    first_date=start, last_date=stop-day, days_per_name=source["calendar_days"],
    daily_rows=source["price_rows"], request_parts=sum(len(r["parts"]) for r in requests),
    prior_use=["PIP-173", "PIP-174"], already_used=True,
    earlier_daily=dict(start=date(2020,1,1), end=date(2023,12,31), **monday(date(2020,1,1))),
    later_daily=dict(start=date(2024,1,1), end=stop-day, **monday(date(2024,1,1))),
    distinct_venue_from_binance_hourly=False, distinct_venue_from_kucoin=True, unseen_dates=False,
    reference_minima_above_ticket_count=source["count_over_ticket"],
    comparison=dict(start=review, end=stop-day, days=487, warmup_start=warmup, warmup_hours=168,
        hourly_symbols=seven, common=common, absent=absent, review_count=487*4,
        calendar_days_including_warmup=days, daily_rows_original_twelve=days*len(names),
        hourly_rows_if_original_twelve_retained=days*24*len(names),
        daily_rows_of_seven_present=days*len(common), daily_rows_of_seven_missing=days*len(absent),
        hourly_rows_of_seven_required=days*24*len(seven), hourly_rows_supplied=0,
        missing_for_absent_three=days*24*len(absent), missing_for_daily_only_four=days*24*len(common),
        first_review_utc="2025-08-01T00:00Z", first_possible_entry_utc="2025-08-01T01:00Z",
        first_ordinary_exit_utc="2025-08-02T01:00Z", missing_hourly_warmup_rows=168*len(seven),
        missing_example="SOL 2025-07-25T00:00Z", daily_clock_if_reused=monday(review)),
    usable_unchanged=False, action="Withhold the hourly comparison. No added coins or daily-to-hourly conversion."
), default=str, indent=2, sort_keys=True))
