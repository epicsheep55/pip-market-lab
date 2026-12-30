"""Apply the sealed affordability vote at each free review. No outcome guides a vote."""
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from choose import HERE, BASE, EVIDENCE, FEES, MODES, ballots, choose, plurality, previous, require, digest, r

R16 = EVIDENCE / "round16/calculator"
R17 = EVIDENCE / "round17/calculator"
sys.path.insert(0, str(R17))
import reuse as prior
import continuation
from calculate import liquidate, size, export

CAP = D(".62")
LOCKS = {
    HERE / "Frozen.json": "730a49a169a76e8ef3430330b3774deefc4954b5048a39de673d3974eb82af69",
    R17 / "Receipt.json": "313c254c1de03fd74106d862e33802ad50d52ea7a81cf52b8bef86635ac078d9",
    R17 / "reuse.py": "cbe2d78234d618e686b0e645bdd97384bc1ef92e49f5c63ba39d6219ee13e087",
    R16 / "Receipt.json": "03b91f21d3afca1ad219c10a4694acadebd8c48440217fef98ce46439a6d5a4e",
    R16 / "extend.py": "699ad3891d3aa1db85682debd94c080f7be0bb9a29d0a5f514b942529b2bee22",
    R16 / "continuation.py": "43c1232cc8b48a54f68ec0213a545035705dfcfa1cddae7b0cb6d4ca23978b8b",
}


def review_gate(votes, closes, rules, balance, fixed, openings, *, sealed=None, cached=None):
    """Select before reading one opening. An opening failure never advances to another voter."""
    detail = sealed if sealed is not None and balance / 10 >= CAP else choose(votes, closes, rules, balance, fixed)
    symbol = detail["symbol"]
    if not symbol:
        return detail, "blank", None
    if cached is not None:
        stored = cached(symbol)
        if stored is not None:
            require(stored != "close", "archived affordability mismatch")
            return (detail, "bought", stored) if isinstance(stored, tuple) else (detail, stored, None)
    try:
        raw = openings(symbol) if callable(openings) else openings[symbol]
    except (KeyError, IndexError):
        raw = None
    if raw is None or not raw.is_finite() or raw <= 0:
        return detail, "missing", None
    order = size(rules[symbol], raw, balance, fixed)
    return detail, "bought" if order else "open", order


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream, strict=True)


def frozen():
    for file, pin in LOCKS.items():
        require(digest(file) == pin, "changed prior input " + file.name)
    lock = json.loads((HERE / "Frozen.json").read_bytes())
    require(lock["source_sha256"] == digest(HERE / "choose.py") and not lock["exact_catalog_matches"],
            "unverified proposal")
    for file, sha in lock["outputs"].items():
        require(digest(HERE / file) == sha, "changed frozen decision file")
    bank, names = {}, {}
    for x in read(HERE / "Choices.csv"):
        slot = x["decision_utc"]
        sym = x["symbol"]
        # Share identical nominations across fee runs while retaining the fee-specific vote counts.
        key = slot, int(x["micro"])
        if all(p["identical"] for p in lock["cross_charge"]):
            require(names.setdefault(slot, sym) == sym, "differing cross-charge choices")
            sym = names[slot]
        bank[key] = dict(symbol=sym, removed=tuple(filter(None, x["removed"].split("|"))),
                         remaining_votes=int(x["remaining_votes"]), winner_votes=int(x["winner_votes"]))
    require(len(bank) == 7168, "incomplete choices")
    return bank


