"""Independent PIP-173 archive, UTC calendar and notional audit. No scoring or writes."""
from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3] / "three_places"
SOURCE = "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"
NAMES = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()
BEGIN, STOP = date(2019,11,1), date(2026,12,1)
EPOCH = date(1970,1,1)
MS = 86_400_000
DAYS = (STOP-BEGIN).days


def _pinned(name, digest):
    raw = (ROOT/name).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("frozen source changed: "+name)
    return raw.decode("ascii")


def _positive(raw):
    if not re.fullmatch(r"[0-9]+(?:[.][0-9]{1,8})?", raw) or Decimal(raw) <= 0:
        raise ValueError("invalid numeric observation")
    return Decimal(raw)


def _check_days(price, support):
    p = csv.reader(io.StringIO(price),strict=True)
    s = csv.reader(io.StringIO(support),strict=True)
    assert next(p) == ["date","open","high","low","close"]
    assert next(s) == ["open_ms","volume","close_ms","trades"]
    for i, (d,o,h,l,c), (opening,volume,closing,n) in zip(range(DAYS),p,s,strict=True):
        expected = BEGIN+timedelta(days=i)
        assert d == expected.isoformat()
        ms = (expected-EPOCH).days*MS
        assert opening == str(ms) and closing == str(ms+MS-1)
        assert n.isdecimal() and int(n) > 0
        o,h,l,c = map(_positive,(o,h,l,c))
        assert l <= min(o,c) <= max(o,c) <= h
        _positive(volume)
    return DAYS


def run():
    if not __debug__:
        raise RuntimeError("audit requires assertions")
    manifest = json.loads(_pinned("Source.json",SOURCE))
    hashes = manifest["sources"]
    expected = {f"{folder}/{t}.csv" for folder in ("prices","support") for t in NAMES}
    assert set(hashes) == expected | {"Plan.md","Freeze.json","Reference.json","Requests.json"}
    def read(name):
        return _pinned(name,hashes[name])
    freeze = json.loads(read("Freeze.json"))
    assert read("Plan.md") and freeze["sha256"] == hashes["Plan.md"]
    frozen_at = datetime.fromisoformat(freeze["frozen_utc"])
    batches, minima, gross_limits = 0, Counter(), {}
    parts = json.loads(read("Requests.json"))
    market = json.loads(read("Reference.json"))["market"]
    start_ms = (BEGIN-EPOCH).days*MS
    observations = 0
    for ticker, req, ref in zip(NAMES,parts,market,strict=True):
        pair = ticker+"USDT"
        assert req["symbol"] == ref["symbol"] == pair
        assert (req["timeZone"],req["interval"]) == ("UTC","1d")
        offset = 0
        for part in req["parts"]:
            assert part["startTime"] == start_ms + offset*MS
            assert 0 < part["count"] == part["limit"] <= 1000
            offset += part["count"]
            assert part["endTime"] == start_ms + offset*MS - 1
            stamp = datetime.strptime(part["queried_utc"],"%Y-%m-%d %H:%M:%S UTC")
            assert stamp.replace(tzinfo=timezone.utc) > frozen_at
            batches += 1
        assert offset == DAYS and ref["asof"].startswith("2026-12-28 ")
        size, = ref["size"]
        assert size["filterType"] == "LOT_SIZE"
        assert _positive(size["stepSize"]) <= _positive(size["minQty"]) <= _positive(size["maxQty"])
        rule, = ref["notional"]
        assert rule["filterType"] == "NOTIONAL" and rule["applyMinToMarket"] is True
        assert rule["avgPriceMins"] == 5 and manifest["minimum"][pair] == rule["minNotional"]
        limit = _positive(rule["minNotional"])
        assert limit == (1 if ticker=="DOGE" else 5)
        gross_limits[ticker] = limit
        minima[str(int(limit))] += 1
        observations += _check_days(read("prices/"+ticker+".csv"),read("support/"+ticker+".csv"))
    assert DAYS == manifest["calendar_days"] == 2587
    assert observations == manifest["price_rows"] == 31044
    assert all(v > Decimal("0.80") > Decimal("0.62") for v in gross_limits.values())
    assert manifest["count_over_ticket"] == 12
    return dict(source_sha256=SOURCE, pinned_files=len(hashes), batches=batches,
                first=BEGIN.isoformat(), last=(STOP-timedelta(days=1)).isoformat(),
                symbols=len(NAMES), days=DAYS, rows=observations, missing=0,
                reference="2026-12-28", minimum_usdt=dict(minima),
                blocked_at_080=sum(v>Decimal(".80") for v in gross_limits.values()))


if __name__ == "__main__":
    print(json.dumps(run(),sort_keys=True))
