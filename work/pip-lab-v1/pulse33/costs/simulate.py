"""Read the pinned local VNQ adjusted archive. Report only aggregate simulated amounts."""
import csv
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT.parents[1] / "multi_asset"
MARK_HASH = "7e3a2cfb232a52a044136b2b6091d6336751b2434e2551c1f42e536b6b82da6f"
PINS = {
    ARCHIVE / "Daily.parquet": "89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b",
    ARCHIVE / "Adjusted.csv": "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
    ARCHIVE / "Source.json": "c8be39ee637dfcdd91b06f71c8f6e8f240067595bd2929b591ceaf2380f2fe51",
    ARCHIVE / "Source.md": "282a7dd7b6b0b0bb1da3ec370b7613550649cfcfe6d0c042d08ef455b0a39318",
    ARCHIVE / "vendor/_duckdb.cp312-win_amd64.pyd": "ffe044f49e846c9b5336e106e6bd40aef09a2e2bc4c8685561844dce74361023",
    ROOT / "Plan.md": "618052456da684af2fad584829c3461fda0de58eb113fcc110029fc928152101",
    ROOT / "Details.md": "643f1fa543eea65ec1bc245567f9458a1a11e5496837b1f274830a6a2be78821",
}
FIXED, MINIMUM, TARGET = 100, 2500, 400_000


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def read_marks():
    for path, pin in PINS.items():
        require(sha256(path.read_bytes()).hexdigest() == pin, "Changed file " + path.name)
    metadata = json.loads((ARCHIVE / "Source.json").read_bytes())
    archive = ARCHIVE / "Daily.parquet"
    require(metadata["source_sha256"] == PINS[archive] and metadata["sessions"] == 2902,
            "Source receipt")
    with (ARCHIVE / "Adjusted.csv").open(encoding="ascii", newline="") as stream:
        expected = [(item["Date"], float(item["SPY"])) for item in csv.DictReader(stream)]
    sys.path.insert(0, str(ARCHIVE / "vendor"))
    try:
        import _duckdb as db
    finally:
        sys.path.pop(0)
    require(db.__version__ == "1.4.4" and Path(db.__file__).resolve() in PINS, "Reader")
    with db.connect(":memory:", config={"allow_unsigned_extensions": "false", "threads": "1",
            "autoload_known_extensions": "false", "autoinstall_known_extensions": "false"}) as con:
        con.execute("SET allowed_paths = ?", [[str(archive)]])
        con.execute("SET enable_external_access = false")
        observations = con.read_parquet(str(archive)).project("Date,VNQ,SPY").fetchall()
    data = {}
    closed = []
    for stamp, vnq, spy in observations:
        day = stamp.date().isoformat()
        if not "2014-12-31" <= day <= "2026-07-17":
            continue
        if day == "2026-05-25" and spy is None and vnq is None:
            closed.append(day)
            continue
        require(day not in data and all(type(n) is float and math.isfinite(n) and n > 0
                                        for n in (vnq, spy)), "Duplicate or invalid mark")
        data[day] = (repr(vnq), spy)
    require(closed == ["2026-05-25"] and len(data) == 2902 and
            [(day, spy) for day, (_, spy) in data.items()] == expected, "Calendar or shared mark")
    monthly = {}
    for day, (text, _) in data.items():
        if day <= "2026-06-30":
            monthly[day[:7]] = (day, text)
    marks = list(monthly.values())
    digest = sha256("".join(f"{d},{v}\n" for d, v in marks).encode("ascii")).hexdigest()
    require(digest == MARK_HASH and len(marks) == 139 and
            sum(d >= "2026-07" for d in data) == 12, "Month-end sequence")
    return marks


def fee(gross, bps):
    return FIXED + (gross * bps + 9999) // 10000


def gross_bill(net, bps):
    if not net:
        return 0
    return math.ceil(Fraction((net + FIXED) * 10000, 10000 - bps))


def close(gross, bps):
    cost = fee(gross, bps)
    require(gross >= cost, "Sale too small to support the fee")
    return gross - cost


def entry(cash, bps):
    require(type(cash) is int and cash >= 0 and type(bps) is int and bps in (5, 20), "Terms")
    if cash < MINIMUM + fee(MINIMUM, bps):
        return None
    gross = ((cash - FIXED) * 10000) // (10000 + bps)
    paid = fee(gross, bps)
    require(gross + paid <= cash < gross + 1 + fee(gross + 1, bps), "Entry maximum")
    return dict(gross_cents=gross, fee_cents=paid, idle_cents=cash - gross - paid)


def schedule(prices, principal):
    # At month i, V before the bill = a_i - G * b_i. G is the gross sale per prior bill.
    # The second term removes those earlier sales at their actual relative opportunity cost.
    inverse = Fraction()
    result = []
    for value in prices[1:]:
        result.append((principal * value / prices[0], value * inverse))
        inverse += 1 / value
    return result


