"""Post-run comparison to all matching main full-sale ledgers. Does not import either engine."""
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MAIN = HERE.parent
KEY = ("start", "strategy", "cost", "contribution", "policy", "shock", "omit")
TOL = .00001
N = Counter()
ERRORS = defaultdict(float)
PIN = {
    HERE: "14cd2aa1ce6b47d74c0a1fc9788392cc22e3946b0cc53da681e5f789c0883b0f",
    MAIN: "1ec48422e7c7d0d7b3c87081b8e3745119604f1f644e76fec373ca9544ae67b4",
}


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def require(test, evidence):
    if not test:
        raise ValueError(evidence)


def same(label, a, b, key):
    if isinstance(a, str):
        require(a == b, (key, label, a, b))
    else:
        delta = abs(a - b)
        require(delta < TOL, (key, label, a, b, delta))
        ERRORS[label] = max(ERRORS[label], delta)
    N[label] += 1


def rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def identify(r, monthly=False):
    return tuple(r[k] for k in KEY) + ((r["month"],) if monthly else ())


def matched(folder, filename, months=False):
    out = {}
    for row in rows(folder / filename):
        if row["policy"] == "bridge" and row["contribution"] != "0":
            k = identify(row, months)
            require(k not in out, ("duplicate", k))
            out[k] = row
    return out


def check_accounts():
    full = matched(MAIN, "Accounts.csv")
    local = matched(HERE, "Accounts.csv")
    require(len(full) == 336 and local.keys() == full.keys(), "account populations")
    common = ("months supplied earned gain average_gain first_12_gain first_16_gain after_12_gain worst_gain "
              "best_year worst_year drawdown paid gap final_cash carry pending wealth_change allocated released "
              "fees turnover buys sales full_sales").split()
    pairs = {k: k for k in common}
    pairs.update(spending_months="spend_months", spending_income="income", spending_gain="phase_gain",
                 months_4k="winning_4k", losing_months="losses", spending_losses="phase_losses",
                 max_below_supplied="max_below", full_bills="full", current_funded="phase_current",
                 first_bill_paid="first_bill", initial_reserve="prefunded", switch_assets="switch_wealth",
                 ending_assets="final_wealth", ending_principal_gap="principal_short")
    windows = {(r["strategy"], r["contribution"], r["omit"]): (r["start"], r["end"])
               for r in rows(HERE / "Windows.csv")}
    for k, left in local.items():
        right = full[k]
        for x, y in pairs.items():
            same("full_account_numbers", float(left[x]), float(right[y]), k+(x,))
        for x, y in (("worst_month", "worst_month"), ("first_gap", "first_miss")):
            same("full_account_dates", left[x], right[y], k+(x,))
        same("restored_reserve", str(bool(int(left["restocked"]))), right["reserve_ok"], k)
        if left["omit"] != "none":
            selection = windows[left["strategy"], left["contribution"], left["omit"]]
            for old, new in zip(selection, (right["omit_from"], right["omit_to"]), strict=True):
                same("omitted_month_bounds", old, new, k)
    return len(local)


def check_months():
    full = matched(MAIN, "Months.csv", True)
    common = ("opening closing supplied gain earned deposit income allocated released carry bill paid gap "
              "fees buys sales full_sales turnover drawdown").split()
    fields = {k: k for k in common} | {"max_below_supplied": "max_below", "target_refill": "requested"}
    calendar = defaultdict(list)
    for day in rows(MAIN.parents[1] / "multi_asset/Adjusted.csv"):
        calendar[day["Date"][:7]].append(day["Date"])
    n_full = n_partial = 0
    cash, reserve, release, closing = 40000., 0., 0., 40000.
    lastkey = None
    for entry in rows(HERE / "Months.csv.gz"):
        k = identify(entry, True)
        if entry["policy"] == "bridge":
            reference = full.pop(k)
            for a, b in fields.items():
                same("full_month_numbers", float(entry[a]), float(reference[b]), k+(a,))
            same("full_release_dates", entry["release_day"], reference["release_day"], k)
            session = entry["buy_session"]
            day = calendar[entry["month"]][int(session)-1] if session else ""
            same("full_purchase_dates", day, reference["buy_session"], k)
            n_full += 1
            continue
        n_partial += 1
        n = int(entry["n"])
        if n == 1:
            cash, reserve, release, closing = 40000., 0., 0., 40000.
            lastkey = k[:-1]
        require(k[:-1] == lastkey, "noncontiguous partial account")
        r = {x: float(v) for x, v in entry.items() if x not in KEY+("month", "partial_symbol", "release_day") and v}
        rate = .0005 if entry["cost"] == "standard" else .002
        same("partial_rates", r["fees"], r["turnover"] * rate + r["buys"] + r["sales"], k)
        same("partial_open", r["opening"], closing, k)
        same("partial_net_asset", r["closing"], r["invested_cash"] + (1-rate)*r["exposure"] - r["open_names"], k)
        same("partial_book", r["closing"] + r["allocated"], closing + r["gain"] + r["deposit"], k)
        same("partial_trading_cash", r["invested_cash"], cash + r["deposit"] + r["sale_proceeds"]
             - r["purchase_cost"] - r["allocated"], k)
        same("partial_release", r["released"], release, k)
        same("partial_release_dates", entry["release_day"], calendar[entry["month"]][3] if release else "", k)
        available = reserve + release + r["income"]
        same("partial_spending", r["paid"], min(available, 4000 if n > 60 else 0), k)
        same("partial_carry", r["carry"], available - r["paid"], k)
        same("partial_earnings", r["earned"], r["deposit"] + r["income"], k)
        if r["allocated"]:
            require(r["closing"] >= r["supplied"]-TOL, ("principal distributed", k))
        if entry["partial_symbol"]:
            same("partial_sale_size", r["allocated"], r["cash_before"] + r["partial_gross"]*(1-rate)-1, k)
            same("partial_single_charge", r["sweep_fees"], 1+r["partial_gross"]*rate, k)
            require(r["invested_cash"] == r["deposit"] and r["sweep_sales"] == 1, ("over-sale", k))
        elif entry["month"] != "2026-06":
            require(r["cash_before"] + TOL >= r["allocated"] and r["sweep_sales"] == 0, ("cash sweep", k))
        else:
            require(r["exposure"] == r["open_names"] == 0, ("terminal holdings", k))
        cash, reserve, release, closing = r["invested_cash"], r["carry"], r["allocated"], r["closing"]
    require(not full and n_full == n_partial == 31968, "monthly populations")
    return n_full, n_partial


def main():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "need Python 3.12 -B")
    for folder, expected in PIN.items():
        p = folder / "Summary.json"
        require(digest(p) == expected, ("study changed", folder.name))
        for f, check in json.loads(p.read_bytes())["files"].items():
            require(digest(folder / f) == check, ("changed file", f))
    accounts = check_accounts()
    full, partial = check_months()
    data = dict(check="post-result cross-check of shared full-sale controls and partial ledger identities",
                main_summary=PIN[MAIN], partial_summary=PIN[HERE], checker=digest(HERE/"compare.py"),
                full_accounts=accounts, matched_full_months=full, partial_checked_months=partial,
                fields=N, maximum_absolute_differences=ERRORS, tolerance=TOL, discrepancies=0)
    content = (json.dumps(data, indent=2, sort_keys=True)+"\n").encode("ascii")
    path = HERE / "Comparison.json"
    if not path.exists():
        with path.open("xb") as f:
            f.write(content)
    require(content == path.read_bytes(), "comparison changed")
    print(content.decode())


if __name__ == "__main__":
    main()
