"""Matched calendar. Signal source never supplies settlement prices in a crossed account."""
import json
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal as D

from decisions import HERE, EVIDENCE, BASE, OLD, ACTIVE, SOURCES, SHARED, read, digest, require, prior
from calculate import export, stamp, size, offer, valid, liquidate, EPOCH, TICKERS

R20 = EVIDENCE / "round20/calculator"
R16 = EVIDENCE / "round16/calculator"
sys.path.insert(0, str(R20))
import account as earlier
from extend import follow, quote
from reuse import Outcome

MODES = ("daily", "continuation")
FEES = (0, 200)
STARTS = {"full": 168, "restart": 168 + 365 * 24}
END = prior.STOP - prior.SPLIT
LOCKS = {
    HERE / "Frozen.json": "e312662bc31d036623be57e12dd52d216cf1834ee66b45f8c30cac2f546e027d",
    BASE / "transfer/Agreement.json": "65e11b365f36229efd9872e13e23403a69754274f27168f1db558e6e3d1e34ec",
    BASE / "transfer/Receipt.json": "4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315",
    OLD / "transfer/Accounts.csv": "795da712fc9d480432eb69793b22c4ab937593ce3d90c6647dad5afeb213fb22",
    R20 / "Summary.json": "bf3b1fc0232aff3f46f679c2ec06985bf82077a4e0f795a965aeb1f2f1782fd7",
    R20 / "account.py": "74f6291077befe9c97675ca7f9c7efee4474efacf697af843b6d67fbb9492d69",
    R16 / "Receipt.json": "03b91f21d3afca1ad219c10a4694acadebd8c48440217fef98ce46439a6d5a4e",
    R16 / "extend.py": "699ad3891d3aa1db85682debd94c080f7be0bb9a29d0a5f514b942529b2bee22",
}


class CommonTape:
    def __init__(self, source, offset):
        self.source = source
        self.offset = offset

    def __getitem__(self, h):
        return self.source[h+self.offset] if 0 <= h < END else None


def hour(t):
    h, rem = divmod(int(datetime.fromisoformat(t).timestamp()) - EPOCH, 3600)
    require(rem == 0 and stamp(h) == t, "unaligned hour")
    return h


def inputs():
    for path, pin in LOCKS.items():
        require(digest(path) == pin, "changed input " + path.name)
    lock = json.loads((HERE / "Frozen.json").read_bytes())
    require(lock["source_sha256"] == digest(HERE / "decisions.py"), "changed ballot calculator")
    for name, pin in lock["outputs"].items():
        require(digest(HERE / name) == pin, "changed frozen file")
    for name, pin in lock["inputs"].items():
        require(digest(BASE / name) == pin, "changed original reference")
    choices = list(read(HERE / "Choices.csv"))
    require(tuple(x["decision_utc"] for x in choices) == SHARED and stamp(END) == "2026-12-01T00:00Z", "clock")
    for p, file, names in ((R20, "Summary.json", ("Sales.csv",)), (R16, "Receipt.json", ("Renewals.csv",))):
        pins = json.loads((p / file).read_bytes())["outputs"]
        require(all(digest(p / name) == pins[name] for name in names), "changed prior ledger")
    agreement = json.loads((BASE / "transfer/Agreement.json").read_bytes())
    receipt = json.loads((BASE / "transfer/Receipt.json").read_bytes())
    require(agreement["match"] and agreement["own"] == LOCKS[BASE / "transfer/Receipt.json"] and
            digest(BASE / "transfer/Sales.csv") == receipt["files"]["Sales.csv"], "transfer evidence")
    rules, tapes = earlier.r.get_inputs()
    data = {"kucoin": {s: CommonTape(tapes["later"][s], 0) for s in TICKERS},
            "binance": {s: CommonTape(tapes["early"][s], prior.SPLIT) for s in TICKERS}}
    return choices, rules, data


def register(book, key, source, value):
    if key in book:
        require(book[key][1] == value, "prior lot discrepancy")
    else:
        book[key] = source, value


