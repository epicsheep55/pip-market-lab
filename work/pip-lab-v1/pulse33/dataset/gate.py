"""Frozen structural clock checks. A passing row alone is never an approved live quote."""
from datetime import datetime, UTC
from decimal import Decimal
import re


def check(row, expected_symbol):
    keys={"symbol","price","currency","quote_utc","received_utc","mode","delay_seconds"}
    if type(row) is not dict or row.keys()!=keys or type(expected_symbol) is not str:
        return False
    if not re.fullmatch("[A-Z0-9]+(?:[.-][A-Z0-9]+)*",expected_symbol):
        return False
    if any(type(k) is not str or type(v) is not (int if k=="delay_seconds" else str) for k,v in row.items()):
        return False
    if row["symbol"]!=expected_symbol or row["currency"]!="USD":
        return False
    price=row["price"]
    if not re.fullmatch(r"(?:[1-9][0-9]*|0)(?:\.[0-9]+)?",price) or Decimal(price)<=0:
        return False
    shift=row["delay_seconds"]
    if not ((row["mode"]=="realtime" and shift==0) or (row["mode"]=="delayed" and shift in (900,1200))):
        return False
    try:
        times=[datetime.fromisoformat(row[k]) for k in ("quote_utc","received_utc")]
    except ValueError:
        return False
    for k,dt in zip(("quote_utc","received_utc"),times):
        if dt.strftime("%Y-%m-%dT%H:%M:%SZ")!=row[k] or dt.tzinfo!=UTC:
            return False
        if not datetime(2026,12,30,14,30,tzinfo=UTC)<=dt<datetime(2026,12,30,21,tzinfo=UTC):
            return False
    age=(times[1]-times[0]).total_seconds()
    return shift<=age<=shift+120
