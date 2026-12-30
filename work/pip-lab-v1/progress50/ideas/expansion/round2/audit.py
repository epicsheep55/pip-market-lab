"""Count available candles in the local three_places receipt, without a replay."""
import csv
import hashlib
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path


archive = Path(__file__).resolve().parents[4] / "three_places"
required = set("BNB BTC ETH SOL TAO XRP ZEC".split())
epoch = date(1970, 1, 1)
start = date(2019, 11, 1)
stop = date(2026, 12, 1)
day = timedelta(days=1)
day_ms = 86_400_000
days = (stop - start).days


def read(name):
    return json.loads((archive / name).read_text(encoding="utf-8"))


source = read("Source.json")
assert hashlib.sha256((archive / "Source.json").read_bytes()).hexdigest() == read("Code.json")["Source.json"]
for relative, digest in source["sources"].items():
    path = (archive / relative).resolve()
    assert path.is_relative_to(archive)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest

prices = {path.stem for path in (archive / "prices").glob("*.csv")}
assert prices == {path.stem for path in (archive / "support").glob("*.csv")}
requests = read("Requests.json")
assert [r["symbol"] for r in requests] == [name + "USDT" for name in sorted(prices)]
reference = read("Reference.json")
assert [r["symbol"] for r in requests] == [m["symbol"] for m in reference["market"]]
print(reference["provider"])
print("sources verified", len(source["sources"]), "requests", sum(len(r["parts"]) for r in requests))
print("tickers", sorted(prices), "available", sorted(prices & required), "missing", sorted(required - prices))

total = 0
for request in requests:
    ticker = request["symbol"][:-4]
    assert request["timeZone"] == "UTC" and request["interval"] == "1d"
    cursor = (start - epoch).days * day_ms
    for part in request["parts"]:
        assert cursor == part["startTime"] and part["count"] == part["limit"]
        cursor += part["count"] * day_ms
        assert cursor == part["endTime"] + 1
    assert cursor == (stop - epoch).days * day_ms
    with (archive / "prices" / f"{ticker}.csv").open(encoding="utf-8", newline="") as bars, (
        archive / "support" / f"{ticker}.csv"
    ).open(encoding="utf-8", newline="") as checks:
        for i, row, meta in zip(range(days), csv.DictReader(bars), csv.DictReader(checks), strict=True):
            stamp = start + i * day
            assert row["date"] == stamp.isoformat()
            assert int(meta["open_ms"]) == (stamp - epoch).days * day_ms
            assert int(meta["close_ms"]) - int(meta["open_ms"]) + 1 == day_ms
            assert Decimal(meta["volume"]) > 0 and int(meta["trades"]) > 0
            o, h, l, c = (Decimal(row[key]) for key in ("open", "high", "low", "close"))
            assert 0 < l <= min(o, c) <= max(o, c) <= h
            total += 1

assert total == source["price_rows"] and days == source["calendar_days"]
print("validated daily bars", total, "per ticker", days, start, "through", stop - day)
early = date(2025, 7, 18)
warm = date(2025, 7, 25)
main = date(2025, 8, 1)
end = date(2026, 12, 28)
for left, right in ((start, warm), (early, warm), (warm, main), (main, end), (warm, end)):
    span = (right - left).days
    available = max(0, (min(stop, right) - max(start, left)).days) * len(prices & required)
    expected = span * len(required)
    print(left, "through", right - day, "days", span, "daily present", available,
          "daily missing", expected - available, "all hourly OHLC missing", expected * 24)