def entry_key(execution, d, symbol, fee, cap):
    return execution, END, d, symbol, fee, cap


def sufficient(d, outcome):
    # A renewal record can only be carried over if every old S+24 room test still holds.
    return d + 25 < END and d + 1 + outcome.duration < END and d + 1 + 24 * (1+outcome.attempts) < END


def cache():
    _, prior_orders, prior_exits = earlier.archives()
    entries, exits = {}, {}
    declined = set()
    def register_old(key, mode, value, order, source):
        d = key[2]
        if d + 25 >= END or d < STARTS["full"]:
            return
        register(entries, key, source, order)
        identity = mode, key, order
        if sufficient(d, value):
            register(exits, identity, source, value)
        else:
            declined.add(identity)
    for (p, _, fee, t, s, cap), (_, order) in prior_orders.items():
        if p == "later" and fee in FEES and t in RANGE:
            d = RANGE[t]
            if d + 25 < END:
                register(entries, entry_key("kucoin", d, s, fee, cap), "kucoin_archive", order)
    for mode, ledger in prior_exits.items():
        for ((p, _, fee, t, s, cap), order), (_, out) in ledger.items():
            if p == "later" and fee in FEES and t in RANGE and out is not None:
                register_old(entry_key("kucoin", RANGE[t], s, fee, cap), mode, out, order, "kucoin_archive")
    for t in read(R20 / "Sales.csv"):
        if t["period"] == "early" or t["decision"] not in RANGE:
            continue
        k = entry_key("kucoin", RANGE[t["decision"]], t["symbol"], int(t["micro"]), D(t["cap"]))
        order = D(t["units"]), D(t["buy"]), D(t["debit"])
        out = Outcome(t["exit"], t["reason"], D(t["sell"]), D(t["credit"]), int(t["extended"]),
                      int(t["attempts"]), int(t["duration"]))
        register_old(k, t["mode"], out, order, "round20")
    for t in read(BASE / "transfer/Sales.csv"):
        fee = int(t["micro"])
        if t["period"] not in ("shared_a", "shared_b") or fee not in FEES:
            continue
        source = "kucoin" if t["period"] == "shared_a" else "binance"
        d = RANGE[t["decision"]]
        cap = min(D(".62"), (D(t["closed"]) - D(t["net"])) / 10)
        k = entry_key(source, d, t["symbol"], fee, cap)
        order = D(t["quantity"]), D(t["buy"]), D(t["debit"])
        out = Outcome(t["exit"], t["reason"], D(t["sale"]), D(t["credit"]), 0, 0, hour(t["exit"])-d-1)
        register_old(k, "daily", out, order, "transfer")
    return entries, exits, declined


RANGE = {t: 168 + 6*i for i, t in enumerate(SHARED)}


def passive(window, execution, fee, data, spec, control):
    tape, rule = data[execution]["SOL"], spec["SOL"]
    start = STARTS[window]
    fixed = D(fee) / 1000000
    require(size(rule, tape[start-1].close, D(8), fixed) is not None, "passive close")
    order = size(rule, tape[start+1].opening, D(8), fixed)
    require(order is not None, "passive opening")
    units, buy, debit = order
    sell = offer(rule, tape[END-1].opening)
    require(valid(rule, units, sell), "passive sale")
    credit = units * sell * D(".999") - fixed
    settled = D(8) - debit + credit
    if window == "full":
        require(settled == control[execution, fee], "passive amount mismatch")
        settled = control[execution, fee]
    return dict(window=window, execution=execution, micro=fee, decision=stamp(start), symbol="SOL",
                entry=stamp(start+1), exit=stamp(END-1), reason="time", units=units, buy=buy, sell=sell,
                debit=debit, credit=credit, net=credit-debit, settled=settled,
                source="transfer" if window == "full" else "restart")


def old_estimates():
    prices = {}
    for t in read(R16 / "Renewals.csv"):
        fee = int(t["micro"])
        if t["period"] == "early" or fee not in FEES or t["decision"] not in RANGE:
            continue
        k = ("kucoin", RANGE[t["decision"]], t["symbol"], fee, D(t["units"]), D(t["debit"]), int(t["day"]))
        require(stamp(k[1] + 24*k[-1] - 1) == t["quote_hour"], "old quote clock")
        register(prices, k, "round16", D(t["estimate"]))
    return prices


