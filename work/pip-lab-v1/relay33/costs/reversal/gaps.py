"""PIP-450. Account-level KuCoin minus Binance, matched on window and fee."""
import csv
from decimal import Decimal as D, Inexact, InvalidOperation, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path


PIN = "06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdfa98aa2175595a"
PAIRS = tuple(product(("full", "restart"), (0, 200)))
KEYS = {(window, fee, venue) for window, fee in PAIRS for venue in ("kucoin", "binance")}


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _amount(row, key):
    raw = row.get(key)
    _need(type(raw) is str and raw.strip(), "Missing " + key)
    try:
        value = D(raw)
    except InvalidOperation as exc:
        raise ValueError("Invalid " + key) from exc
    _need(value.is_finite(), "Nonfinite " + key)
    return value


def _paired(rows):
    accounts = {}
    with localcontext(prec=96) as ctx:
        ctx.traps[Inexact] = True
        for row in rows:
            _need(row.get("micro") in ("0", "200"), "Unknown fee")
            key = row.get("window"), int(row["micro"]), row.get("feed")
            _need(key in KEYS and key not in accounts, "Unexpected or duplicate account")
            _need(row.get("problem") == "" and all(_amount(row, field) == 0 for field in
                  ("missing", "unresolved", "outstanding_debit")), "Incomplete account")
            sales = row.get("sales")
            _need(type(sales) is str and sales.isascii() and sales.isdigit(), "Invalid sale count")
            gross, cost, cash = (_amount(row, k) for k in ("gross", "cost", "cash"))
            _need(cost >= 0 and cash >= 0 and D(8) + gross - cost == cash == _amount(row, "remaining_cash"),
                  "Starting balance, booked costs or remaining cash disagree")
            accounts[key] = dict(gross=gross, cost=cost, cash=cash, sales=int(sales))
        _need(accounts.keys() == KEYS, "Missing account")
        result = {}
        for window, fee in PAIRS:
            left, right = (accounts[window, fee, feed] for feed in ("kucoin", "binance"))
            delta = {k: left[k] - right[k] for k in ("gross", "cost", "cash", "sales")}
            _need(delta["gross"] - delta["cost"] == delta["cash"], "Unreconciled closing gap")
            result[window, fee] = delta
        return result


def gaps(path_to_Accounts_csv: Path) -> dict:
    """Read a single closed PIP-440 account table, preserving exact dollar differences."""
    raw = path_to_Accounts_csv.read_bytes()
    _need(sha256(raw).hexdigest() == PIN, "PIP-440 source changed")
    return _paired(csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True))


def tests() -> int:
    rows = []
    for w, fee in PAIRS:
        for feed in ("kucoin", "binance"):
            kucoin = feed == "kucoin"
            gross = "0.500000000000001" if kucoin else "0.4"
            cost = ("0.3" if not fee else "0.1") if kucoin else "0.2"
            cash = str(D(8) + D(gross) - D(cost))
            rows.append(dict(window=w, feed=feed, micro=str(fee), gross=gross, cost=cost,
                             cash=cash, remaining_cash=cash, sales="3" if kucoin else "4",
                             missing="0", unresolved="0", outstanding_debit="0", problem=""))
    result = _paired(rows)
    assert set(result) == set(PAIRS)
    assert result["full", 0] == dict(gross=D(".100000000000001"), cost=D(".1"),
                                      cash=D(".000000000000001"), sales=-1)
    assert result["restart", 200] == dict(gross=D(".100000000000001"), cost=D("-.1"),
                                           cash=D(".200000000000001"), sales=-1)
    assert _paired(reversed(rows)) == result
    count = 4
    invalid = [rows[:-1], rows + [rows[0]], rows[:-1] + [rows[0]]]
    for changes in (dict(window="other"), dict(feed="BINANCE"), dict(micro="600"),
                    dict(micro="0200"), dict(missing="1"), dict(unresolved="1"),
                    dict(outstanding_debit=".000001"), dict(problem="missing"),
                    dict(sales="2.5"), dict(cost="NaN"), dict(gross=""), dict(remaining_cash="8.2"),
                    dict(cash="8.2", remaining_cash="8.2"), dict(cost="-.1")):
        invalid.append([dict(rows[0], **changes), *rows[1:]])
    for bad in invalid:
        try:
            _paired(bad)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Invalid synthetic account accepted")
    return count
