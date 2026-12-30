"""Pure, single-session classification of operator-supplied demo metadata."""
from datetime import UTC, datetime, timedelta
from re import fullmatch


_KEYS = frozenset("source source_mode price_utc received_utc confirmed_publish_time "
                  "delay_seconds real_account approved_public_demo symbol".split())
_OPEN = datetime(2026, 12, 30, 14, 30, tzinfo=UTC)
_END = datetime(2026, 12, 30, 21, tzinfo=UTC)


def _utc(value):
    if type(value) is str and fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6})?Z", value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _timing(row, as_of, freshness):
    price = _utc(row["price_utc"])
    received = _utc(row["received_utc"])
    if received is None or as_of is None or not _OPEN <= received <= as_of < _END:
        return "unverified"
    mode, lag = row["source_mode"], row["delay_seconds"]
    if mode == "previous_close":
        # Preserve the supplied category only. No inference of a prior trading day.
        if (row["price_utc"] is None or (price is not None and price.date() < _OPEN.date())) and (
                lag is None or (type(lag) is int and lag == 0)):
            return "previous_close"
        return "unverified"
    if price is None or price > received:
        return "unverified"
    if price < _OPEN:
        return "stale_sample"
    if mode in ("unknown", "demo"):
        # Even the slowest supported lag cannot explain an older example.
        return "stale_sample" if as_of - price > timedelta(seconds=1200+freshness) else "unverified"
    if type(lag) is not int or lag not in ((0,) if mode == "realtime" else (900, 1200)):
        return "unverified"
    earliest = price + timedelta(seconds=lag)
    if received < earliest:
        return "unverified"
    if as_of > earliest + timedelta(seconds=freshness):
        return "stale_sample"
    if row["confirmed_publish_time"] is not True:
        return "unverified"
    return "current" if mode == "realtime" else "delayed"


def classify(record, *, as_of_utc, freshness_seconds=120):
    """Timing describes the sample alone. Check demo_eligible for demo use only."""
    result = dict(access="unsupported", timing="unverified",
                  exchange_grant=False, demo_eligible=False)
    if (type(record) is not dict or record.keys() != _KEYS
            or any(type(k) is not str for k in record)
            or any(type(record[k]) is not str for k in ("source", "source_mode", "symbol"))
            or record["source"] not in ("eodhd", "twelve_data")
            or record["source_mode"] not in ("realtime", "delayed", "previous_close", "demo", "unknown")
            or record["symbol"] not in ("AAPL", "MSFT", "NVDA")
            or any(type(record[k]) is not bool for k in ("approved_public_demo", "real_account"))
            or type(freshness_seconds) is not int or not 0 <= freshness_seconds <= 120):
        return result
    if record["real_account"]:
        result["access"] = "account_required"
    elif record["approved_public_demo"]:
        result["access"] = "approved_public_demo"
    else:
        result["access"] = "incidental_demo"
    result["timing"] = _timing(record, _utc(as_of_utc), freshness_seconds)
    result["demo_eligible"] = (result["access"] == "approved_public_demo"
                               and result["timing"] in ("current", "delayed"))
    return result