def entry(order_key, tape, rule, cash, fixed, entries):
    if order_key in entries:
        return entries[order_key]
    h = order_key[2]
    for label, index, attribute in (("close", h-1, "close"), ("open", h+1, "opening")):
        bar = tape[index]
        raw = getattr(bar, attribute, None)
        if raw is None or not raw.is_finite() or raw <= 0:
            return "new", "missing"
        order = size(rule, raw, cash, fixed)
        if order is None:
            order = label
            break
    register(entries, order_key, "shared", order)
    return "new", order


def sell(identity, tape, rule, cash, fixed, exits, declined):
    if identity in exits:
        source, value = exits[identity]
        return source, value, None
    mode, (_, _, h, s, _, _), order = identity
    attempts = None
    if mode == "daily":
        t = liquidate(tape, rule, h, s, order, fixed, cash, None)
        value = Outcome(stamp(t.exit), t.reason, t.sale, t.credit, 0, 0, t.exit-t.entry) if t else None
    else:
        result = follow(tape, rule, h+1, END, *order, fixed)
        attempts = result["attempts"]
        value = None if result["exit"] is None else Outcome(
            stamp(result["exit"]), result["reason"], result["sell"], result["credit"],
            sum(a["extended"] for a in attempts), len(attempts), result["exit"]-h-1)
    if value is not None:
        register(exits, identity, "shared", value)
    return ("revised_end" if identity in declined else "new"), value, attempts


def audit_attempts(key, identity, order, outcome, attempts, tape, rule, fixed, prices, counts):
    mode, (execution, _, h, s, fee, _), _ = identity
    if mode != "continuation":
        require(outcome.attempts == outcome.extensions == 0, "daily extensions")
        return []
    units, _, debit = order
    hurdle = debit
    rows = []
    for day in range(1, outcome.attempts+1):
        scheduled = h + 1 + 24*day
        pk = execution, h, s, fee, units, debit, day
        if attempts is not None:
            attempt = attempts[day-1]
            estimate = attempt["estimate"]
            register(prices, pk, "shared", estimate)
            counts["quotes_fresh"] += 1
        elif pk in prices:
            source, estimate = prices[pk]
            counts["quotes_" + source] += 1
        else:
            # Older short-form ledgers recorded extension counts but not quotes.
            bar = tape[scheduled - 2]
            price = quote(rule, units, bar.close, fixed) if bar else None
            require(price is not None, "unpriced historical extension")
            estimate = price[1]
            register(prices, pk, "shared", estimate)
            counts["quotes_recovered"] += 1
        room = scheduled + 24 < END
        approved = room and estimate > hurdle
        extended = day <= outcome.extensions
        overridden = approved and not extended
        require((not extended or approved) and (not overridden or
                (outcome.reason == "stop" and outcome.exit == stamp(scheduled-1))), "renewal accounting")
        if attempts is not None:
            require(attempt == dict(scheduled=scheduled, quote_hour=scheduled-2, estimate=estimate, hurdle=hurdle,
                    approved=approved, extended=extended, overridden=overridden, room=room), "new attempt mismatch")
        rows.append(dict(**key, decision=stamp(h), symbol=s, day=day, scheduled=stamp(scheduled),
                         decision_at=stamp(scheduled-1), quote_hour=stamp(scheduled-2), units=units,
                         debit=debit, estimate=estimate, hurdle=hurdle, room=int(room), approved=int(approved),
                         extended=int(extended), overridden=int(overridden)))
        hurdle = estimate
    return rows


