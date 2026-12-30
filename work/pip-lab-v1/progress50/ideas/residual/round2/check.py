"""Read local pages one at a time. No collector imports, online requests or scoring."""
import csv
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path


lab = Path(__file__).resolve().parents[4]
source = lab / "venue_public"
review = lab / "teams/venue_archive_check/Verified-20261228T231500Z.json"
proof = json.loads(review.read_bytes())
ledger = {row["file"]: row for row in proof["ledger"]}
assert len(ledger) == len(proof["ledger"]) == 63
for folder in ("records", "raw"):
    assert {p.name for p in (source / folder).iterdir()} == set(ledger)
collector = (source / "collect.py").read_bytes()
assert sha256(collector).hexdigest() == proof["frozen_inputs"]["files"]["collect.py"]
assert b"HOST='api.kucoin.com'" in collector
symbols = sorted(p.stem for p in source.glob("*.csv"))
assert symbols == sorted(proof["markets"]) == "BNB BTC ETH SOL TAO XRP ZEC".split()
start = int(datetime(2025, 7, 25, tzinfo=UTC).timestamp())
stop = int(datetime(2026, 12, 28, tzinfo=UTC).timestamp())
total = 0
for symbol in symbols:
    with (source / f"{symbol}.csv").open(encoding="ascii", newline="") as stream:
        rows = csv.reader(stream)
        assert next(rows) == "epoch open high low close volume turnover".split()
        first = last = None
        count = earlier = later = 0
        for page in range(9):
            key = f"{symbol}-{page}.json"
            receipt = (source / "records" / key).read_bytes()
            raw = (source / "raw" / key).read_bytes()
            rec = json.loads(receipt)
            assert sha256(receipt).hexdigest() == ledger[key]["record_sha256"]
            assert sha256(raw).hexdigest() == ledger[key]["raw_sha256"] == rec["digest"]
            assert rec["path"].startswith(f"/api/v1/market/candles?symbol={symbol}-USDT&type=1hour&")
            data = json.loads(raw)["data"]
            assert len(data) == rec["rows"] == (1440 if page < 8 else 984)
            for stamp, op, close, high, low, volume, turnover in reversed(data):
                epoch = int(stamp)
                assert next(rows) == [stamp, op, high, low, close, volume, turnover]
                if first is None:
                    first = epoch
                    assert first % 3600 == 0
                else:
                    assert epoch == last + 3600
                last = epoch
                earlier += epoch < start
                later += epoch >= stop
                count += 1
        assert next(rows, None) is None
    total += count
    print(symbol, datetime.fromtimestamp(first, UTC), datetime.fromtimestamp(last, UTC),
          "overlap", count - earlier - later, "earlier", earlier, "later", later)
    assert (first, last, count) == (start, stop - 3600, (stop - start) // 3600)
print(len(ledger), "KuCoin pages matched,", total, "hourly rows")
