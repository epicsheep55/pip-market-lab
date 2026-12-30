"""Cross-check the published CSVs and supplementary comparison against independent books."""
import csv
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
from datetime import datetime, UTC
from pathlib import Path
from types import SimpleNamespace
import runpy
import sys
from collections import defaultdict, Counter

BASE = Path(__file__).resolve().parent
LEAD = BASE.parent
rep = SimpleNamespace(**runpy.run_path(str(BASE / "replicate.py")))
audit = SimpleNamespace(**runpy.run_path(str(BASE / "compare.py")))
directory = BASE / (sys.argv[1] if len(sys.argv) >= 2 else "original")
rep.verify(directory.parent == BASE and directory.name.isidentifier(), "run directory")
rep.verify(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B required")
checks = Counter()
errors = []
inputs = {}


def pin(path, expected=None):
    actual = audit.fingerprint(path)
    rep.verify(not expected or expected == actual, str(path))
    inputs[path.relative_to(LEAD).as_posix()] = actual


def eq(test, field, expected, actual):
    checks[test] += 1
    if isinstance(expected, D):
        correct = actual is not None and str(actual) and abs(expected - D(str(actual))) <= D("1e-10")
    elif expected is None:
        correct = actual in ("", None)
    else:
        correct = str(expected) == str(actual)
    if not correct:
        errors.append([test, field, expected, actual])


def table(filename, key):
    rows = {}
    with (LEAD / filename).open(encoding="utf-8", newline="") as src:
        for row in csv.DictReader(src):
            index = key(row)
            rep.verify(index not in rows, ("duplicate row", filename, index))
            rows[index] = row
    return rows


def stamp(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def get_signal(t):
    rising = sum(float(history[k][t - rep.HOUR].close) / float(history[k][t - rep.HOUR * 25].close) > 1
                 for k in rep.SYMBOLS)
    regime = "down" if rising <= 2 else ("up" if rising >= 5 else "neutral")
    return nominations[t] or "", regime, rising


def fields(group, row, contents):
    for col, value in contents.items():
        eq(group, col, value, row[col])


def months(start, end):
    return sorted({stamp(t)[:7] for t in range(start, end, rep.DAY)})


pin(LEAD / "Receipt.json", "03eba4e1876656982c9d6ef1336c747e29bea9b422178a260b3152fc6f029015")
pin(LEAD / "Source.json", "cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e")
pin(LEAD / "DiagnosticReceipt.json")
pin(BASE / "Seal.json")
pin(BASE / "DiagnosticsSeal.json")
pin(BASE / "Approved.json")
pin(directory / "Agreement.json")
pin(directory / "Diagnostics.json")
pin(directory / "Receipt.json")
for folder, file in [(LEAD, "Receipt.json"), (LEAD, "DiagnosticReceipt.json"), (directory, "Receipt.json")]:
    for name, value in audit.decode(folder / file)["outputs"].items():
        pin(folder / name, value)
history, coverage = rep.load_archive(audit.decode(BASE / "Approved.json"))
spec = rep.load_rules()
nominations = rep.nominations(history)[None]
records = audit.decode(directory / "Replica.json")
lead_coverage = audit.decode(LEAD / "Coverage.json")
for sym, group in coverage.items():
    eq("coverage", sym, group["valid"], lead_coverage["series"][sym]["valid"])
    eq("coverage", sym, 0, len(group["missing"]) + len(group["invalid"]))
all_sales = [r for book in records.values() for r in book["sales"]]
fields("coverage", lead_coverage, dict(
    valid_hours=sum(s["valid"] for s in coverage.values()), reviews=len(nominations),
    nominations=sum(bool(v) for v in nominations.values()), rows=len(all_sales),
    distinct_entries=len({(r[0], r[1]) for r in all_sales}),
    distinct_round_trips=len({(r[0], r[1], r[3]) for r in all_sales})))
signals = table("Signals.csv", lambda r: r["decision_utc"])
signals_by_d = {}
for d in nominations:
    coin, regime, rising = get_signal(d)
    fields("signals", signals.pop(stamp(d)), dict(symbol=coin, regime=regime, rising=rising))
    signals_by_d[d] = (coin, regime)
reviews = table("Reviews.csv", lambda r: (r["case"], r["decision_utc"]))
sales = table("Sales.csv", lambda r: (r["case"], r["decision_utc"]))
assets = table("Assets.csv", lambda r: (r["case"], r["symbol"]))
monthly = table("Monthly.csv", lambda r: (r["case"], r["month"]))
account = table("Accounts.csv", lambda r: "/".join([r["window"], r["adverse_bp"], r["kind"]]))
transfers = table("Transfers.csv", lambda r: r["case"])
fee_test = audit.decode(directory / "Diagnostics.json")["accounts"]
statuses = {}
for case, book in records.items():
    window, bp, kind = case.split("/")
    start, end = rep.WINDOWS[window]
    trade_map = {entry[0]: entry for entry in book["sales"]}
    last_sale = 0
    quote = D(8)
    peak = quote
    rejected = Counter()
    gross_total = fees_total = friction_total = principal_total = unused = D(0)
    debits = Counter()
    credits = Counter()
    closed = Counter()
    charges = Counter()
    wins = Counter()
    counts = Counter()
    passes = 0
    last_distinct = 0
    for t in ([start] if kind == "sol" else range(start, end, rep.STEP)):
        sym, regime = ("SOL", "passive") if kind == "sol" else signals_by_d[t]
        row = reviews.pop((case, stamp(t)))
        fields("review", row, dict(symbol=sym, regime=regime))
        status = ""
        stage = ""
        if not sym:
            status = "abstain"
        elif t <= last_sale:
            status = "busy"
        elif t + 25 * rep.HOUR >= end:
            status = "late"
        else:
            spot = rep.Direction(spec[sym], int(bp), kind)
            cap = min(D(".62"), quote / 10)
            for phase, reference in [("close", history[sym][t - rep.HOUR].close),
                                     ("open", history[sym][t + rep.HOUR].opening)]:
                proposal = spot.buy(quote, reference)
                if proposal is None:
                    stage = phase
                    price = (reference * (1 + spot.move)).quantize(spot.bounds.tick, rounding=ROUND_CEILING)
                    units = (cap / D("1.001") / price).quantize(spot.bounds.step, rounding=ROUND_FLOOR)
                    principal = price * units
                    if units < spot.bounds.min_base:
                        status = "base_min"
                    elif principal < D(".42"):
                        status = "lot_floor"
                    else:
                        raise ValueError("unclassified rejection")
                    fields("refusals", row, dict(cap=cap, units=units, price=price, principal=principal))
                    rejected[sym] += 1
                    break
            if proposal is not None:
                status = "sale"
                d, coin, entry, x, why, *amounts = trade_map[t]
                q, paid, sold, spent, earned, change, after = map(D, amounts)
                stage = why
                fields("review_sale", row, dict(cap=cap, units=q, price=paid, principal=q * paid))
                if d - 168 * rep.HOUR > last_distinct:
                    last_distinct = x
                    passes += 1
                last_sale = x
                quote = after
                peak = max(peak, quote)
                debits[stamp(entry)[:7]] += spent
                sale_month = stamp(x)[:7]
                credits[sale_month] += earned
                closed[sale_month] += change
                counts[sale_month] += 1
                wins[sale_month] += change > 0
                raw_open = history[coin][entry].opening
                raw_sale = history[coin][x].opening
                if why == "stop":
                    raw_sale = min(raw_sale, D(".85") * paid)
                fees = q * (paid + sold) * D(".001")
                gross = q * (raw_sale - raw_open)
                friction = gross - q * (sold - paid)
                principal_total += q * paid
                charges[sale_month] += fees
                gross_total += gross
                friction_total += friction
                fees_total += fees
                unused += cap - spent
                fields("sale_details", sales.pop((case, stamp(d))), dict(
                    symbol=coin, entry_utc=stamp(entry), exit_utc=stamp(x), reason=why, units=q, buy=paid,
                    sale=sold, debit=spent, credit=earned, net=change, settled=after,
                    raw_open=raw_open, raw_exit=raw_sale, cap=cap, principal=q * paid, unused_cap=cap - spent,
                    fees=fees, adverse_and_ticks=friction, gross=gross,
                    stress_sale_price=spot.proceeds(q, D(".85") * paid)[0]))
        fields("classification", row, dict(disposition=status, stage=stage))
        statuses[(case, t)] = "rejected_" + stage if stage in ("open", "close") else status
    for coin in rep.SYMBOLS:
        group = [r for r in book["sales"] if r[1] == coin]
        fields("asset", assets.pop((case, coin)), dict(
            sizing_refusals=rejected[coin], sales=len(group), wins=sum(D(r[10]) > 0 for r in group),
            debit=sum((D(r[8]) for r in group), D(0)), credit=sum((D(r[9]) for r in group), D(0)),
            closed_net=sum((D(r[10]) for r in group), D(0))))
    cash = basis = D(8)
    for month in months(start, end):
        cash += credits[month] - debits[month]
        basis += closed[month]
        fields("month", monthly.pop((case, month)), dict(
            sales=counts[month], wins=wins[month], debits=D(debits[month]), credits=D(credits[month]),
            closed_net=D(closed[month]), closed_fees=D(charges[month]), cash_remaining=cash,
            start_plus_closed_net=basis, unsettled_debit=basis - cash, frozen=0))
    row = account.pop(case)
    fields("account", row, dict(
        sales=len(book["sales"]), peak=peak, debit=sum(debits.values()), credit=sum(credits.values()),
        principal=principal_total, gross=gross_total, fees=fees_total, adverse_and_ticks=friction_total,
        unused_cap=unused, disjoint_histories_through_sale=passes, transfer_room=D(fee_test[case]["transfer_room"])))
    for k in ("cash", "net", "closed_net", "settled_dd", "marked_dd", "no_best"):
        eq("account", k, D(book[k]) if book.get(k) is not None else None, row[k])
    fields("transfers", transfers.pop(case), dict(
        cash=D(book["cash"]), net=D(book["net"]), max_positive_transfer_cost=D(fee_test[case]["transfer_room"]),
        one_time_example=D(".5"), after_example=D(fee_test[case]["terminal_less_one_fee"])))
for name, pending in [("signals", signals), ("reviews", reviews), ("sales", sales), ("assets", assets),
                      ("months", monthly), ("accounts", account), ("transfers", transfers)]:
    eq("remaining", name, 0, len(pending))
compare = audit.decode(LEAD / "Comparison.json")
breakdowns = audit.decode(directory / "Agreement.json")["decomposition"]
for key, values in compare["matched"].items():
    tag = key + "/lot"
    info = breakdowns[tag]
    fields("decomposition", values, dict(
        closed_difference=D(info["lot_minus_fraction_terminal"]), final_difference=D(info["lot_minus_fraction_terminal"]),
        shared=info["shared_entries"], lot_only=info["lot_only_entries"], fractional_only=info["fraction_only_entries"],
        shared_difference=D(info["shared_net_difference"]), lot_only_net=D(info["lot_only_net"]),
        fractional_only_net=D(info["fraction_only_net"])))
    classified = defaultdict(list)
    for row in records[key + "/frac"]["sales"]:
        category = statuses[tag, row[0]]
        if category != "sale":
            classified[category].append(D(row[10]))
    split = values["fractional_only_by_lot_status"]
    eq("decomposition", "groups", sorted(classified), sorted(split))
    for category, deltas in classified.items():
        fields("decomposition", split[category], dict(count=len(deltas), net=sum(deltas, D(0))))
pin(Path(__file__))
report = dict(at=rep.utc_now(), files=inputs, checks=checks, total=sum(checks.values()),
              mismatches=len(errors), examples=errors[:15])
audit.save(directory / (sys.argv[2] if len(sys.argv) > 2 else "PublicationCheck.json"), report)
print("Checks", sum(checks.values()), "mismatches", len(errors), errors[:5])
rep.verify(not errors, "published table mismatch")