def play(key, choices, data, rules, book, prices, counts, failures):
    window, signal, execution, mode, fee = key.values()
    entries, exits, declined = book
    balance = D(8)
    fixed = D(fee) / 1000000
    reviews, sales, renewals = [], [], []
    busy = -1
    stopped = False
    for t in ACTIVE[window]:
        h, s = RANGE[t], choices[t][signal]
        record = dict(**key, decision=t, symbol=s, status="", available="", cap="", units="", debit="",
                      entry_source="")
        reviews.append(record)
        skip = ("blocked" if stopped else "blank" if not s else "busy" if h <= busy else
                "late" if h+25 >= END else "")
        if skip:
            record["status"] = skip
            continue
        tape, rule = data[execution][s], rules[s]
        cap = min(balance/10, D(".62"))
        k = entry_key(execution, h, s, fee, cap)
        source, order = entry(k, tape, rule, balance, fixed, entries)
        counts["entry_" + source] += 1
        record.update(available=balance, cap=cap, entry_source=source)
        if isinstance(order, str):
            require(order in ("close", "open", "missing"), "invalid entry result")
            record["status"] = order
            if order == "missing":
                stopped = True
                failures.append(dict(**key, decision=t, symbol=s, stage="entry", debit="0"))
            continue
        units, buy, debit = order
        require(units * buy >= D(".42") and debit == units * buy * D("1.001") + fixed and
                debit <= cap < debit + rule["step"] * buy * D("1.001"), "lot mismatch")
        identity = mode, k, order
        source, result, attempts = sell(identity, tape, rule, balance, fixed, exits, declined)
        counts[mode + "_" + source] += 1
        record.update(units=units, debit=debit, status="bought")
        if result is None:
            stopped = True
            record["status"] = "unresolved"
            failures.append(dict(**key, decision=t, symbol=s, stage="sale_or_renewal", debit=str(debit)))
            continue
        busy = h + 1 + result.duration
        require(h < busy < END and stamp(busy) == result.exit, "bad exit calendar")
        deadline = (1+result.extensions)*24
        require((result.reason == "time" and result.duration == deadline) or
                (result.reason == "stop" and deadline-24 <= result.duration < deadline), "bad exit reason")
        renewals.extend(audit_attempts(key, identity, order, result, attempts, tape, rule, fixed, prices, counts))
        net = result.credit - debit
        balance += net
        fees = units * (buy + result.sell) * D(".001") + 2*fixed
        require(net == units * (result.sell - buy) - fees, "fees mismatch")
        sales.append(dict(**key, decision=t, symbol=s, entry=stamp(h+1), exit=result.exit, reason=result.reason,
                          units=units, buy=buy, sell=result.sell, debit=debit, credit=result.credit, net=net,
                          settled=balance, extended=result.extensions, attempts=result.attempts, cap=cap,
                          duration=result.duration, fees=fees, exit_source=source))
    return reviews, sales, renewals


def summarize(key, reviews, sales, renewals, retained):
    counts = Counter(x["status"] for x in reviews)
    complete = counts["missing"] + counts["unresolved"] == 0
    require(len(reviews) == len(ACTIVE[key["window"]]) and counts["bought"] == len(sales), "review count")
    require(len(renewals) == sum(t["attempts"] for t in sales), "renewal count")
    require(sum(t["extended"] for t in sales) == sum(t["extended"] for t in renewals), "extension count")
    total = peak = D(8)
    drawdown = best = D(0)
    assets = Counter()
    prev = ""
    for t in sales:
        require(prev < t["decision"] and t["decision"] < t["entry"] <= t["exit"] < stamp(END), "holding overlap")
        prev = t["exit"]
        total += t["net"]
        require(total == t["settled"], "cash discrepancy")
        assets[t["symbol"]] += t["net"]
        peak = max(total, peak)
        drawdown = max(drawdown, peak-total)
        best = max(best, t["net"])
    asset = max((s for s in sorted(assets) if assets[s] > 0), key=assets.get, default="")
    return dict(**key, sales=len(sales), cash=total if complete else None, no_best=total-best if complete else None,
                no_asset=total-assets[asset] if complete else None, drawdown=drawdown,
                positive=sum(x["net"] > 0 for x in sales), stops=sum(x["reason"] == "stop" for x in sales),
                passive=retained, missing=counts["missing"], unresolved=counts["unresolved"],
                outstanding_debit=sum(x["debit"] for x in reviews if x["status"] == "unresolved"),
                attempts=len(renewals), extensions=sum(x["extended"] for x in sales),
                overridden=sum(x["overridden"] for x in renewals), peak=peak, best_asset=asset,
                asset_net=assets[asset], best_sale=best, reviews=len(reviews), nominations=len(reviews)-counts["blank"],
                blank=counts["blank"], busy=counts["busy"], late=counts["late"], failed_close=counts["close"],
                failed_open=counts["open"], blocked=counts["blocked"], total_fees=sum(x["fees"] for x in sales))


