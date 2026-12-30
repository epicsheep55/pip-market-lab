"""Offline check of one frozen TWSE daily file. Only aggregate findings are emitted."""
from collections import Counter
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import re
import runpy

HERE = Path(__file__).resolve().parent
PIN = "9c5e979a470d8ef2a9fc0e2b7dec9419f35a52d047fafe0c266c17aaf20e62dc"
HEADER = "日期 證券代號 證券名稱 成交股數 成交金額 開盤價 最高價 最低價 收盤價 漲跌價差 成交筆數".split()


def check():
    raw = (HERE.parent / "first" / "twse" / "diagnostic" / "bulk.bin").read_bytes()
    assert sha256(raw).hexdigest() == PIN
    first = runpy.run_path(str(HERE / "prior_codebook.py.txt"))
    final = runpy.run_path(str(HERE / "codebook.py"))
    reader = csv.reader(StringIO(raw.decode("utf-8"), newline=""), strict=True)
    assert next(reader) == HEADER
    names = set()
    kinds, currency, clocks, changes = (Counter() for _ in range(4))
    figures, special = Counter(), Counter()
    for raw_date, symbol, name, volume, _, _, _, _, close, _, _ in reader:
        assert symbol and name and symbol not in names
        names.add(symbol)
        assert re.fullmatch("[0-9]{7}", raw_date)
        stamp = date(1911 + int(raw_date[:3]), int(raw_date[3:5]), int(raw_date[5:]))
        clocks[stamp.isoformat()] += 1
        kind, ccy = final["classify"](symbol)
        prior = first["classify"](symbol)
        if prior != (kind, ccy):
            assert prior == ("unknown", None) and (kind, ccy) == ("other", "TWD")
            assert symbol.startswith("02")
            changes["ETN"] += 1
        kinds[kind] += 1
        currency[ccy or "withheld"] += 1
        # Compare independent name signals without inferring currency from names.
        assert name.endswith("-DR") == symbol.startswith("91")
        assert name.endswith("N") == symbol.startswith("02")
        assert bool(re.search(r"R[1-9]$", name)) == (kind == "reit")
        if kind == "preferred":
            assert "特" in name
        if kind == "other":
            special["TDR" if symbol.startswith("91") else "ETN"] += 1
        assert name.endswith(("+R", "+U")) == (ccy is None)
        if ccy is None:
            assert kind == "fund" and symbol.endswith("K")
            special[name[-2:]] += 1
        if volume:
            assert re.fullmatch("[0-9]+", volume) and int(volume) > 0
            figures["positive_source_volume"] += 1
        if close:
            assert re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", close) and Decimal(close) > 0
            assert volume
            figures["raw_positive_close"] += 1
            figures["usable_close" if ccy else "withheld_close"] += 1
            if kind == "common":
                figures["common_close"] += 1
            if symbol.startswith("02"):
                tick = Decimal("0.01") if Decimal(close) < 50 else Decimal("0.05")
                assert Decimal(close) % tick == 0
                figures["ETN_on_tick"] += 1
        else:
            figures["volume_without_close" if volume else "neither"] += 1
    assert clocks == {"2026-12-30": 1406}
    assert kinds == dict(common=1091, preferred=27, fund=258, reit=6, other=24)
    assert changes == {"ETN": 14} and currency == {"TWD": 1401, "withheld": 5}
    assert special == {"TDR": 10, "ETN": 14, "+R": 2, "+U": 3}
    assert figures == dict(positive_source_volume=1386, raw_positive_close=1372,
                           usable_close=1368, withheld_close=4, common_close=1075,
                           ETN_on_tick=5, volume_without_close=14, neither=20)
    return dict(sha256=PIN, distinct_symbols=len(names), dates=clocks, kind=kinds,
                currency=currency, labels=special, observed=figures,
                reclassified=changes, prior_synthetic=first["check"](),
                final_synthetic=final["check"]())


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
