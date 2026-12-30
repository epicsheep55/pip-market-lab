"""Read-only calendar, observations, funding limits and missing-data challenges."""
import csv
import json
from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
DAY = timedelta(days=1)
MS = 86400000
UTC0 = date(1970, 1, 1)
FIRST, LAST = date(2020, 1, 1), date(2026, 6, 30)
COINS = ("BTC", "ETH")
FUNDS = ("SPY", "QQQ")


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path, digest):
    data = (LAB / path).read_bytes()
    need(sha256(data).hexdigest() == digest, "file mismatch " + str(path))
    return data


def rows(raw):
    return list(csv.DictReader(raw.decode("ascii").splitlines()))


def positive(text):
    value = Decimal(text)
    need(value.is_finite() and value > 0, "nonpositive or nonfinite")
    return F(value)


def dates(start, end):
    return [start + n * DAY for n in range((end - start).days + 1)]


def weekday(year, month, dow, number):
    d = date(year, month, 1)
    return d + DAY * ((dow - d.weekday()) % 7 + (number - 1) * 7)


def sessions():
    # The scheduled holidays and extraordinary closures cover the entire retained US file.
    closed = {date(2018, 12, 5), date(2025, 1, 9)}
    good_fridays = (403, 325, 414, 330, 419, 410, 402, 415, 407, 329, 418, 403)
    for y, gf in enumerate(good_fridays, 2015):
        ny = date(y, 1, 1)
        closed.add(ny + DAY if ny.weekday() == 6 else ny)
        for fixed in [date(y, 7, 4), date(y, 12, 25)] + ([date(y, 6, 19)] if y >= 2022 else []):
            closed.add(fixed + DAY * {5: -1, 6: 1}.get(fixed.weekday(), 0))
        last_monday = date(y, 5, 31)
        closed.update((date(y, *divmod(gf, 100)), weekday(y, 1, 0, 3), weekday(y, 2, 0, 3),
                       last_monday - DAY * last_monday.weekday(), weekday(y, 9, 0, 1), weekday(y, 11, 3, 4)))
    return [d for d in dates(date(2014, 12, 31), date(2026, 7, 17)) if d.weekday() < 5 and d not in closed]


def close_hour(d):
    # UTC on the dates used here. Two post-Thanksgiving closes end their US months early.
    summer = weekday(d.year, 3, 6, 2) < d < weekday(d.year, 11, 6, 1)
    short = d == weekday(d.year, 11, 3, 4) + DAY or (d.month, d.day) in ((7, 3), (12, 24))
    return (13 if short else 16) + (4 if summer else 5)


def start_ms(d):
    return (d - UTC0).days * MS


def sources():
    read("pulse33/challenge/Plan.md", "d7460d9844e791ff275ed8ee53f129996a8f764cce2e340f67eb92aa77a32a55")
    pins = json.loads(read("teams/adaptive_cross/Sources.json", "3a882ce4341ff80c5b19c8712c6551148de4b01f5310f79fe74483f103902a42"))["inputs"]
    source = json.loads(read("multi_asset/Source.json", "c8be39ee637dfcdd91b06f71c8f6e8f240067595bd2929b591ceaf2380f2fe51"))
    fetched = json.loads(read("multi_asset/Fetched.json", "44c7e1479a5ae52bdb96d58f21a609e6ca3518ebd5837bc6a66a75517262e992"))
    read("multi_asset/Source.md", source["plan"])
    need(len(read("multi_asset/Daily.parquet", fetched["sha256"])) == fetched["bytes"] == 11889203 and
         source["source_sha256"] == fetched["sha256"], "US archive provenance")
    need(source["daily_sha256"] == pins["../../multi_asset/Adjusted.csv"], "US adjusted provenance")
    stocks = rows(read("multi_asset/Adjusted.csv", source["daily_sha256"]))
    calendar = sessions()
    need(len(stocks) == source["sessions"] == 2902 and
         [q["Date"] for q in stocks] == [d.isoformat() for d in calendar], "US calendar")
    price = {(k, d, "close"): positive(r[k]) for d, r in zip(calendar, stocks, strict=True) for k in FUNDS}
    support = {}
    panel = json.loads(read("three_places/Source.json", pins["../../three_places/Source.json"]))

    def get(name):
        digest = panel["sources"][name]
        if name.endswith(".csv"):
            need(pins["../../three_places/" + name] == digest, "coin chain")
        return read("three_places/" + name, digest)

    receipts = json.loads(get("Requests.json"))
    rules = json.loads(get("Reference.json"))["market"]
    utc = dates(date(2019, 11, 1), date(2026, 11, 30))
    need(len(utc) == panel["calendar_days"] == 2587, "UTC dates")
    for coin, step in zip(COINS, ("0.00001", "0.0001"), strict=True):
        symbol = coin + "USDT"
        receipt, = [r for r in receipts if r["symbol"] == symbol]
        market, = [r for r in rules if r["symbol"] == symbol]
        need(receipt["timeZone"] == "UTC" and receipt["interval"] == "1d", "wrong venue clock")
        need(F(market["size"][0]["stepSize"]) == F(step) and
             F(market["notional"][0]["minNotional"]) == F(panel["minimum"][symbol]) == 5 and
             market["notional"][0]["avgPriceMins"] == 5, "illustrative price or size rule")
        cursor = start_ms(utc[0])
        for page in receipt["parts"]:
            need(cursor == page["startTime"] and page["count"] == page["limit"], "page coverage")
            cursor += MS * page["count"]
            need(cursor == page["endTime"] + 1, "page endpoint")
        need(cursor == start_ms(utc[-1] + DAY), "missing page")
        for d, bar, vol in zip(utc, rows(get("prices/" + coin + ".csv")),
                               rows(get("support/" + coin + ".csv")), strict=True):
            lo, op, cl, hi = [positive(bar[k]) for k in ("low", "open", "close", "high")]
            need(bar["date"] == d.isoformat() and lo <= min(op, cl) <= max(op, cl) <= hi, "OHLC gap")
            need((int(vol["open_ms"]), int(vol["close_ms"])) == (start_ms(d), start_ms(d + DAY) - 1)
                 and int(vol["trades"]) > 0, "volume clock")
            price[coin, d, "open"], price[coin, d, "close"] = op, cl
            support[coin, d] = (int(vol["open_ms"]), int(vol["close_ms"]), positive(vol["volume"]))
    return calendar, price, support


