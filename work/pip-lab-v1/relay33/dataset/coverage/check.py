"""PIP-456. Compare the PIP-440 nominations before any account filters."""

import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

SOURCE = "relay128/ideas/breadth/Schedule.csv"
PIN = "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c"
START = datetime(2025, 8, 1, tzinfo=timezone.utc)
RESET = datetime(2026, 8, 1, tzinfo=timezone.utc)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
STEP = timedelta(hours=6)
KINDS = ("both_blank", "kucoin_only", "binance_only", "different_ticker",
         "same_24_24", "same_72_72", "same_24_72", "same_72_24")
EXPECTED = {
    "full": ((1200, 113, 108, 32, 266, 227, 2, 0), 38,
             ["2026-07-18T12:00Z", "2026-08-14T00:00Z"]),
    "restart": ((306, 35, 32, 5, 58, 51, 1, 0), 12, ["2026-08-14T00:00Z"]),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_schedule():
    with (Path(__file__).resolve().parents[3] / SOURCE).open("rb") as f:
        raw = f.read(121342)
    require(hashlib.sha256(raw).hexdigest() == PIN, "PIP-440 schedule changed")
    rows = csv.reader(io.StringIO(raw.decode("ascii")), strict=True)
    require(next(rows) == ["feed", "decision", "symbol", "rising", "hours"], "header")
    slots = {}
    for feed, t, symbol, rising, hours in rows:
        require(feed in ("kucoin", "binance"), "unknown feed")
        require((feed, t) not in slots, "duplicate scheduled review")
        require(rising in tuple("01234567"), "missing or malformed riser field")
        require(symbol in ("", "BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"),
                "unknown ticker")
        # Empty symbol and hours together mean an intentional non-nomination.
        expected = ("72" if rising == "7" else "24") if symbol else ""
        require(hours == expected, "missing, misplaced or inconsistent duration")
        slots[feed, t] = {"symbol": symbol or None, "rising": int(rising),
                          "hours": int(hours) if hours else None}
    require(len(slots) == 2 * ((END - START) // STEP), "wrong feed calendar size")
    return slots


def compare(slots, window, start):
    counts = dict.fromkeys(KINDS, 0)
    unequal_risers = 0
    splits, other = [], []
    n = (END - start) // STEP
    for i in range(n):
        t = (start + i * STEP).strftime("%Y-%m-%dT%H:%MZ")
        k, b = slots.get(("kucoin", t)), slots.get(("binance", t))
        require(k is not None and b is not None, "missing scheduled feed at " + t)
        ks, bs = k["symbol"], b["symbol"]
        same = ks is not None and ks == bs
        if same:
            kind = f"same_{k['hours']}_{b['hours']}"
        elif ks and bs:
            kind = "different_ticker"
        elif ks or bs:
            kind = "kucoin_only" if ks else "binance_only"
        else:
            kind = "both_blank"
        counts[kind] += 1
        unequal_risers += k["rising"] != b["rising"]
        if (k["rising"] == 7) != (b["rising"] == 7):
            (splits if same else other).append({"decision": t, "kucoin": k, "binance": b})

    expected, unequal, dates = EXPECTED[window]
    require(tuple(counts.values()) == expected and sum(expected) == n, "partition mismatch")
    require(unequal_risers == unequal, "riser count disagreement")
    require([x["decision"] for x in splits] == dates, "same-ticker split dates")
    for x in splits:
        require(x["kucoin"] == {"symbol": "BNB", "rising": 6, "hours": 24}
                and x["binance"] == {"symbol": "BNB", "rising": 7, "hours": 72},
                "wrong split ticker or direction")
    require(other == [{"decision": "2026-09-14T18:00Z",
                       "kucoin": {"symbol": "TAO", "rising": 6, "hours": 24},
                       "binance": {"symbol": None, "rising": 7, "hours": None}}],
            "unpaired threshold disagreement")
    return {"reviews": n, "partition": counts, "unequal_riser_counts": unequal_risers,
            "threshold_disagreements": len(splits) + len(other),
            "same_ticker": sum(counts[key] for key in KINDS if key.startswith("same_")),
            "same_ticker_splits": splits, "other_threshold_disagreements": other,
            "missing_feed_rows": 0, "missing_rising": 0, "missing_named_hours": 0}


def check():
    slots = read_schedule()
    full = compare(slots, "full", START)
    restart = compare(slots, "restart", RESET)
    return {"source": SOURCE, "sha256": PIN, "hours_order": ["kucoin", "binance"],
            "full": full, "restart": restart, "new_restart_reviews": 0}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
