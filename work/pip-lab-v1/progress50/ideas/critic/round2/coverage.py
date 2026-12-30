"""Offline archive identity, clock and completeness audit. No scoring or writes."""
from datetime import datetime, UTC
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
from struct import Struct
import calendar
import csv
import json
import math

LAB = Path(__file__).resolve().parents[4]
WORK = LAB.parent
ARCH = WORK / "pip-leap/architecture"
MACRO = WORK / "pip-eight-evidence/macro-archive"
LATER = LAB / "later_archive"
KU = LAB / "venue_public"
NAMES = "BNB BTC ETH SOL TAO XRP ZEC".split()
H = 3600
BIN = Struct("<7d")


def epoch(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())


def read(path, digest):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, path.name
    return json.loads(raw)


def data_ok(o, h, l, c, v, q):
    return (all(math.isfinite(a) and a > 0 for a in (o, h, l, c, v, q))
            and l <= min(o, c) <= max(o, c) <= h and .999*l*v <= q <= 1.001*h*v)


def months():
    past = read(ARCH / "manifest.json", "761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078")
    later = read(LATER / "Manifest.json", "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6")
    meta = read(LAB / "inputs/majors.json", "1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32")
    assert meta["symbols"] == [s + "USDT" for s in NAMES]
    assert meta["start"] == epoch("2024-07-01") and meta["end"] == epoch("2026-08-01")
    src = {(r["symbol"], r["month"]): r for r in past["sources"] + later["sources"]}
    assert len(src) == len(past["sources"]) + len(later["sources"]) == 203
    tape = LAB / "inputs/majors.bin"
    with tape.open("rb") as stored:
        assert sha256(stored.read()).hexdigest() == meta["sha"]
        stored.seek(0)
        duplicates = rows = compared = 0
        for base in NAMES:
            symbol = base + "USDT"
            clock = epoch("2024-07-01")
            for i in range(29):
                year, offset = divmod(2024 * 12 + 6 + i, 12)
                month = offset + 1
                date = f"{year:04}-{month:02}"
                r = src[symbol, date]
                name = f"{symbol}-1h-{date}.zip"
                assert name == r["file"]
                url = f"https://data.binance.vision/data/spot/monthly/klines/{symbol}/1h/{name}"
                assert r.get("url", r.get("archive")) == url
                directory = LATER if i >= 25 else MACRO if base == "BTC" else ARCH / "archive"
                path = directory / name
                raw = path.read_bytes()
                checksum = path.with_suffix(".zip.CHECKSUM").read_bytes()
                assert sha256(raw).hexdigest() == r["sha256"]
                assert checksum.decode("ascii").split() == [r["sha256"], name]
                if i >= 25 and r["origin"] != "data.binance.vision":
                    origin = WORK / r["origin"] / name
                    assert raw == origin.read_bytes()
                    assert checksum == origin.with_suffix(".zip.CHECKSUM").read_bytes()
                    duplicates += 1
                unit = 1000 if year == 2024 else 1_000_000
                with ZipFile(path) as z:
                    assert z.namelist() == [name[:-4] + ".csv"]
                    lines = z.read(z.namelist()[0]).decode("ascii").splitlines()
                assert len(lines) == 24 * calendar.monthrange(year, month)[1]
                for fields in csv.reader(lines):
                    assert len(fields) == 12 and int(fields[0]) == clock * unit
                    assert int(fields[6]) == (clock + H) * unit - 1
                    o,h,l,c,v,q,n,buy,buyq = (float(fields[k]) for k in (1,2,3,4,5,7,8,9,10))
                    assert data_ok(o,h,l,c,v,q) and 0 <= buy <= v and 0 <= buyq <= q
                    assert n == int(fields[8]) > 0
                    if i < 25:
                        assert stored.read(BIN.size) == BIN.pack(o,h,l,c,q,n,buyq)
                        compared += 1
                    clock += H
                    rows += 1
            assert clock == epoch("2026-12-01")
        assert not stored.read(1)
    print("Binance USDT", len(src), "ZIPs,", rows, "hours across all names,",
          compared, "binary matches,", duplicates, "duplicate ZIP/sidecar pairs")
    return epoch("2024-07-01"), clock


def kucoin():
    manifest = read(KU / "Manifest.json", "da449729bfeef5bb1034803abc99d4a430e14d4cd274070e8d202f8c4d60879e")
    assert len(manifest["records"]) == 63 and len(manifest["files"]) == 7
    count = 0
    for base in NAMES:
        clock = epoch("2025-07-25")
        file = KU / (base + ".csv")
        assert sha256(file.read_bytes()).hexdigest() == manifest["files"][file.name]
        with file.open(encoding="ascii", newline="") as stream:
            bars = csv.reader(stream)
            assert next(bars) == "epoch open high low close volume turnover".split()
            for page in range(9):
                name = f"{base}-{page}.json"
                item = read(KU / "records" / name, manifest["records"][name])
                assert item["symbol"] == base and item["start"] == clock
                assert item["path"] == (f"/api/v1/market/candles?symbol={base}-USDT&type=1hour"
                                        f"&startAt={clock}&endAt={item['stop']-1}")
                source = read(KU / "raw" / name, item["digest"])["data"]
                assert len(source) == item["rows"]
                for row in reversed(source):
                    ts, o, c, h, l, v, q = row
                    assert int(ts) == clock and next(bars) == [ts,o,h,l,c,v,q]
                    assert data_ok(*map(float, (o,h,l,c,v,q)))
                    clock += H
                    count += 1
                assert clock == item["stop"]
            assert next(bars, None) is None and clock == epoch("2026-12-28")
    print("KuCoin USDT", len(manifest["records"]), "pages,", count, "CSV matches")
    return epoch("2025-07-25"), clock


