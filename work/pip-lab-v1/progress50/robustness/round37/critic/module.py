"""Independent prior-hour and entry-delay arithmetic, using existing sale marks only."""
from collections import defaultdict
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from runpy import run_path

SOURCE = Path(__file__).resolve().parents[3] / "ideas" / "round25" / "critic" / "check.py"
PIN = "32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892"
HORIZONS = (1, 4, 12, 24)


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def library():
    require(__debug__, "Assertions are required")
    require(sha256(SOURCE.read_bytes()).hexdigest() == PIN, "Archive library changed")
    return run_path(str(SOURCE))


def check_marks(lib, row, micro, d, prices, delay):
    """Check attribution to the supplied net and raw exit without a new sale quote."""
    _, c1, _, _, opening = prices
    units, debit = F(row["units"]), F(row["debit"])
    require(set(row["marks"]) == set(HORIZONS), "Missing or extra horizon")
    stop = None
    for h in HORIZONS:
        mark = row["marks"][h]
        require((mark["feed"], mark["micro"], mark["decision"], mark["symbol"], mark["entry"]) ==
                (row["signal"], micro, row["decision"], row["symbol"], row["entry"]), "Wrong mark")
        require(int(mark["horizon"]) == h and
                all(F(mark[k]) == F(row[k]) for k in ("units", "buy", "debit")), "Changed terms")
        exit_hour = lib["hour"](mark["exit"])
        require(lib["iso"](exit_hour) == mark["exit"], "Unaligned sale")
        reason = mark["reason"]
        require((reason == "time" and exit_hour == d+1+h) or
                (reason == "stop" and d+1 <= exit_hour < d+1+h), "Sale outside original horizon")
        sale, credit, net, raw, gross = (F(mark[k]) for k in ("sell", "credit", "net", "raw_exit", "gross"))
        require(min(sale, credit, raw) > 0 and credit - debit == net
                and units * sale * lib["DOWN"] - F(int(micro), 10**6) == credit,
                "Missing sale or invalid net")
        require(gross == units * (raw-opening), "Holding gain disagrees with raw exit")
        require(delay + gross == units * (raw-c1), "Delay and holding do not telescope")
        # The first two returns have different starting prices. Do not reuse
        # the dollar comparison as a substitute for the simple-return test.
        require((delay > gross) == (opening-c1 > raw-opening), "Dollar comparison")
        require((opening/c1-1 > raw/opening-1) == (opening*opening > raw*c1), "Return comparison")
        identity = (exit_hour, reason, raw, sale, credit, net, gross)
        if stop is not None:
            require(identity == stop, "A stopped trade changed at a later horizon")
        elif reason == "stop":
            stop = identity
        if h == 24:
            require(mark["exit"] == row["exit"] and reason == row["reason"]
                    and all(F(mark[k]) == F(row[k]) for k in ("sell", "credit", "net", "gross")),
                    "Original settlement changed")


def check(cases, lib, rules, tapes):
    by_market = defaultdict(lambda: defaultdict(list))
    totals = {}
    for case, rows in cases.items():
        window, feed, micro = case
        require(window in lib["START"] and feed in lib["FEEDS"] and micro in ("0", "200") and rows,
                "Missing or unknown cohort")
        seen = set()
        totals[case] = {"delay": F(0), "prior": F(0)}
        for row in rows:
            require((row["window"], row["signal"], row["execution"], row["mode"], row["micro"]) ==
                    (window, feed, feed, "daily", micro), "Mismatched cohort")
            d = lib["hour"](row["decision"])
            require(d not in seen and d % 6 == 0 and lib["START"][window] <= d and d+25 < lib["END"]
                    and row["decision"] == lib["iso"](d) and row["entry"] == lib["iso"](d+1),
                    "Repeated or invalid decision")
            seen.add(d)
            require(row["symbol"] in rules, "Unknown symbol")
            by_market[feed, row["symbol"]][d].append((case, row))

    checked = unique = 0
    for feed in sorted({key[0] for key in by_market}):
        for symbol, tape in tapes(feed):
            rule = rules[symbol]
            for d, records in by_market.pop((feed, symbol), {}).items():
                c2 = lib["quote"](tape, d-2)[3]
                c1 = lib["quote"](tape, d-1)[3]
                o0, _, _, c0 = lib["quote"](tape, d)
                o1 = lib["quote"](tape, d+1)[0]
                prices = (c2, c1, o0, c0, o1)
                unique += 1
                for case, row in records:
                    micro = case[2]
                    fixed = F(int(micro), 10**6)
                    require(tuple(F(row[k]) for k in ("c2","c1","o0","c0","o1")) == prices,
                            "Supplied price disagrees with historical bar")
                    units, buy, debit, cap = (F(row[k]) for k in ("units", "buy", "debit", "cap"))
                    require(0 < cap <= lib["MAX"] and lib["gate"](rule, c1, cap, fixed) is not None,
                            "Prior close failed sizing")
                    require(lib["gate"](rule, o1, cap, fixed) == (units, buy, debit)
                            and debit == units * buy * lib["UP"] + fixed, "Original entry changed")
                    prior = units * (c1-c2)
                    delay = units * (o1-c1)
                    parts = (o0-c1, c0-o0, o1-c0)
                    require(sum(units*x for x in parts) == delay, "Attribution double count")
                    check_marks(lib, row, micro, d, prices, delay)
                    totals[case]["prior"] += prior
                    totals[case]["delay"] += delay
                    checked += 1
            del tape
    require(not by_market and checked == sum(map(len, cases.values())), "Archive coverage")
    return {"checked": checked, "unique": unique,
            "cases": {"|".join(k): {name: lib["money"](v) for name, v in amounts.items()}
                      for k, amounts in totals.items()}}


def analyze(cases):
    lib = library()
    specs = lib["sealed"]("teams/quantity_hold/Rules.json")
    rules = {s: {k: F(v) for k,v in r.items()} for s,r in specs.items()}

    def tapes(feed):
        for symbol, raw in lib["prices"](feed):
            yield symbol, lib["Market"](raw)
            del raw

    return check(cases, lib, rules, tapes)
