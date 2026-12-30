"""Validate a single relative-hour synthetic frame, preserving unambiguous peer data."""
from decimal import Decimal

FEEDS = ("kucoin","binance")
SYMBOLS = ("BNB","BTC","ETH","SOL","TAO","XRP","ZEC")
ORDER = tuple((f,s) for f in FEEDS for s in SYMBOLS)
INDEX = {k:i for i,k in enumerate(ORDER)}
FIELDS = frozenset("feed symbol hour publication receipt revision final open low close".split())


def parse(t, rows):
    """Return (good, errors). Any error withholds the frame even when peers are valid."""
    if type(t) is not int or not -168 <= t <= 8735:
        return {}, ("frame-hour",)
    if type(rows) is not tuple:
        return {}, ("frame-type",)
    good, errors, seen = {}, [], set()
    if len(rows) != len(ORDER):
        errors.append("frame-count")
    closed = (t+1)*3600
    previous = -1
    for i,row in enumerate(rows):
        if type(row) is not dict:
            errors.append(f"row-{i}-type")
            continue
        f,s = row.get("feed"),row.get("symbol")
        if type(f) is not str or type(s) is not str or (f,s) not in INDEX:
            errors.append(f"row-{i}-identity")
            continue
        key = f,s
        label = f"{f}/{s}"
        # Check identity before content. A malformed second copy cannot resolve a conflict.
        if key in seen:
            good.pop(key,None)
            errors.append(f"{label}-duplicate")
            continue
        seen.add(key)
        if INDEX[key] < previous:
            errors.append(f"{label}-order")
        previous = INDEX[key]
        if row.keys()!=FIELDS or not all(type(name) is str for name in row):
            errors.append(f"{label}-fields")
            continue
        if type(row["hour"]) is not int or row["hour"]!=t:
            errors.append(f"{label}-hour")
            continue
        published, received = row["publication"], row["receipt"]
        if (type(published) is not int or type(received) is not int
                or not closed <= published <= received <= closed+1800):
            errors.append(f"{label}-timing")
            continue
        if type(row["revision"]) is not int or row["revision"]!=0 or row["final"] is not True:
            errors.append(f"{label}-version")
            continue
        prices = row["open"],row["low"],row["close"]
        if (not all(type(x) is Decimal and x.is_finite() and x>0 for x in prices)
                or prices[1]>min(prices[0],prices[2])):
            errors.append(f"{label}-prices")
            continue
        good[key] = prices
    errors.extend(f"{f}/{s}-missing" for f,s in ORDER if (f,s) not in seen)
    return good,tuple(errors)
