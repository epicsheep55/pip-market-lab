"""PIP-468. Perturb data availability after preflight, keeping all terms fixed."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[4]
ENGINE = "relay128/ideas/retest/primary.py"
ARCHIVE = "progress50/ideas/round59/recovery/Hours.csv"
DELTA = "progress50/robustness/round61/extension/Delta.csv"
IDEAS = "live33/ideas/"
USES, SALES = IDEAS + "Uses.csv", IDEAS + "Sales.csv"
RULES = "teams/quantity_hold/Rules.json"
PINS = {
    ENGINE: "6558f6aaa125f8687b1e0f1004196800539ec3b18b3649280e2887bae44a95b8",
    ARCHIVE: "b3bbd9bd15aaee94d78063784a79958e4702e1e2efed506874f421a28e6b4234",
    DELTA: "b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171",
    USES: "1c42ec4c15b377aba137272331f8eeb6f7de096e7cf709cdd5227f4e922908de",
    SALES: "8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9",
    RULES: "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e",
    IDEAS + "Freeze.md": "5e3e9ff4d4101f399a9dff42fe4b3e207af060de2f8c2d4e3bf186177a78deb8",
    IDEAS + "inputs.py": "1b9a8949b51e49e61c96799155889ab49d8ecda1f4123aa45c99986f2d08d355",
    IDEAS + "cross.py": "948f9a56a7c885451d90cd4985f04c5f2ba9b4d168c86e60756cf7bf48595d6c",
}
HOUR = 3600


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


def load(path):
    raw = (ROOT / path).read_bytes()
    require(sha256(raw).hexdigest() == PINS[path], path)
    return raw


def read(path):
    return csv.DictReader(StringIO(load(path).decode("ascii")))


def identity(row):
    return tuple(row[k] for k in ("window", "signal", "execution", "micro", "decision",
                                  "symbol", "cap", "hours"))


def inventory(engine, cases):
    grid = defaultdict(set)
    for row in cases:
        d, h = engine["epoch"](row["decision"]), int(row["hours"])
        times = grid[row["execution"], row["symbol"]]
        times.add(d - HOUR)
        times.update(range(d + HOUR, d + (h + 2) * HOUR, HOUR))
    rows = [r for src in (ARCHIVE, DELTA) for r in read(src)
            if engine["epoch"](r["hour"]) in grid.get((r["feed"], r["symbol"]), ())]
    require(len(rows) == 7340, "cross_new calendar")
    return engine["market"](rows, grid)


def without(hours, stamp, field):
    reduced = hours.copy()
    reduced[stamp] = hours[stamp].copy()
    del reduced[stamp][field]
    return reduced


def baseline(engine, row, sale, original, rules):
    symbol = row["symbol"]
    d = engine["epoch"](row["decision"])
    micro, hold, cap = int(row["micro"]), int(row["hours"]), D(row["cap"])
    rule = rules[symbol]
    def evaluate(source):
        return engine["evaluate"](d, cap, rule, source, micro, hold)
    status, trade = evaluate(original)
    require(status == row["status"] and bool(trade) == bool(sale), "sealed status")
    if trade:
        require(set(trade) == set(engine["SOLD"]), "transaction fields")
        for name, value in trade.items():
            expected = D(sale[name]) if isinstance(value, D) else sale[name]
            require(value == expected, "sealed sale " + name)
    return (status, trade), evaluate


def challenge(engine, rules, book, row, sale, counts, misses):
    feed, symbol = row["execution"], row["symbol"]
    d = engine["epoch"](row["decision"])
    micro, hold, cap = int(row["micro"]), int(row["hours"]), D(row["cap"])
    prior, entry, expiry = d - HOUR, d + HOUR, d + (hold + 1) * HOUR
    source = book[feed, symbol]
    reference, evaluate = baseline(engine, row, sale, source, rules)
    status, trade = reference
    state = sale["reason"] if trade else status
    counts[state] += 1
    earlier = engine["fit"](cap, source[prior]["close"], rules[symbol], micro)
    require((earlier is None) == (state == "close"), "prior decision")
    # Build availability solely from the published end state, separately per
    # appointment. Do not use the engine's observed reads to choose fields.
    thin = {prior: {"close": source[prior]["close"]}}
    tests = [("prior", prior, "close", D(0))]
    if state != "close":
        thin[entry] = {"open": source[entry]["open"]}
        actual = engine["fit"](cap, source[entry]["open"], rules[symbol], micro)
        require((actual is None) == (state == "open"), "opening decision")
        tests.append(("entry_open", entry, "open", D(0)))
    if trade:
        stop = state == "stop"
        require(state in ("stop", "time"), "unexpected close type")
        exit_t = engine["epoch"](sale["exit"])
        require(entry < exit_t <= expiry and stop == (exit_t < expiry), "observed exit boundary")
        debit = D(sale["debit"])
        for t in range(entry, exit_t, HOUR):
            thin.setdefault(t, {}).update(low=source[t]["low"], close=source[t]["close"])
        thin[exit_t] = {"open": source[exit_t]["open"]}
        if stop:
            thin[exit_t]["low"] = source[exit_t]["low"]
            tests.append(("stop_low", exit_t, "low", debit))
            counts["post_stop_hours_removed"] += (expiry - exit_t) // HOUR
        tests.extend([("entry_low", entry, "low", debit),
                      ("entry_close", entry, "close", debit),
                      ("last_surviving_close", exit_t - HOUR, "close", debit),
                      ("last_surviving_low", exit_t - HOUR, "low", debit),
                      (state + "_open", exit_t, "open", debit)])
        # A prior close only admits the request. Opening size and debit must
        # be recomputed even when the same lot size happens to fit.
        require(earlier and actual and all(actual[k] == trade[k] for k in actual), "opening sizing")
        counts["changed_units"] += int(earlier["units"] != actual["units"])
        counts["changed_debit"] += int(earlier["debit"] != actual["debit"])
    require(evaluate(thin) == reference, "inaccessible field affected evaluation")
    counts["projected"] += 1

    # Missing fields are tested after preflight with a clean cache. An isolated
    # single-appointment account has the same 62-cent cap as every saved request.
    require(cap == engine["CAP"] == D("0.62"), "fixture cap")
    for name, hour, field, outstanding in tests:
        shortened = without(thin, hour, field)
        prices = engine["Prices"]({(feed, symbol): shortened}, rules)
        info = (row["window"], feed, micro)
        summary, sales, events, issue = engine["account"](
            d, engine["epoch"]("2026-12-01T00:00Z"), info,
            {d: (symbol, hold)}, ("", ""), prices)
        expected = "unresolved" if outstanding else "missing"
        require(not sales and len(events) == 1 and events[0]["status"] == expected and
                events[0]["used"] == "withheld" and issue["debit"] == outstanding and
                issue["cause"] == engine["stamp"](hour) + " missing " + field, name)
        require(summary["cash"] == "" and summary["outstanding_debit"] == outstanding and
                summary["remaining_cash"] == D(8) - outstanding and summary["missing"] == 1 and
                summary["unresolved"] == int(outstanding > 0), "unresolved debit")
        misses[name] += 1
        counts[expected + "_withheld"] += 1

    # The archive preflight is intentionally stronger. Demonstrate this with
    # an actual expiry label whose low and close are unused by a time exit.
    if state == "time" and not counts["preflight_blocks"]:
        item = dict(feed=feed, symbol=symbol, hour=engine["stamp"](expiry), **source[expiry])
        for key in ("low", "close"):
            changed = item.copy()
            del changed[key]
            try:
                engine["market"]([changed], {(feed, symbol): {expiry}})
            except engine["Unpriced"] as exc:
                require(str(exc) == "absent " + key, "ingestion error")
                counts["preflight_blocks"] += 1
            else:
                raise AssertionError("unexpectedly admitted incomplete archive")


def check():
    with localcontext():
        for path in (ENGINE, IDEAS + "Freeze.md", IDEAS + "inputs.py", IDEAS + "cross.py"):
            load(path)
        engine = runpy.run_path(str(ROOT / ENGINE))
        rules = json.loads(load(RULES))
        cases = [row for row in read(USES) if row["origin"] == "cross_new"]
        require(len(cases) == len(set(map(identity, cases))) == 372, "new appointments")
        sales = {}
        for row in read(SALES):
            k = identity(row)
            require(k not in sales, "duplicate frozen sale")
            sales[k] = row
        book = inventory(engine, cases)
        counts, misses = Counter(), Counter()
        for row in cases:
            challenge(engine, rules, book, row, sales.get(identity(row)), counts, misses)
        require([counts[k] for k in ("close", "open", "time", "stop", "projected")] ==
                [206, 2, 154, 10, 372], "baseline distribution")
        require(counts["missing_withheld"] == 538 and counts["unresolved_withheld"] == 830
                and counts["preflight_blocks"] == 2, "removal controls")
        require(counts["post_stop_hours_removed"] == 152 and counts["changed_units"] == 64
                and counts["changed_debit"] == 164, "projection and sizing")
        require(misses == Counter(prior=372, entry_open=166, entry_low=164, entry_close=164,
                                  last_surviving_close=164, last_surviving_low=164,
                                  stop_low=10, stop_open=10, time_open=154), "omission roles")
        return {"sealed_inputs": PINS.copy(), "cases": dict(counts), "omissions": dict(misses),
                "scope": "Frozen appointments in isolation, cold cache, archived terms only",
                "limits": [
                    "Archive ingestion requires complete OLC before evaluation.",
                    "No entry-hour stop in these appointments. No claim for that branch.",
                    "Only availability was perturbed. No alternate prices or returns were scored.",
                    "Single-appointment debit tests preserve the cap and omit preceding account history.",
                    "Eager simulation computes an exit on admission. These tests establish no streaming availability."
                ], "fresh_sales": 0}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