def ceilings(terms, bps, debit):
    # The terminal inequality is decreasing in the bill. No earlier sale can exhaust units
    # if the final value still covers the final bill and the starting capital.
    full, burden = terms[-1]
    slack = close(math.floor(full), bps) - debit
    if slack < 0:
        return None, None
    lo, hi = 0, slack + 1
    while hi - lo > 1:
        bill = (lo + hi) // 2
        remaining = full - burden * gross_bill(bill, bps)
        if remaining >= gross_bill(debit + bill, bps):
            lo = bill
        else:
            hi = bill
    # At each earlier mark an additional full exit after that month's bill must
    # restore principal. This diagnostic charge is never paid by the continuing account.
    floor = gross_bill(debit, bps)
    strict = lo
    for full, burden in terms[:-1]:
        if full < floor:
            return lo, None
        gross_limit = math.floor((full - floor) / (1 + burden))
        strict = min(strict, max(0, gross_limit - fee(gross_limit, bps)))
    return lo, strict


def history(terms, dates, lot, cash, bps):
    idle = lot["idle_cents"]
    after = [idle + close(math.floor(full), bps) for full, _ in terms]
    changes = [new - old for old, new in zip([cash] + after[:-1], after, strict=True)]
    peak, loss = cash, 0
    for value in [idle + close(lot["gross_cents"], bps)] + after:
        peak = max(peak, value)
        loss = max(loss, math.ceil(Fraction((peak - value) * 1_000_000, peak)))
    return dict(ending_cents=after[-1], net_cents=after[-1] - cash,
                loss_months=sum(d < 0 for d in changes), worst_change_cents=min(changes),
                worst_month=dates[1 + changes.index(min(changes))][:7],
                sale_fee_cents=fee(math.floor(terms[-1][0]), bps),
                max_drawdown_ppm=loss, simulated_sales=1)


def demand(terms, dates, idle, bps, bill=TARGET):
    sale = gross_bill(bill, bps)
    require(close(sale, bps) == bill, "Gross-up")
    for i, (full, burden) in enumerate(terms):
        gross = math.floor(full - sale * burden)
        if i == len(terms) - 1 or gross <= sale:
            available = close(gross, bps) + idle
            paid = i + int(available >= bill)
            missed = dates[paid + 1][:7] if paid < len(terms) else None
            return dict(paid_months=paid, first_miss=missed,
                        ending_cents=available - (bill if available >= bill else 0),
                        paid_cents=paid * bill, simulated_sales=i + 1,
                        sale_fees_cents=i * fee(sale, bps) + fee(gross, bps))
    raise ValueError("Empty interval")


def run_case(key, dates, prices, cash, bps):
    lot = entry(cash, bps)
    row = dict(budget_cents=cash, window=key, fee_bps=bps, months=len(prices) - 1,
               opening=dates[0], last=dates[-1], eligible_model=lot is not None,
               minimum_debit_cents=MINIMUM + fee(MINIMUM, bps),
               entry=lot, hold=None, target=None, limit_end_cents=None, limit_every_cents=None)
    if lot is not None:
        terms = schedule(prices, lot["gross_cents"])
        end, every = ceilings(terms, bps, cash - lot["idle_cents"])
        row.update(hold=history(terms, dates, lot, cash, bps),
                   target=demand(terms, dates, lot["idle_cents"], bps),
                   limit_end_cents=end, limit_every_cents=every)
    return row


def simulate(marks):
    dates = [d for d, _ in marks]
    prices = [Fraction(v) for _, v in marks]
    require(len(marks) == 139 and min(prices) > 0, "Monthly inputs")
    best = max(range(1, len(prices)), key=lambda i: prices[i] / prices[i-1])
    adjusted = prices[:best] + [p * prices[best-1] / prices[best] for p in prices[best:]]
    windows = {"full": (0, 138), "early": (0, 72), "late": (72, 138),
               **{str(2015+i): (12*i, 12*i+12) for i in range(11)}, "2026-H1": (132, 138),
               "full_without_best": (0, 138)}
    cases = []
    for bps in (5, 20):
        cases.append(run_case("full", dates, prices, 800, bps))
        for name, (lo, hi) in windows.items():
            source = adjusted if name == "full_without_best" else prices
            cases.append(run_case(name, dates[lo:hi+1], source[lo:hi+1], 4_000_000, bps))
    return {
        "research_only": True, "orders": 0, "study": "VNQ", "actual_eligibility": None,
        "source": dict(kind="historical_adjusted_reinvested", sessions=2902, missing=0,
                       first=dates[0], last=dates[-1], excluded_partial_month_sessions=12,
                       months=138, sequence_sha256=MARK_HASH, raw_trade_prices=False,
                       distributions_verified=False, archive_sha256=PINS[ARCHIVE / "Daily.parquet"]),
        "assumptions": dict(currency="USD", units="integer cents", price_model="fractional notional",
                            charge_fixed_cents=FIXED, charge_bps=[5,20],
                            minimum_buy_cents=MINIMUM, minimum_partial_sale_cents=None,
                            target_monthly_cents=TARGET, idle_interest_cents=0, taxes_modeled=False,
                            idle_preserving_payment_cents=0, strongest_month_removed=dates[best][:7],
                            cases_overlap=True, sales_are_simulated=True),
        "cases": cases,
    }


def main():
    require(sys.version_info[:2] == (3,12) and sys.flags.no_site and
            sys.flags.isolated and sys.dont_write_bytecode, "Use Python 3.12 -B -I -S")
    print(json.dumps(simulate(read_marks()), ensure_ascii=True, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
