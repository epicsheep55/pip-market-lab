"""Read one archived feed and symbol at a time, only during the supplied-table check."""
from collections import defaultdict
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from runpy import run_path

LIBRARY = Path(__file__).resolve().parents[3] / "ideas" / "round25" / "critic" / "check.py"
PIN = "32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892"
HOURS = (1, 4, 12, 24)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def library():
    require(__debug__, "Run with assertions")
    require(sha256(LIBRARY.read_bytes()).hexdigest() == PIN, "Archive library changed")
    return run_path(str(LIBRARY))


def same_mark(observed, expected, location):
    for field in ("exit", "reason", "sell", "credit", "net", "gross"):
        actual = observed[field] if field in ("exit", "reason") else F(observed[field])
        require(actual == expected[field], (location, field))


def check_cases(cases, archive, rules, tapes):
    # This first pass validates the original schedule. Only the recorded
    # settlement enters its balance, never an intermediate mark.
    tasks = defaultdict(lambda: defaultdict(list))
    for (window, feed, micro), rows in cases.items():
        require(window in archive["START"] and feed in archive["FEEDS"] and micro in ("0", "200"),
                "Unexpected case")
        balance = F(8)
        busy = -1
        for row in sorted(rows, key=lambda x: x["decision"]):
            require((row["window"], row["signal"], row["execution"], row["mode"], row["micro"]) ==
                    (window, feed, feed, "daily", micro), "Unexpected recorded sale")
            symbol = row["symbol"]
            require(symbol in rules and set(row["marks"]) == set(HOURS), "Incomplete marks")
            d = archive["hour"](row["decision"])
            require(archive["START"][window] <= d and d % 6 == 0 and d+25 < archive["END"]
                    and d > busy and archive["iso"](d) == row["decision"]
                    and archive["iso"](d+1) == row["entry"], "Decision timing")
            busy = archive["hour"](row["exit"])
            require(d+1 <= busy <= d+25, "Original exit horizon")
            q, buy, debit, cap = (F(row[k]) for k in ("units", "buy", "debit", "cap"))
            require(cap == min(archive["MAX"], balance/10) and 0 < debit <= cap, "Original budget")
            balance += F(row["credit"]) - debit
            require(balance == F(row["settled"]), "Original settlement")
            # The same priced purchase in the overlapping restart is checked
            # again against its own supplied fields, without repricing it.
            key = (micro, d, q, buy, debit, cap)
            tasks[feed, symbol][key].append(row)

    checked = unique = 0
    for feed in sorted({key[0] for key in tasks}):
        for symbol, tape in tapes(feed):
            group = tasks.pop((feed, symbol), {})
            rule = rules[symbol]
            for key, duplicates in group.items():
                micro, d, q, buy, debit, cap = key
                fixed = F(int(micro), 1_000_000)
                prior = archive["quote"](tape, d-1)[3]
                opening = archive["quote"](tape, d+1)[0]
                require(archive["gate"](rule, prior, cap, fixed) is not None, "Prior lot failure")
                order = archive["gate"](rule, opening, cap, fixed)
                require(order == (q, buy, debit), "Original lot or debit mismatch")
                for h in HOURS:
                    expected, _ = archive["liquidate"](rule, tape, d+1, d+1+h, order, fixed)
                    unique += 1
                    for row in duplicates:
                        where = (row["window"], feed, micro, symbol, d, h)
                        same_mark(row["marks"][h], expected, where)
                        if h == 24:
                            same_mark(row, expected, where)
                        checked += 1
            del tape
    require(not tasks and checked == len(HOURS) * sum(map(len, cases.values())), "Missing price series")
    return {"checked": checked, "unique": unique}


def analyze(cases):
    archive = library()
    specs = archive["sealed"]("teams/quantity_hold/Rules.json")
    rules = {s: {k: F(value) for k, value in fields.items()} for s, fields in specs.items()}

    def tapes(feed):
        for symbol, raw in archive["prices"](feed):
            yield symbol, archive["Market"](raw)
            del raw

    return check_cases(cases, archive, rules, tapes)
