"""Reconcile existing, same-feed daily sales. No ranking or simulated trades."""
import csv
import hashlib
import io
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "source/Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    "source/Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
}
START, CUT, END = "2025-08-01T00:00Z", "2026-08-01T00:00Z", "2026-12-01T00:00Z"
PAIRS = [(feed, fee) for feed in ("kucoin", "binance") for fee in ("0", "200")]
MONEY = ("units", "buy", "sell", "debit", "credit", "net", "gross", "cap")


def _groups(name):
    path = ROOT / name
    if path.resolve() != path or not path.is_file():
        raise ValueError("Missing or redirected source")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCES[name]:
        raise ValueError("Changed source")
    groups = {(span, feed, fee): [] for span in ("full", "restart") for feed, fee in PAIRS}
    for row in csv.DictReader(io.StringIO(raw.decode("ascii")), strict=True):
        if row["mode"] == "daily" and row["signal"] == row["execution"]:
            key = row["window"], row["signal"], row["micro"]
            if key not in groups:
                raise ValueError("Unexpected daily account")
            groups[key].append(row)
    return groups


def _total(rows, field="net"):
    return sum((D(r[field]) for r in rows), D(0))


def _check(account, rows):
    if not rows or len(rows) != int(account["sales"]) or (account["missing"], account["unresolved"]) != ("0", "0"):
        raise ValueError("Incomplete account")
    opening = D(rows[0]["settled"]) - D(rows[0]["net"])
    running, previous = opening, ""
    start = START if account["window"] == "full" else CUT
    for r in rows:
        if any(r[k] != account[k] for k in ("window", "signal", "execution", "mode", "micro")):
            raise ValueError("Account identity mismatch")
        for field in ("decision", "entry", "exit"):
            if datetime.strptime(r[field], "%Y-%m-%dT%H:%MZ").strftime("%Y-%m-%dT%H:%MZ") != r[field]:
                raise ValueError("Unexpected UTC timestamp")
        if not (previous < r["decision"] and start <= r["decision"] < r["entry"] <= r["exit"] < END):
            raise ValueError("Sale outside calendar or out of sequence")
        if D(r["credit"]) - D(r["debit"]) != D(r["net"]):
            raise ValueError("Sale amounts disagree")
        running += D(r["net"])
        if running != D(r["settled"]):
            raise ValueError("Settlement mismatch")
        previous = r["exit"]
    if (running != D(account["cash"]) or _total(rows, "gross") != D(account["gross"]) or
            _total(rows) != D(account["gross"]) - D(account["cost"])):
        raise ValueError("Account summary mismatch")
    return opening


def _index(rows):
    indexed = {(r["entry"], r["symbol"]): r for r in rows}
    if len(indexed) != len(rows):
        raise ValueError("Duplicate purchase key")
    return indexed


def _compare(full, restarted):
    left, right = _index(full), _index(restarted)
    common = sorted(left.keys() & right.keys())
    same_exit = same_units = economic = same_balance = 0
    differences = []
    for key in sorted(left.keys() | right.keys()):
        if key not in left or key not in right:
            differences.append([*key, "restart_only" if key in right else "full_only"])
            continue
        a, b = left[key], right[key]
        same_exit += a["exit"] == b["exit"]
        same_units += D(a["units"]) == D(b["units"])
        same_balance += D(a["settled"]) == D(b["settled"])
        changed = [k for k in ("decision", "exit", "reason", "extended") if a[k] != b[k]]
        changed.extend(k for k in MONEY if D(a[k]) != D(b[k]))
        if changed:
            differences.append([*key, *changed])
        else:
            economic += 1
    return dict(full_overlap_sales=len(full), restart_sales=len(restarted), same_purchases=len(common),
                same_exits=same_exit, same_units=same_units, economic_duplicates=economic,
                same_settled_balance=same_balance, changes=differences)


def _pair(feed, fee, accounts, sales):
    fk, rk = ("full", feed, fee), ("restart", feed, fee)
    full, restart = sales[fk], sales[rk]
    original, = accounts[fk]
    reset, = accounts[rk]
    opening = _check(original, full)
    reset_open = _check(reset, restart)
    prior = [r for r in full if r["exit"] < CUT]
    overlap = [r for r in full if r["entry"] >= CUT]
    if len(prior) + len(overlap) != len(full):
        raise ValueError("A held purchase crosses the restart boundary")
    continued_open = D(prior[-1]["settled"]) if prior else opening
    if D(original["cash"]) - continued_open != _total(overlap):
        raise ValueError("Overlap opening amount mismatch")
    comparison = _compare(overlap, restart)
    if not comparison["changes"] and any(
            D(a["settled"]) - D(b["settled"]) != continued_open - reset_open
            for a, b in zip(overlap, restart, strict=True)):
        raise ValueError("Identical trades did not preserve the balance difference")
    return dict(feed=feed, micro=int(fee), full_sales=len(full), prior_sales=len(prior), **comparison,
                full_start=str(opening), prior_net=str(_total(prior)),
                prior_gross=str(_total(prior, "gross")), prior_cost=str(_total(prior, "gross") - _total(prior)),
                full_at_restart=str(continued_open), restart_start=str(reset_open),
                full_overlap_gross=str(_total(overlap, "gross")),
                full_overlap_cost=str(_total(overlap, "gross") - _total(overlap)),
                full_overlap_net=str(_total(overlap)), restart_net=str(_total(restart)),
                restart_gross=str(D(reset["gross"])), restart_cost=str(D(reset["cost"])),
                full_end=original["cash"], restart_end=reset["cash"])


def proof():
    accounts, sales = _groups("source/Accounts.csv"), _groups("source/Sales.csv")
    return dict(full_start_utc=START, restart_start_utc=CUT, end_exclusive_utc=END,
                pairs=[_pair(feed, fee, accounts, sales) for feed, fee in PAIRS],
                note="Match entry UTC and asset within feed and fee. Economic duplicates match the decision, "
                     "exit, reason, extension, units, prices, debit, credit, net, gross and cap. "
                     "The continuing account retains prior gains. All four August–November periods lost "
                     "money before costs. Restarting repeated those sales and losses.")
