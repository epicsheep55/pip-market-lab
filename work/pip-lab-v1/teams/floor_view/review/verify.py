"""PIP-37 independent read-only comparison. Run with Python 3.12 -B."""
from pathlib import Path
import csv
import hashlib
import json
from collections import Counter


VIEW = Path(__file__).resolve().parents[1]
SOURCE = VIEW.parent / "floors"
RECEIPT = "2b87c81a3220c1c78b8a5fb501b0b942fb3db7c1b0b63ca2a8db1c0217fa0d4b"
M = 1_000_000
EXTRA = ("floor_before cash_during_investment combined_exposure escrow_after "
         "cash_above_floor marked_total open_debit conditional_count approved_count").split()
PLAIN = set(("step day change_pct units_e8 last_failure_day floor_pct shock_pct "
             "conditional_seeds actual_approved market_sales blocked_buys "
             "best_omitted deletion_seeds").split())


def same(actual, expected, where):
    # Reject booleans, floats and numeric strings masquerading as integer money.
    if type(actual) is not type(expected) or actual != expected:
        raise ValueError(f"{where}: {actual!r} differs from {expected!r}")


def unique(items):
    d = dict(items)
    same(len(d), len(items), "duplicate JSON key")
    return d


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(field, value):
    if value is None:
        return ""
    if field in PLAIN or type(value) is not int:
        return str(value)
    a, b = divmod(abs(value), M)
    return ("-" if value < 0 else "") + f"{a}.{b:06d}"


def matrix_check(columns, vector, obj, where):
    same(type(vector), list, where)
    same(len(vector), len(columns), where + " width")
    same(set(columns), set(obj), where + " fields")
    for col, number in zip(columns, vector):
        same(number, obj[col], where + " " + col)
    return dict(zip(columns, vector))


def check_csv(name, records):
    with (SOURCE/name).open(encoding="utf-8", newline="") as f:
        r = csv.reader(f)
        header = next(r)
        same(len(header), len(set(header)), name + " duplicate field")
        for i, record in enumerate(records, 1):
            same(set(header), set(record), name + " header")
            same(next(r), [render(c, record[c]) for c in header], f"{name} line {i+1}")
        same(next(r, None), None, name + " tail")
    return header


def source_rows(proof):
    rows, events = proof["cases"], proof["events"]
    keys = [c["case"] for c in rows]
    same(len(rows), 768, "full grid")
    same(len(set(keys)), len(rows), "unique names")
    same(set(keys), set(events), "event coverage")
    case_columns = check_csv("cases.csv", rows)
    # This CSV deliberately contains only four complete example paths.
    examples = [
        "100/80/-50/gain/base/repeat/relaxed",
        "1000/90/0/late/base/repeat/relaxed",
        "1000/80/0/gain/base/repeat/relaxed",
        "1000/80/-50/gain/base/repeat/relaxed",
    ]
    sample = [dict(case=k, **e) for k in examples for e in events[k]]
    same(len(sample), 28, "example events")
    event_columns = check_csv("events.csv", sample)
    same(event_columns[0], "case", "event ID field")
    return case_columns, event_columns[1:] + EXTRA