def schedule(calendar, price, support, first):
    active = [d for d in calendar if first <= d <= LAST]
    groups = {}
    for d in active:
        groups.setdefault((d.year, d.month), []).append(d)
    counts, delays, calendar_gaps = Counter(), Counter(), Counter()
    next_funding = []
    opens = {k: [] for k in COINS}
    volumes = {k: [] for k in COINS}
    half_days, prior_end = [], None
    appointments = []
    for (y, m), ds in groups.items():
        buy, sell, end = ds[4], ds[-1], date(y, m, monthrange(y, m)[1])
        dates_used = (buy, buy + DAY, sell, end, buy - DAY, end - DAY)
        appointments.append([s.isoformat() for s in dates_used])
        enter_us = start_ms(buy) + close_hour(buy) * 3600000
        exit_us = start_ms(sell) + close_hour(sell) * 3600000
        enter_crypto, exit_crypto = start_ms(buy + DAY), start_ms(end + DAY) - 1
        need(enter_us < enter_crypto < exit_us < exit_crypto, "chronology")
        if prior_end is not None:
            next_funding.append((enter_us - prior_end - 1) // 3600000)
        prior_end = exit_crypto
        delays[(enter_crypto - enter_us) // 3600000] += 1
        calendar_gaps[(end - sell).days] += 1
        if close_hour(sell) < 20:
            half_days.append(sell.isoformat())
        for k in FUNDS:
            for leg, d in (("entry", buy), ("exit", sell)):
                need(price.get((k, d, "close"), 0) > 0, k + " " + leg + " missing " + d.isoformat())
                counts["prices"] += 1
        for k in COINS:
            for leg, d, field, support_day, cutoff in (
                ("entry", buy + DAY, "open", buy - DAY, enter_us),
                ("exit", end, "close", end - DAY, exit_crypto),
            ):
                value = price.get((k, d, field), 0)
                need(value > 0, k + " " + leg + " missing " + d.isoformat())
                record = support.get((k, support_day))
                need(record is not None and record[0] == start_ms(support_day) and
                     record[1] == start_ms(support_day + DAY) - 1 < cutoff and record[2] > 0,
                     k + " " + leg + " support " + support_day.isoformat())
                if leg == "entry":
                    opens[k].append(value)
                volumes[k].append(record[2])
                counts["prices"] += 1
                counts["support"] += 1
    # Conservative for every modeled entry and all holding periods. Fees only reduce purchased units.
    floors = {k: int(min(opens[k]) * min(volumes[k]) / 100) for k in COINS}
    n = len(groups)
    need(counts == {"prices": 8 * n, "support": 4 * n} and min(next_funding) > 0, "clock coverage")
    return dict(months=n, sessions=len(active), utc_days=(LAST - first).days + 1, slots=dict(counts),
                end_date_gaps={str(k): v for k, v in sorted(calendar_gaps.items())},
                entry_delay_hours={str(k): v for k, v in sorted(delays.items())},
                next_funding_hours=[min(next_funding), max(next_funding)], early_closes=half_days,
                conservative_coin_budget_usd=floors, growth_covered_usd=min(floors.values()) * 10,
                appointment_sha256=sha256(json.dumps(appointments, separators=(",", ":")).encode()).hexdigest())


def adverse(calendar, price, support):
    refused = []
    for key, why in ((("ETH", date(2025, 1, 9), "open"), "ETH entry missing 2025-01-09"),
                     (("BTC", date(2025, 1, 7)), "BTC entry support 2025-01-07"),
                     (("QQQ", LAST, "close"), "QQQ exit missing 2026-06-30")):
        broken_price, broken_support = price.copy(), support.copy()
        if len(key) == 3:
            del broken_price[key]
        else:
            # Same positive, genuine volume type, wrong day. A test for a nonzero value alone would pass.
            broken_support[key] = support[key[0], key[1] + DAY]
        for first in (FIRST, date(2024, 1, 1)):
            try:
                schedule(calendar, broken_price, broken_support, first)
            except ValueError as error:
                need(str(error) == why, "unexpected denial " + str(error))
            else:
                raise AssertionError("missed " + why)
        refused.append(why)
    return refused


def verify():
    calendar, prices, support = sources()
    long = schedule(calendar, prices, support, FIRST)
    late = schedule(calendar, prices, support, date(2024, 1, 1))
    for result, expected in ((long, (78, 1631, 2373, 54)), (late, (30, 625, 912, 20))):
        need((result["months"], result["sessions"], result["utc_days"], result["end_date_gaps"]["0"])
             == expected, "period coverage")
        need(result["early_closes"] == ["2024-11-29", "2025-11-28"], "early close")
    need(long["conservative_coin_budget_usd"] == {"BTC": 408901, "ETH": 124332}, "volume limit")
    failed = adverse(calendar, prices, support)
    need(schedule(calendar, prices, support, FIRST) == long, "changed original")
    return dict(research_only=True, orders=0, archive_sessions=len(calendar), daily_bars_per_coin=len(support)//2,
                long=long, late=late, rejected_copies=failed, refused_schedule_checks=len(failed)*2)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
