"""Independent replay of a single archived TWSE daily file. No adapter imports or I/O beyond its CSV."""
from collections import Counter
import csv
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re


FILE = Path(__file__).resolve().parents[1] / "first/twse/diagnostic/bulk.bin"
SHA256 = "9c5e979a470d8ef2a9fc0e2b7dec9419f35a52d047fafe0c266c17aaf20e62dc"
HEADER = "日期,證券代號,證券名稱,成交股數,成交金額,開盤價,最高價,最低價,收盤價,漲跌價差,成交筆數"


def _archive():
    body = FILE.read_bytes()
    assert sha256(body).hexdigest() == SHA256
    source = csv.reader(StringIO(body.decode("utf-8"), newline=""), strict=True)
    assert next(source) == HEADER.split(",")
    records = list(source)
    assert all(len(row) == 11 for row in records)
    assert len(records) == len({row[1] for row in records}) == 1406
    assert {row[0] for row in records} == {"1151230"}
    return records


def _scope(symbol):
    """Only the archived shapes supported by the supplied codebook examples."""
    assert re.fullmatch(r"[0-9A-Z]{4,6}", symbol)
    if symbol.startswith("00"):
        assert symbol.isdigit() or (len(symbol) == 6 and symbol[:5].isdigit()
                                    and symbol[-1] in "ABDKLRTU")
        return "fund", None if symbol.endswith("K") else "TWD"
    if symbol.startswith("01"):
        assert re.fullmatch(r"01[0-9]{3}T", symbol)
        return "reit", "TWD"
    if symbol.startswith("02"):
        assert re.fullmatch(r"02[0-9]{3}[L0-9]", symbol)
        return "unknown", None
    if symbol.startswith("91"):
        assert symbol.isdigit() and len(symbol) in (4, 6)
        return "other", "TWD"
    assert symbol[0] != "0" and not symbol.startswith("92") and symbol[:4].isdigit()
    if len(symbol) == 4:
        return "common", "TWD"
    assert symbol[4:] in {*"ABCEFGHI", "Z1"}
    return "preferred", "TWD"


def _one(original, row):
    assert type(row) is dict
    roc, symbol, name, quantity, _, _, high, low, close, _, _ = original
    day = date(int(roc[:-4]) + 1911, int(roc[-4:-2]), int(roc[-2:])).isoformat()
    assert day == "2026-12-30"
    kind, currency = _scope(symbol)
    available = bool(close) and currency is not None
    expected = dict(source="twse", country="TW", venue="XTAI", asof=day,
                    symbol=symbol, name=name, kind=kind, currency=currency, prior=None,
                    price_kind="close" if available else "none",
                    volume=int(quantity) if quantity else None)
    for field, value in expected.items():
        assert field in row and type(row[field]) is type(value) and row[field] == value, field
    assert row.get("prior_asof") is None
    assert "close_reported" in row and (row["close_reported"] or "") == close
    assert row["close_reported"] is None or type(row["close_reported"]) is str
    if quantity:
        assert re.fullmatch(r"[1-9][0-9]*", quantity)
    if close:
        assert re.fullmatch(r"[0-9]+\.[0-9]{2}", close)
        assert 0 < Decimal(low) <= Decimal(close) <= Decimal(high)
    assert "price" in row
    if available:
        value = row["price"]
        assert type(value) is str and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value)
        assert Decimal(value) == Decimal(close)
    else:
        assert row["price"] is None


def _negative(records, rows):
    """Mutate copies of paired rows. Preserve the supplied normalized output."""
    def locate(test):
        return next(i for i, original in enumerate(records) if test(original))

    fund = locate(lambda x: x[1] == "0050")
    ordinary = locate(lambda x: x[1] == "2330")
    receipt = locate(lambda x: x[1].startswith("91"))
    unknown = locate(lambda x: x[1].startswith("02") and x[8])
    foreign = locate(lambda x: x[1].endswith("K") and x[8])
    empty = locate(lambda x: not x[3])
    volume_only = locate(lambda x: x[3] and not x[8])
    preferred = locate(lambda x: x[1].endswith("Z1"))
    edits = [
        (fund, dict(symbol="50")), (fund, dict(symbol=50)),
        (fund, dict(kind="common")), (ordinary, dict(kind="fund")),
        (receipt, dict(kind="adr")), (preferred, dict(kind="common")),
        (unknown, dict(kind="fund", currency="TWD", price=records[unknown][8], price_kind="close")),
        (foreign, dict(currency="TWD", price=records[foreign][8], price_kind="close")),
        (foreign, dict(close_reported=None)), (foreign, dict(volume=None)),
        (ordinary, dict(price=float(records[ordinary][8]))),
        (ordinary, dict(price=records[ordinary][8] + "e0")),
        (ordinary, dict(price=str(Decimal(records[ordinary][8]) * 100))),
        (ordinary, dict(price=records[ordinary][4])),
        (ordinary, dict(volume=records[ordinary][3])), (ordinary, dict(volume=True)),
        (ordinary, dict(volume=int(records[ordinary][10]))),
        (ordinary, dict(venue="ROCO")), (ordinary, dict(country="US")),
        (ordinary, dict(asof="2026-12-29")), (ordinary, dict(prior="1.00")),
        (ordinary, dict(prior_asof="2026-12-29")), (empty, dict(volume=0)),
        (volume_only, dict(price_kind="close", price="0")),
        (volume_only, dict(volume=None)),
    ]
    for i, patch in edits:
        try:
            _one(records[i], rows[i] | patch)
        except AssertionError:
            continue
        raise AssertionError(("undetected field change", tuple(patch)))
    return len(edits)


def check(rows):
    records = _archive()
    assert type(rows) is list and len(rows) == len(records)
    for original, row in zip(records, rows, strict=True):
        _one(original, row)
    kinds = Counter(row["kind"] for row in rows)
    assert kinds == dict(common=1091, fund=258, reit=6, preferred=27, other=10, unknown=14)
    missing = Counter((bool(r[8]), bool(r[3])) for r in records)
    assert missing == {(True, True): 1372, (False, True): 14, (False, False): 20}
    assert sum(r["volume"] or 0 for r in rows) == 4_861_448_402
    assert sum(r["price"] is not None for r in rows) == 1363
    assert sum(r["currency"] is None for r in rows) == 19
    assert sum(r["symbol"].startswith("0") for r in rows) == 278
    assert sum(r["symbol"].startswith("02") and bool(r["close_reported"]) for r in rows) == 5
    assert sum(r["symbol"].endswith("K") and bool(r["close_reported"]) for r in rows) == 4
    return dict(twse_rows=len(rows), kinds=dict(kinds), leading_zero_ids=278,
                source_missing_close=34, missing_volume=20, volume_only_at_source=14,
                withheld_currency=19, withheld_populated_close=9, twd_closes=1363,
                symbol_02_held=14, foreign_funds_held=5, mutations_rejected=_negative(records, rows))