def window(label, a, b):
    hours, remainder = divmod(b - a, H)
    assert remainder == 0 and hours >= 168
    print(label, datetime.fromtimestamp(a, UTC).date(), "to",
          datetime.fromtimestamp(b, UTC).date(), "exclusive,", hours, "hours,",
          hours - 168, "after warmup,", len(range(a + 168 * H, b, 6 * H)),
          "review timestamps before any holding constraints")


def alternatives():
    # Filter incomplete sources by symbol and cadence, independent of any returns.
    fresh = json.loads((LAB / "fresh2/Archives.json").read_bytes())["files"]
    legacy = json.loads((ARCH / "origins/manifest.json").read_bytes())
    sections = json.loads((LAB / "sectors/Downloads.json").read_bytes())["files"]
    for label, entries in (("2018-19 requested", fresh), ("2020-24 archive", legacy),
                           ("sector archive", sections)):
        symbols = {r["symbol"] for r in entries}
        print(label, "missing", " ".join(n for n in NAMES if n+"USDT" not in symbols))
    matched = 0
    for r in sections:
        if not ("2024-01" <= r["month"] <= "2024-06" and
                r["symbol"] in {n+"USDT" for n in NAMES}):
            continue
        info = r["info"]
        path = (MACRO if r["symbol"] == "BTCUSDT" else LAB/"sectors/archive") / info["file"]
        assert sha256(path.read_bytes()).hexdigest() == info["sha256"]
        assert r["status"] == "verified" and info["expected"] == info["usable"]
        matched += 1
    print("Jan-Jun 2024 sector archive matched file hashes", matched, "of 42 required")
    for directory in ("three_places/prices", "next_six/prices"):
        files = {p.stem for p in (LAB / directory).glob("*.csv")}
        print(directory, "missing", " ".join(n for n in NAMES if n not in files))
    meta = json.loads((LAB / "inputs/solana.json").read_bytes())
    print("Other binary quotes", " ".join(meta["symbols"]))
    assert not any(n+"USDT" in meta["symbols"] for n in NAMES)
    pairs = json.loads((LAB / "teams/spot_fit_213/kucoin_rules.json").read_bytes())["items"]
    assert {(p["baseCurrency"],p["quoteCurrency"]) for p in pairs} == {(n,"USDT") for n in NAMES}
    print("KuCoin snapshot matches seven USDT labels, no proof of outside asset identity")


def fragment(start, end):
    snapshots = [
        read(LAB/"field/a.json", "481c4e8a7cd28f0e52fb73741bdb8a55fea9d4df7fd627598e024b2f38d7187d"),
        read(LAB/"field/b.json", "bdcf73f25301771cd300785ae9731146cb05e489cae13fe0a29c6e595ae0f2ee")
    ]
    for name in NAMES:
        seen = {}
        for snapshot in snapshots:
            bars = snapshot["bars"][name+"USDT"]
            assert len(bars) == 168
            for i, row in enumerate(bars):
                t = snapshot["asof"] - (168-i)*H
                assert t % H == 0 and row[0] == 1000*t and row[6] == (t+H)*1000 - 1
                assert data_ok(*[float(row[k]) for k in (1,2,3,4,5,7)]) and row[8] > 0
                assert seen.setdefault(t, row) == row
        retained = set(seen).intersection(range(start, end, H))
        assert len(seen) == 174 and retained == set(range(start + 477*H, end, H))
    print("Separate field snapshots per symbol, duplicate hours", 336-len(seen),
          "outside target", len(seen)-len(retained), "retained", len(retained),
          "December still missing", (end-start)//H-len(retained))
    clocks = [t for t in range(start, end, 6*H) if set(range(t-168*H,t,H)) <= retained]
    print("Six-hour review clocks with a full prior week in this fragment", len(clocks))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without optimization")
    a, b = months()
    c, d = kucoin()
    assert a < c < b < d
    window("Binance only earlier", a, c)
    window("Overlap", c, b)
    window("KuCoin required", c, d)
    print("December absent from Binance monthly files", (d - b) // H, "hours per name")
    fragment(b, d)
    check = json.loads((LAB / "teams/breadth_premium/source_check/Coverage.json").read_bytes())
    for name in NAMES:
        rec = check["per_source"][name]
        print(name, "independent historical audit", rec["cadence"], rec["first_complete"],
              rec["last_complete"], rec["days_complete"], "complete days")
        if name in ("TAO", "ZEC"):
            assert rec["active_intervals"] == (b - a) // H and rec["cadence"] == "1h"
    alternatives()
