"""PIP-468. Perturb the unseen suffix in memory. Never report alternate returns."""
from collections import Counter
from decimal import Decimal as D, localcontext
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import FunctionType


FIRST = Path(__file__).with_name("check.py")
if sha256(FIRST.read_bytes()).hexdigest() != "c775788140f96eb0df124fc141a907bcaea99cb38ad2e1ffdcaffacf1e361174":
    raise ValueError("first challenge changed")
b = runpy.run_path(str(FIRST))
require = b["require"]
H = 3600


def replay(engine, d, cap, rule, price_map, fee, hold):
    """Copy only the function namespace. Original sizing and exit logic remain intact."""
    fits = []
    def fit(*args):
        result = engine["fit"](*args)
        fits.append((args[0], args[1], args[3], result.copy() if result else None))
        return result

    def read(mapping, t, name):
        if not fits:
            require((t, name) == (d - H, "close"), "future price before prior sizing")
        elif len(fits) == 1:
            require(fits[0][-1] is not None and (t, name) == (d + H, "open"),
                    "future price before opening fit")
        else:
            require(len(fits) == 2 and fits[1][-1] is not None and t >= d + H,
                    "read after refusal or return to an earlier hour")
        return engine["price"](mapping, t, name)

    original = engine["evaluate"]
    namespace = dict(original.__globals__, fit=fit, price=read)
    evaluate = FunctionType(original.__code__, namespace, "isolated_evaluate")
    status, sold = evaluate(d, cap, rule, price_map, fee, hold)
    require(len(fits) == (1 if status == "close" else 2), "sizing calls")
    if status == "ok":
        require(sold and fits[1][-1] == {k: sold[k] for k in ("units", "buy", "debit")},
                "later price revised the recorded entry")
    else:
        require(status in ("open", "close") and not sold and fits[-1][-1] is None,
                "refusal should have no sale")
    return status, sold, fits


def compare(original, changed):
    require(original[0] == changed[0] and original[2] == changed[2], "sizing changed")
    if original[0] == "ok":
        for field in ("entry", "units", "buy", "debit"):
            require(original[1][field] == changed[1][field], field)
    else:
        require(original == changed, "refusal changed")


def probe(engine, rules, frozen, row, tally):
    feed, coin = row["execution"], row["symbol"]
    d, hold = engine["epoch"](row["decision"]), int(row["hours"])
    entry, expiry = d + H, d + (hold + 1) * H
    def evaluate(book):
        return replay(engine, d, D(row["cap"]), rules[coin], book, int(row["micro"]), hold)

    archive = frozen[feed, coin]
    future = list(range(entry + H, expiry + H, H))
    original = {t: archive[t] for t in [d - H, entry, *future]}
    base = evaluate(original)
    require(base[0] == row["status"], "frozen refusal changed")
    role = base[1]["reason"] if base[1] else base[0]
    tally[role] += 1
    # Reverse complete bars AFTER the entry hour, using exactly the same
    # observations, same feed and symbol, within the appointed horizon.
    reversed_book = original.copy()
    for t, u in zip(future, reversed(future), strict=True):
        reversed_book[t] = original[u]
    require(original != reversed_book, "empty perturbation")
    suffix = evaluate(reversed_book)
    compare(base, suffix)
    if base[1]:
        revised = suffix[1]
        tally["reversed_changed_exit_time"] += int(revised["exit"] != base[1]["exit"])
        tally["reversed_changed_reason"] += int(revised["reason"] != role)
        tally["reversed_changed_sale"] += int(revised != base[1])
        if role == "stop":
            tally["original_stops_with_changed_exit"] += int(revised["exit"] != base[1]["exit"])
            tally["original_stops_with_changed_fill"] += int(revised["sell"] != base[1]["sell"])
    # End at the expiry open. Neither projection includes then-unavailable
    # low or close. Substitute only another post-entry opening from this horizon.
    terminal = dict(original)
    terminal[expiry] = {"open": original[expiry]["open"]}
    require(evaluate(terminal) == base, "expiry projection changed a sealed outcome")
    replacement = next(original[t]["open"] for t in reversed(future[:-1])
                       if original[t]["open"] != original[expiry]["open"])
    terminal[expiry] = {"open": replacement}
    alternative = evaluate(terminal)
    compare(base, alternative)
    if role == "time":
        require(alternative[1]["exit"] == base[1]["exit"] and
                alternative[1]["reason"] == "time", "expiry changed the branch")
        require(alternative[1]["gross"] != base[1]["gross"], "opening not used")
        tally["terminal_changed_gross"] += 1
        tally["terminal_changed_credit"] += int(base[1]["credit"] != alternative[1]["credit"])
    else:
        require(base == alternative, "expiry affected a stop or refusal")
        tally["terminal_ignored"] += 1
    tally["identical_admission"] += 1


def check():
    with localcontext():
        b["load"](b["ENGINE"])
        engine = runpy.run_path(str(b["ROOT"] / b["ENGINE"]))
        rules = json.loads(b["load"](b["RULES"]))
        cases = [r for r in b["read"](b["USES"]) if r["origin"] == "cross_new"]
        require(len(cases) == len(set(map(b["identity"], cases))) == 372, "scope")
        inventory = b["inventory"](engine, cases)
        tally = Counter()
        for row in cases:
            probe(engine, rules, inventory, row, tally)
        require([tally[x] for x in ("close", "open", "stop", "time", "identical_admission",
                "terminal_changed_gross", "terminal_ignored")] == [206, 2, 10, 154, 372, 154, 218],
                "control counts")
        require([tally[x] for x in ("reversed_changed_sale", "reversed_changed_exit_time",
                "reversed_changed_reason", "original_stops_with_changed_exit",
                "original_stops_with_changed_fill", "terminal_changed_credit")] ==
                [164, 10, 0, 10, 6, 154], "suffix response changed")
        return dict(verified=dict(tally), fresh_sales=0, evidence="controlled sensitivity only",
                    limits=["No live data or new observations. Alternate ordering is synthetic.",
                            "Prior and entry hours were held fixed. Entry-hour stops were absent.",
                            "Isolated uncached appointments only. No path, profit or strategy inference."])


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