def inspect(row, records, columns, arrays, counts):
    """Account for cash before, during and after each shock, independently."""
    name = row["case"]
    same(len(records), len(arrays), name + " trace length")
    lock = row["initial_floor"]
    basis = row["risk_basis"]
    previous_cash = row["milestone"] - row["initial_growth"]
    stake = row["initial_growth"]
    same(lock + basis, previous_cash, name + " Core allocation")
    same(row["all_cash_control"], previous_cash, name + " cash control")
    peak = row["milestone"]
    low = basis
    count = lost = profits = high_income = max_fresh = max_drop = sales = blocked = fees = 0
    bps, fixed = (20, 0) if row["costs"] == "base" else (50, 50_000)
    def fee(x):
        return (x * bps + 9_999) // 10_000 + fixed
    smallest = (5 * M * 100 + 84) // 85
    ticket = smallest + fee(smallest)
    for n, (e, vector) in enumerate(zip(records, arrays)):
        where = f"{name}/{n}"
        old = lock
        same(e["before"], previous_cash + stake, where + " opening total")
        same(e["growth_lost"], stake, where + " prev reservation lost")
        same(e["step"], n, where + " period")
        same(e["day"], n * 28, where + " day")
        original = row["order_cap"] == "original"
        limit = min(basis, previous_cash - old)
        if original:
            limit = min(limit, 820_000, (previous_cash + stake) // 10)
        same(e["market_budget"], limit, where + " cap")
        spent = e["debit"]
        same(spent > 0, limit >= ticket, where + " buffered order")
        same(0 <= spent <= limit, True, where + " affordability")
        # At this specific $100 price one quantity tick costs one micro-USDT.
        quantity = e["units_e8"]
        same(spent, quantity + (fee(quantity) if spent else 0), where + " entry")
        same(e["buy_fee"], spent - quantity, where + " entry charge")
        gross = quantity * (100 + e["change_pct"]) // 100 if spent else None
        unresolved = bool(spent and gross < 5 * M)
        net_sale = gross - fee(gross) if spent and not unresolved else None
        mark = max(0, gross - fee(gross)) if unresolved else 0
        same(e["gross"], gross, where + " gross")
        same(e["proceeds"], net_sale, where + " sale")
        same(e["unpaid_mark"], mark, where + " mark")
        same(e["sell_fee"], fee(gross) if net_sale is not None else 0, where + " fee")
        sales += int(net_sale is not None)
        fees += e["buy_fee"] + e["sell_fee"]
        blocked += int(not spent and basis > 0)
        pnl = net_sale - spent if net_sale is not None else 0
        same(e["realized_change"], pnl, where + " realized income")
        profits += pnl
        high_income = max(profits, high_income)
        lost += stake
        liquid = previous_cash - spent
        cash = liquid + (net_sale or 0)
        same(cash, row["milestone"] + profits - lost - (spent if unresolved else 0),
             where + " cash conservation")
        same(e["cash_before_seed"], cash, where + " post-sale cash")
        if not unresolved:
            peak = max(peak, cash)
        core = peak - 50*M - (peak - 100*M)//18
        lock = (core * row["floor_pct"] + 99)//100
        same(e["high"], peak, where + " peak")
        same(e["locked"], lock, where + " floor")
        same(e["increased_lock"], lock - old, where + " ratchet")
        same(old <= lock <= cash and old <= liquid, True, where + " floor intact")
        low = min(low, liquid - old, cash - lock)
        total = cash + mark
        max_drop = max(max_drop, peak - total)
        halted = total * 10 <= peak * 7
        same(e["permanent_halt"], halted, where + " halt, including blocked sales")
        if stake:
            fail, base, barrier, prior_lock = n, profits, high_income, lock
        fresh = 0 if unresolved else max(0, min(
            cash - lock - basis, profits - max(base, barrier) - (lock - prior_lock)))
        max_fresh = max(max_fresh, fresh)
        candidate = min(8*M, fresh // 2)
        gate = ("sale_unresolved" if unresolved else "permanent_halt" if halted
                else "wait" if fail == n else "no_new_profit" if not fresh
                else "original_cap" if original else "too_small" if candidate < ticket
                else "fundable")
        seed = candidate if gate == "fundable" and row["mode"] == "repeat" and n < 8 else 0
        count += int(seed > 0)
        for col, expected in dict(cumulative_income=profits, income_peak=high_income,
                failure_income=base, failure_peak=barrier, last_failure_day=fail*28,
                fresh_before_seed=fresh, gate=gate, funding_ceiling=candidate,
                conditional_seed=seed, remaining_core_cash=cash-seed,
                unused_core_above_basis=max(0,cash-seed-lock-basis)).items():
            same(e[col], expected, where + " " + col)
        extras = dict(floor_before=old, cash_during_investment=liquid,
                      combined_exposure=(previous_cash+stake)-liquid,
                      escrow_after=seed, cash_above_floor=cash-seed-lock,
                      marked_total=total, open_debit=spent if unresolved else 0,
                      conditional_count=count, approved_count=0)
        v = matrix_check(columns, vector, e | extras, where)
        same(v["remaining_core_cash"]+v["escrow_after"]+v["unpaid_mark"],
             v["marked_total"], where + " escrow counted once")
        same(n == len(records)-1, (halted or unresolved or n == 8), where + " termination")
        counts["events"] += 1
        counts["fundable_events"] += int(gate == "fundable")
        counts["reservations"] += int(seed > 0)
        counts["sales"] += int(net_sale is not None)
        counts["ratchets"] += int(lock > old)
        previous_cash, stake = cash-seed, seed
    status = "sale_unresolved" if unresolved else "permanent_halt" if halted else "complete"
    fields = dict(status=status, final_gate=gate, frozen=halted, ending_cash=cash,
                  ending_floor=lock, total_mark=total, unsettled_mark=mark, peak=peak,
                  actual_approved=0, extra_growth_lost=lost-row["initial_growth"],
                  conditional_seeds=count, min_cash_above_floor=low, largest_drop=max_drop,
                  peak_credit=max_fresh, final_credit=fresh, realized_market_net=profits,
                  market_fees=fees, market_sales=sales, blocked_buys=blocked)
    for col, expected in fields.items():
        same(row[col], expected, name + " " + col)
    same(stake, 0, name + " outstanding stake")
    if original:
        same((sales, count, fees, profits), (0, 0, 0, 0), name + " original gate")
    counts["cases"] += 1
    counts[status] += 1
    counts["with_reservations"] += int(count > 0)
    counts["frozen"] += int(halted)
    counts["original_cases"] += int(original)
    counts["fundable_final"] += int(gate == "fundable")
    counts["actual_approved"] += row["actual_approved"]


def verify_layout(view, cc, ec):
    same(view["case_columns"], cc, "cases column order")
    same(view["event_columns"], ec, "event column order")
    same(len(view["cases"]), 768, "exported case count")
    same(len(view["events"]), 768, "exported trace count")
    d = view["dictionary"]
    for group, fields in (
        ("case", cc), ("event", ec),
        ("statuses", ["complete", "permanent_halt", "sale_unresolved"]),
        ("passive_states", ["not_applicable", "below_minimum", "unresolved", "closed"]),
        ("gates", "fundable sale_unresolved permanent_halt wait no_new_profit original_cap too_small".split()),
    ):
        same(set(d[group]), set(fields), "dictionary " + group)
        same(all(type(s) is str and s.strip() for s in d[group].values()), True, "empty definition")
    same(sorted(d["unscaled_columns"]), sorted(PLAIN | {"conditional_count", "approved_count"}),
         "non-money integer columns")


def challenge(view, proof, cc, ec):
    """Try common display errors in memory. The saved export is never modified."""
    names = [r["case"] for r in proof["cases"]]
    good = "1000/80/0/gain/base/repeat/relaxed"
    blocked = "100/80/-50/gain/base/repeat/relaxed"
    checks = [(blocked, 0, "open_debit", 0),
              (blocked, 0, "permanent_halt", False),
              (blocked, 0, "proceeds", 0),
              (blocked, 0, "approved_count", False),
              (good, 1, "escrow_after", 0),
              (good, 1, "marked_total", 916_422_314 + 8*M),
              (good, 2, "growth_lost", 0),
              (good, 2, "fresh_before_seed", 17_209_579)]
    for name, n, col, value in checks:
        i = names.index(name)
        arrays = [list(e) for e in view["events"][i]]
        arrays[n][ec.index(col)] = value
        try:
            inspect(proof["cases"][i], proof["events"][name], ec, arrays, Counter())
        except ValueError as problem:
            if col not in str(problem):
                raise
        else:
            raise ValueError("accepted corrupted " + col)
    try:
        matrix_check(cc, view["cases"][1], proof["cases"][0], "reordered")
    except ValueError as problem:
        if "case" not in str(problem):
            raise
    else:
        raise ValueError("accepted out-of-order case")
    return len(checks) + 1


def check_metadata(view, proof, c, manifest):
    check_csv("boundaries.csv", proof["thresholds"])
    check_csv("custody.csv", proof["custody_stress"])
    rows = proof["cases"]
    traces = proof["events"].values()
    totals = dict(cases=c["cases"], events=c["events"],
                  synthetic_sequences=len({(r["shock_pct"], r["path"]) for r in rows}),
                  conditional_attempts=c["reservations"], cases_with_attempts=c["with_reservations"],
                  actual_approvals=c["actual_approved"], fundable_events=c["fundable_events"],
                  unresolved=c["sale_unresolved"], frozen=c["frozen"], market_sales=c["sales"],
                  statuses=Counter(r["status"] for r in rows),
                  gates=Counter(e["gate"] for t in traces for e in t),
                  trace_lengths=Counter(str(len(t)) for t in traces))
    hashes = manifest | {"receipt.json": RECEIPT}
    package = {k:v for k,v in proof.items() if k not in {"cases", "events", "question"}}
    package.update(schema="pip-floor-view-1", study=proof["question"], money_scale=M,
                   quantity_scale=100*M, source_sha256=hashes, totals=totals,
                   source_csv_rows={"boundaries.csv":16,"cases.csv":768,"custody.csv":6,"events.csv":28})
    actual = {k:v for k,v in view.items() if k not in {"cases","events","case_columns",
                                                       "event_columns","dictionary"}}
    same(set(actual), set(package), "package metadata fields")
    for k, v in package.items():
        same(json.dumps(actual[k], sort_keys=True), json.dumps(v, sort_keys=True), k)
    path = VIEW/"floors.json"
    receipt = dict(schema=package["schema"], filename=path.name, bytes=path.stat().st_size,
                   sha256=sha(path), source_sha256=hashes, totals=totals)
    same(json.dumps(read(VIEW/"receipt.json"), sort_keys=True), json.dumps(receipt, sort_keys=True),
         "package receipt")
    same(sha(path), "deea41779082dbda89d48842481ef111225f7dd4e31f4d11c069f832ad166937", "reviewed export")


def audit():
    same(sha(SOURCE/"receipt.json"), RECEIPT, "prior receipt")
    manifest = read(SOURCE/"receipt.json")["sha256"]
    for name, digest in manifest.items():
        same(sha(SOURCE/name), digest, name + " checksum")
    proof = read(SOURCE/"proof.json")
    cc, ec = source_rows(proof)
    path = VIEW/"floors.json"
    view = read(path)
    verify_layout(view, cc, ec)
    counts = Counter()
    for i, row in enumerate(proof["cases"]):
        rec = matrix_check(cc, view["cases"][i], row, "case " + str(i))
        inspect(rec, proof["events"][row["case"]], ec, view["events"][i], counts)
    negatives = challenge(view, proof, cc, ec)
    check_metadata(view, proof, counts, manifest)
    return dict(task="PIP-37", reviewer="/root/core_lab_lead/floor_reviewer", result="PASS",
                source_receipt_sha256=RECEIPT, export_sha256=sha(path), checker_sha256=sha(Path(__file__)),
                cases_csv_rows=768, events_csv_rows=28, case_columns=len(cc), event_columns=len(ec),
                cells=len(cc)*counts["cases"] + len(ec)*counts["events"],
                rejected_mutations=negatives, counts=dict(counts))


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