def checks(rows):
    daily = {(x["window"], x["signal"], x["execution"], x["micro"]): x["cash"]
             for x in rows if x["mode"] == "daily"}
    for x in rows:
        is_cont = x["mode"] == "continuation"
        original = daily[x["window"], x["signal"], x["execution"], x["micro"]]
        ok = original is not None and x["cash"] is not None
        x.update(daily=original, longer_minus_daily=x["cash"]-original if is_cont and ok else None,
                 matched=int(x["signal"] == x["execution"]))
        tests = {}
        if ok:
            tests.update(cash=x["cash"] > 8, passive=x["cash"] > x["passive"])
            if is_cont:
                tests["daily"] = x["cash"] > original
            if x["window"] == "full":
                tests.update(sales=x["sales"] >= 100, no_best=x["no_best"] > 8, no_asset=x["no_asset"] > 8)
        x["failed_checks"] = "|".join(k for k, passed in tests.items() if not passed) if ok else "incomplete"
    return all(not x["failed_checks"] for x in rows if x["mode"] == "continuation" and x["matched"])


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    raw, rules, data = inputs()
    choices = {t["decision_utc"]: t for t in raw}
    book = cache()
    prices = old_estimates()
    counters = Counter()
    old = {("kucoin" if x["period"] == "shared_a" else "binance", int(x["micro"])): D(x["passive"])
           for x in read(OLD / "transfer/Accounts.csv") if x["period"] in ("shared_a", "shared_b")
           and x["rule"] == "original" and int(x["micro"]) in FEES}
    require(len(old) == 4, "passive archive")
    retained = {(w, e, f): passive(w, e, f, data, rules, old) for w in ACTIVE for e in SOURCES for f in FEES}
    reviews, sales, renewals, rows, failures = [], [], [], [], []
    for w in ACTIVE:
        for signal in SOURCES:
            for execution in SOURCES:
                for mode in MODES:
                    for fee in FEES:
                        key = dict(window=w, signal=signal, execution=execution, mode=mode, micro=fee)
                        trace, ledger, detail = play(key, choices, data, rules, book, prices, counters, failures)
                        rows.append(summarize(key, trace, ledger, detail, retained[w, execution, fee]["settled"]))
                        reviews.extend(trace)
                        sales.extend(ledger)
                        renewals.extend(detail)
    require(len(rows) == 32 and len(reviews) == 38976, "calendar coverage")
    passed = checks(rows)
    tables = {"Accounts.csv": rows, "Sales.csv": sales, "Reviews.csv": reviews,
              "Renewals.csv": renewals, "Passive.csv": list(retained.values())}
    for name, table in tables.items():
        export(HERE / name, table)
    receipt = dict(rows={name: len(table) for name, table in tables.items()}, usage=dict(counters),
                   excluded_archive_exits=len(book[2]), failures=failures, missing=sum(x["missing"] for x in rows),
                   unresolved=sum(x["unresolved"] for x in rows), consistent_advantage=passed,
                   source_sha256=digest(HERE / "accounts.py"),
                   inputs={f.relative_to(BASE).as_posix(): pin for f, pin in LOCKS.items()},
                   outputs={name: digest(HERE / name) for name in tables})
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))
    print("Receipt.json", digest(HERE / "Receipt.json"))
    require(not failures, "missing or unresolved, affected results withheld")


if __name__ == "__main__":
    main()
