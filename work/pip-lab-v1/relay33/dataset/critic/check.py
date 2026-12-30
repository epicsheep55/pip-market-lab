"""PIP-456. Pre-purchase records only. Python 3.12, -B -I -S."""
from csv import reader
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RANKS = "progress50/ideas/round47/breadth/Ranks.csv"
CHOICES = "progress50/ideas/round47/breadth/Choices.csv"
SCHEDULE = "relay128/ideas/breadth/Schedule.csv"
PINS = {
    RANKS: "4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355",
    CHOICES: "a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7",
    SCHEDULE: "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
}
SYMBOLS = "BNB BTC ETH SOL TAO XRP ZEC".split()
K, B = "kucoin", "binance"


def need(ok, tag):
    if not ok:
        raise ValueError(tag)


def table(path, header):
    raw = (ROOT / path).read_bytes()
    need(sha256(raw).hexdigest() == PINS[path], path)
    rows = reader(StringIO(raw.decode("ascii")))
    need(next(rows) == header.split(","), header)
    return rows


def times(year):
    begin = datetime(year, 8, 1, tzinfo=UTC)
    end = datetime(2026, 12, 1, tzinfo=UTC)
    return {(begin + timedelta(hours=n)).strftime("%Y-%m-%dT%H:%MZ")
            for n in range(0, (end - begin).days * 24, 6)}


def source(full):
    expected = {(f, d) for d in full for f in (K, B)}
    ranks = {}
    for f, d, rise, weak, *tail in table(RANKS,
            "feed,decision,rising,down_hours,BNB,BTC,ETH,SOL,TAO,XRP,ZEC,maximum,ties,winner"):
        points = dict(zip(SYMBOLS, map(int, tail[:-3]), strict=True))
        high = max(points.values())
        leaders = [s for s in points if points[s] == high]
        need(0 <= int(rise) <= 7 and 0 <= min(points.values()) <= high <= int(weak) <= 24,
             "rank bounds")
        need([str(high), str(len(leaders))] == tail[-3:-1], "top count")
        symbol = leaders[0] if int(rise) >= 4 and high and len(leaders) == 1 else ""
        need(symbol == tail[-1] and (f, d) not in ranks, "winner or duplicate")
        # A blank carries no period even when the count is seven.
        period = "" if not symbol else ("72" if rise == "7" else "24")
        ranks[f, d] = symbol, rise, period
    need(ranks.keys() == expected, "rank grid")
    votes = {}
    for d, k, b in table(CHOICES, "decision,kucoin,binance"):
        need(d not in votes and (k, b) == (ranks[K, d][0], ranks[B, d][0]), "choices")
        votes[d] = k, b
    need(votes.keys() == full, "vote grid")
    observed = {}
    for f, d, sym, rise, hold in table(SCHEDULE, "feed,decision,symbol,rising,hours"):
        need((f, d) not in observed, "duplicate schedule key")
        observed[f, d] = sym, rise, hold
    need(observed == ranks, "PIP-440 differs from independent nomination branches")
    return ranks


def compare(records, dates):
    def keys(feed, period=None):
        return {(d, sym) for (f, d), (sym, _, hold) in records.items()
                if f == feed and d in dates and sym and (not period or period == hold)}

    k, b = keys(K), keys(B)
    agreed = k & b
    kd, bd = ({d for d, _ in pair} for pair in (k, b))
    long_k, long_b = keys(K, "72"), keys(B, "72")
    flips = agreed & (long_k ^ long_b)
    # Crossing seven is meaningful as a duration disagreement only with two
    # matching nominations. Comparing the raw counts is a separate diagnostic.
    raw = {d for d in dates if records[K, d][1] != records[B, d][1]}
    seven = [{d for d in dates if records[f, d][1] == "7"} for f in (K, B)]
    crosses = seven[0] ^ seven[1]
    need(flips == {key for key in agreed if key[0] in crosses}, "switch discrepancy")
    need(len(k ^ b) == len(kd ^ bd) + 2 * (len(kd & bd) - len(agreed)), "vote identity")
    need(len(dates) == len(dates - kd - bd) + len(kd ^ bd) + len(kd & bd), "missing clock")
    report = {
        "utc_reviews": len(dates), "both_blank": len(dates - kd - bd),
        "kucoin_only": len(kd - bd), "binance_only": len(bd - kd),
        "both_named_different": len(kd & bd) - len(agreed),
        "kucoin_votes": len(k), "binance_votes": len(b),
        "key_intersection": len(agreed), "key_union": len(k | b),
        "key_symmetric_difference": len(k ^ b),
        "raw_riser_mismatch": len(raw), "seven_condition_mismatch": len(crosses),
        "same_ticker_riser_mismatch": sum(d in raw for d, _ in agreed),
        "both_24h": len(agreed - long_k - long_b), "both_72h": len(long_k & long_b),
        "kucoin_24h_binance_72h": len(flips & long_b),
        "kucoin_72h_binance_24h": len(flips & long_k),
        "duration_mismatch": len(flips),
        "mismatch_keys": [list(x) for x in sorted(flips)],
        "threshold_without_shared_ticker": sorted(crosses - {d for d, _ in flips}),
    }
    return report, (k, b, agreed, long_k, long_b, flips)


def check():
    full, restart = times(2025), times(2026)
    records = source(full)
    a, first = compare(records, full)
    b, second = compare(records, restart)
    need(restart < full and all(y == {k for k in x if k[0] in restart}
         for x, y in zip(first, second, strict=True)), "restart is not an exact subset")
    for row, expected in ((a, [1948, 640, 635, 495, 780, 285, 38, 3, 6, 266, 227, 2, 0]),
                          (b, [488, 150, 147, 110, 187, 77, 12, 2, 2, 58, 51, 1, 0])):
        fields = ("utc_reviews kucoin_votes binance_votes key_intersection key_union "
                  "key_symmetric_difference raw_riser_mismatch seven_condition_mismatch "
                  "same_ticker_riser_mismatch both_24h both_72h kucoin_24h_binance_72h "
                  "kucoin_72h_binance_24h").split()
        need([row[f] for f in fields] == expected, "reference counts")
    need(a["mismatch_keys"] == [["2026-07-18T12:00Z", "BNB"], ["2026-08-14T00:00Z", "BNB"]]
         and b["mismatch_keys"] == a["mismatch_keys"][1:], "wrong UTC keys")
    missing = "2026-09-14T18:00Z"
    need(a["threshold_without_shared_ticker"] == b["threshold_without_shared_ticker"] == [missing]
         and records[K, missing] == ("TAO", "6", "24") and records[B, missing] == ("", "7", ""),
         "blank cannot receive a duration")
    need(all(records[K, t] == ("BNB", "6", "24") and records[B, t] == ("BNB", "7", "72")
             for t, _ in a["mismatch_keys"]), "switch direction")
    return {"full": a, "restart": b, "new_restart_nomination_keys": 0,
            "fresh_sale_credit": 0, "sha256": PINS.copy()}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