def duration(t):
    return int((datetime.fromisoformat(t["exit"]) - datetime.fromisoformat(t["entry"])).total_seconds() // 3600)


def archives():
    # All control amounts are read from signed results. No historical account is rerun.
    _, daily, old_days, archived = continuation.locked()
    for folder in (R16, R17):
        manifest = json.loads((folder / "Receipt.json").read_bytes())
        for name in ("Accounts.csv", "Sales.csv"):
            require(digest(folder / name) == manifest["outputs"][name], "changed verified ledger")
    controls = {}
    controls.update({(p, "daily", f): (row, {key: tx.net for key, tx in old_days[p, f].items()})
                     for (p, f), row in daily.items() if f in FEES})
    continuing = defaultdict(dict)
    for row in read(R16 / "Sales.csv"):
        charge = int(row["micro"])
        if charge in FEES:
            continuing[row["period"], charge][row["decision"], row["symbol"]] = D(row["net"])
    for row in read(R16 / "Accounts.csv"):
        p, f = row["period"], int(row["micro"])
        if f in FEES:
            controls[p, "continuation", f] = row, continuing[p, f]
    require(len(controls) == 12, "missing baseline")
    for row, tx in controls.values():
        require(len(tx) == int(row["sales"]) and 8 + sum(tx.values()) == D(row["cash"]), "control mismatch")
    _, _, entries, extended = prior.history()
    daily_sales = {}
    for (venue, fee, instant, sym), (_, t) in archived.items():
        if fee not in FEES:
            continue
        k = prior.entry_key(venue, fee, instant, sym, CAP)
        if isinstance(t, str):
            prior.put(entries, k, "prior_day", t)
            continue
        order = t.units, t.buy, t.debit
        prior.put(entries, k, "prior_day", order)
        value = prior.Outcome(t.exit, t.reason, t.sell, t.credit, 0, 0, duration(t._asdict()))
        prior.put(daily_sales, (k, order), "prior_day", value)
    # Include previously observed matching restart positions and the later unavailable-asset cases.
    for source, label in ((R16, "round16"), (R17, "round17")):
        for t in read(source / "Sales.csv"):
            p, fee, cap = continuation.venue(t["period"]), int(t["micro"]), D(t["cap"])
            if fee not in FEES:
                continue
            k = prior.entry_key(p, fee, t["decision"], t["symbol"], cap)
            order = D(t["units"]), D(t["buy"]), D(t["debit"])
            prior.put(entries, k, label, order)
            outcome = prior.Outcome(t["exit"], t["reason"], D(t["sell"]), D(t["credit"]),
                                    int(t["extended"]), int(t["attempts"]), int(t["duration"]))
            prior.put(extended, (k, order), label, outcome)
            if source == R16:
                length = int((datetime.fromisoformat(t["day_exit"]) - datetime.fromisoformat(t["entry"])).total_seconds() // 3600)
                daily_exit = prior.Outcome(t["day_exit"], t["day_reason"], D(t["day_sell"]), D(t["day_credit"]),
                                           0, 0, length)
                prior.put(daily_sales, (k, order), "round16_day", daily_exit)
    return controls, entries, {"daily": daily_sales, "continuation": extended}


def exit_trade(mode, key, order, book, tape, rule, p, h, fixed):
    if (key, order) in book:
        return book[key, order]
    if mode == "daily":
        t = liquidate(tape, rule, h, key[4], order, fixed, D(8), None)
        fill = prior.Outcome(r.stamp(p, t.exit), t.reason, t.sale, t.credit, 0, 0, t.exit-t.entry) if t else None
    else:
        fill = prior.new_exit(tape, rule, p, h, order, fixed)
    prior.put(book, (key, order), "shared", fill)
    return "new", fill


def play(p, mode, fee, frozen_bank, votes, tapes, rules, entries, book, counts, unavailable):
    start, end = r.PERIODS[p]
    fixed = D(fee) / 1000000
    balance = D(8)
    busy_through = -1
    blocked = False
    reviews, sales = [], []
    for h in range(start, end, 6):
        d = r.stamp(p, h)
        selected = frozen_bank[d, fee]
        raw = votes[d]
        original = plurality(raw)
        review = dict(period=p, mode=mode, micro=fee, decision=d, original=original, symbol=selected["symbol"],
                      status="", available="", cap="", removed="|".join(selected["removed"]),
                      remaining_votes=selected["remaining_votes"], winner_votes=selected["winner_votes"],
                      units="", debit="")
        reviews.append(review)
        if blocked:
            review["status"] = "blocked"
            continue
        if h <= busy_through:
            review["status"] = "busy"
            continue
        if h + 25 >= end:
            review["status"] = "late"
            continue
        cap = min(CAP, balance / 10)
        review.update(available=balance, cap=cap)
        def cachekey(s):
            return prior.entry_key(continuation.venue(p), fee, d, s, cap)
        def saved(s):
            entry = entries.get(cachekey(s))
            if entry is not None:
                counts["entry_" + entry[0]] += 1
                return entry[1]
            return None
        def opening(s):
            counts["entry_new"] += 1
            bar = tapes[s][h+1]
            return bar.opening if bar else None
        closes = previous(tapes, h) if cap < CAP else {}
        detail, status, order = review_gate(raw, closes, rules, balance, fixed, opening, sealed=selected, cached=saved)
        sym = detail["symbol"]
        review.update(status=status, symbol=sym, removed="|".join(detail["removed"]),
                      remaining_votes=detail["remaining_votes"], winner_votes=detail["winner_votes"])
        if status == "blank":
            continue
        key = cachekey(sym)
        prior.put(entries, key, "shared", order if status == "bought" else status)
        if status == "open":
            continue
        if status == "missing":
            blocked = True
            unavailable.append(dict(period=p, mode=mode, micro=fee, decision=d, symbol=sym, stage=status, debit="0"))
            continue
        require(status == "bought" and order is not None, "unexpected gate status")
        units, buy, debit = order
        review.update(units=units, debit=debit)
        require(units * buy >= D(".42") and debit == units * buy * D("1.001") + fixed
                and debit <= cap < debit + rules[sym]["step"] * buy * D("1.001"), "opening order mismatch")
        source, sale = exit_trade(mode, key, order, book, tapes[sym], rules[sym], p, h, fixed)
        counts[mode + "_" + source] += 1
        if sale is None:
            blocked = True
            review["status"] = "unresolved"
            unavailable.append(dict(period=p, mode=mode, micro=fee, decision=d, symbol=sym, stage="sale",
                                    units=str(units), debit=str(debit)))
            continue
        busy_through = h + 1 + sale.duration
        require(busy_through < end and r.stamp(p, busy_through) == sale.exit, "exit calendar")
        delta = sale.credit - debit
        balance += delta
        charges = units * (buy + sale.sell) * D(".001") + 2 * fixed
        require(delta == units * (sale.sell - buy) - charges, "wrong fees")
        sales.append(dict(period=p, mode=mode, micro=fee, decision=d, symbol=sym, entry=r.stamp(p, h+1),
                          exit=sale.exit, reason=sale.reason, units=units, buy=buy, sell=sale.sell, debit=debit,
                          credit=sale.credit, net=delta, settled=balance, extended=sale.extensions,
                          attempts=sale.attempts, cap=cap, duration=sale.duration, fees=charges, exit_source=source))
    return reviews, sales


def account(k, controls, reviews, records):
    p, mode, fee = k
    baseline, prior_net = controls[k]
    control, passive = D(baseline["cash"]), D(baseline["passive"])
    counts = Counter(t["status"] for t in reviews)
    require(counts["bought"] == len(records), "entry count mismatch")
    complete = not counts["missing"] and not counts["unresolved"]
    balance = peak = D(8)
    best = drop = D(0)
    by_symbol = Counter()
    current = {}
    for t in records:
        balance += t["net"]
        require(balance == t["settled"], "cash discrepancy")
        peak = max(peak, balance)
        drop = max(drop, peak-balance)
        best = max(t["net"], best)
        by_symbol[t["symbol"]] += t["net"]
        current[t["decision"], t["symbol"]] = t["net"]
    asset = max((s for s in sorted(by_symbol) if by_symbol[s] > 0), key=by_symbol.get, default="")
    gained = current.keys() - prior_net.keys()
    lost = prior_net.keys() - current.keys()
    shared = current.keys() & prior_net.keys()
    new_net = sum(current[key] for key in gained)
    displaced = sum(prior_net[key] for key in lost)
    common_delta = sum(current[key] - prior_net[key] for key in shared)
    if complete:
        require(new_net - displaced + common_delta == balance - control, "changed trade attribution")
    free = [x for x in reviews if x["available"] != ""]
    changed = [x for x in reviews if x["symbol"] != x["original"]]
    row = dict(period=p, mode=mode, micro=fee, sales=len(records), cash=balance if complete else None,
               no_best=balance-best if complete else None, no_asset=balance-by_symbol[asset] if complete else None,
               drawdown=drop, positive=sum(t["net"] > 0 for t in records), stops=sum(t["reason"] == "stop" for t in records),
               control=control, passive=passive, missing=counts["missing"], unresolved=counts["unresolved"],
               outstanding_debit=sum(t["debit"] for t in reviews if t["status"] == "unresolved"),
               peak=peak, best_asset=asset, asset_net=by_symbol[asset], best_sale=best, reviews=len(reviews),
               changed_picks=len(changed), from_blank=sum(not x["original"] for x in changed),
               to_blank=sum(not x["symbol"] for x in changed), replaced=sum(bool(x["symbol"] and x["original"]) for x in changed),
               free_changed=sum(x["original"] != x["symbol"] for x in free),
               free_filtered=sum(bool(x["removed"]) for x in free), lower_cap=sum(x["cap"] < CAP for x in free),
               busy=counts["busy"], late=counts["late"], blank=counts["blank"], failed_open=counts["open"],
               blocked=counts["blocked"], extensions=sum(x["extended"] for x in records),
               attempts=sum(x["attempts"] for x in records), total_fees=sum(x["fees"] for x in records),
               control_sales=len(prior_net), retained=len(shared), new_entries=len(gained), foregone=len(lost),
               new_net=new_net if complete else None, foregone_net=displaced if complete else None,
               retained_delta=common_delta if complete else None, delta=balance-control if complete else None)
    pass_if = {"cash": balance > D(8), "passive": balance > passive, "control": balance > control}
    if p != "recent":
        pass_if.update(sales=len(records) >= 100, no_best=balance-best > D(8), no_asset=balance-by_symbol[asset] > D(8))
    row["failed_checks"] = "|".join(k for k, ok in pass_if.items() if not ok) if complete else "incomplete"
    return row


def main():
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    full = frozen()
    raw = ballots()
    rules, tapes = r.get_inputs()
    ctrl, entries, books = archives()
    audit, failed = Counter(), []
    rows, reviews, sales = [], [], []
    for p in r.PERIODS:
        for mode in MODES:
            for fee in FEES:
                trace, ledger = play(p, mode, fee, full, raw, tapes[p], rules, entries, books[mode], audit, failed)
                rows.append(account((p, mode, fee), ctrl, trace, ledger))
                reviews.extend(trace)
                sales.extend(ledger)
    require(len(rows) == 12 and len(reviews) == 16720, "incomplete replay")
    passing = {mode: all(not x["failed_checks"] for x in rows if x["mode"] == mode) for mode in MODES}
    for row in rows:
        row["mode_pass"] = int(passing[row["mode"]])
    tables = {"Reviews.csv": reviews, "Accounts.csv": rows, "Sales.csv": sales}
    for file, data in tables.items():
        export(HERE / file, data)
    receipt = dict(accounts=len(rows), reviews=len(reviews), sales=len(sales), retained_controls=len(ctrl),
                   lower_cap_reviews=sum(r["lower_cap"] for r in rows), failures=failed, passed=passing,
                   missing=sum(r["missing"] for r in rows), unresolved=sum(r["unresolved"] for r in rows),
                   usage=dict(audit), source_sha256=digest(HERE / "account.py"),
                   inputs={f.relative_to(BASE).as_posix(): pin for f, pin in LOCKS.items()},
                   outputs={f: digest(HERE / f) for f in tables})
    (HERE / "Summary.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
