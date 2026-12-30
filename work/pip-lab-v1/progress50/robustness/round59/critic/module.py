"""PIP-424. Independent fixed-lot accounting from the PIP-418 input seal."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SEAL = "9afc6d36e7d1e3012ab175e609eb12aa3274c2aa9fa40e4123980bc93c3c26cd"
RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43", "r47",
         "r49", "r51", "r55")
PAIRS = tuple(product(("kucoin", "binance"), ("0", "200")))
DATES = tuple(s+"-01T00:00Z" for s in ("2025-08", "2025-12", "2026-04", "2026-08", "2026-12"))
A, B, C, D, END = DATES
SPAN = {"B": (B, C), "C": (C, D), "D": (D, END), "T": (B, END)}
MAX_CAP = F(62, 100)


def check(ok, info):
    if not ok:
        raise ValueError(info)


def dollars(q):
    n = q*10**12
    check(n.denominator == 1, ("dollar precision", q))
    whole, part = divmod(abs(int(n)), 10**12)
    return ("-" if n < 0 else "") + f"{whole}.{part:012d}"


def verified(name, pin):
    raw = (ROOT / name).read_bytes()
    check(sha256(raw).hexdigest() == pin, ("input seal", name))
    return raw


def originals():
    seal = json.loads(verified("robustness/round57/Seal.json", SEAL))
    pins = json.loads(verified("robustness/round57/Inputs.json", seal["Inputs.json"]))
    for rule in RULES:
        if rule == "daily":
            name = "source/Sales.csv"
            pin = pins[name]
        else:
            folder = "ideas/round" + rule[1:] + "/"
            agreement = folder + "Agreement.json"
            pin = json.loads(verified(agreement, pins[agreement]))["files"]["Sales.csv"]
            name = folder + "Sales.csv"
        groups = {pair: [] for pair in PAIRS}
        for r in csv.DictReader(StringIO(verified(name, pin).decode("ascii")), strict=True):
            if r["window"] != "full":
                continue
            if rule == "daily" and (r["mode"] != "daily" or r["signal"] != r["execution"]):
                continue
            feed = r["signal"] if rule == "daily" else r["feed"]
            groups[feed, r["micro"]].append(r)
        for pair, rows in groups.items():
            check(rows, ("missing full sales", rule, pair))
            yield "|".join((rule, *pair)), rows


def pnl(r):
    return F(r["credit"]) - F(r["debit"])


def verify_original(rows, lag):
    prior = ""
    for r in rows:
        d, e, x = (r[k] for k in ("decision", "entry", "exit"))
        dt, et, xt = (datetime.fromisoformat(t) for t in (d, e, x))
        check(all(t.isoformat(timespec="minutes").replace("+00:00", "Z") == s and s.endswith(":00Z")
                  for t, s in ((dt, d), (et, e), (xt, x))), ("UTC", d))
        check(A <= d and prior < d < e <= x < END and et-dt == timedelta(hours=lag)
              and r["symbol"] and F(r["units"]) > 0 and F(r["net"]) == pnl(r),
              ("unsupported row", d))
        prior = x


def prior_leaders(rows):
    """Consume original settlements once, only as each training window closes."""
    seen, leaders = 0, {}
    for boundary in (B, C, D):
        scores = Counter()
        while seen < len(rows) and rows[seen]["exit"] < boundary:
            r = rows[seen]
            scores[r["symbol"]] += pnl(r)
            seen += 1
        leaders[boundary] = min((s for s in scores if scores[s] > 0),
                                key=lambda s: (-scores[s], s), default="")
    return leaders


def retained(rows, leaders):
    keep = []
    for r in rows:
        d = r["decision"]
        block = D if d >= D else C if d >= C else B if d >= B else A
        if block == A or leaders[block] != r["symbol"]:
            keep.append(r)
    return keep


def check_cash(rows, key, original):
    # Decisions are strictly after the last exit, so no competing commitment is possible.
    cash = F(8)
    previous = ""
    for r in rows:
        d = r["decision"]
        check(previous < d, ("overlap", key, d))
        debit, credit = F(r["debit"]), F(r["credit"])
        cap = min(MAX_CAP, cash / 10)
        check(0 < debit <= cap and cap == F(r["cap"]),
              ("unsupported cap", key, d, cash, debit, cap))
        cash -= debit
        check(cash >= 0 and credit >= 0, ("funding", key, d))
        cash += credit
        if original:
            check(cash == F(r["settled"]), ("settlement", key, d))
        previous = r["exit"]
    return cash


def best(rows):
    winners = (r for r in rows if pnl(r) > 0)
    return min(winners, key=lambda r: (-pnl(r), r["exit"]), default=None)


def metrics(rows):
    net = sum((pnl(r) for r in rows), F(0))
    winner = best(rows)
    return dollars(net), dollars(net - (pnl(winner) if winner else 0))


def report(rows, key, original):
    final = check_cash(rows, key, original)
    out = {}
    for label, (start, end) in SPAN.items():
        sold = [r for r in rows if start <= r["exit"] < end]
        net, less_sale = metrics(sold)
        eligible_net, eligible_less = metrics([r for r in sold if r["decision"] >= B])
        # Reconcile spendable cash with cumulative settlements at the exclusive boundary.
        free = F(8) + sum(F(r["credit"]) for r in rows if r["exit"] < end)
        free -= sum(F(r["debit"]) for r in rows if r["entry"] < end)
        held = sum(F(r["debit"]) for r in rows if r["entry"] < end <= r["exit"])
        balance = F(8) + sum(pnl(r) for r in rows if r["exit"] < end)
        check(free + held == balance and (end < END or final == balance),
              ("boundary", key, label))
        out[label] = dict(sales=len(sold), net=net, less_sale=less_sale,
                          end_cash=dollars(balance), eligible_net=eligible_net, eligible_less=eligible_less)
    return out


def analyze():
    out = {}
    for key, rows in originals():
        verify_original(rows, 2 if key.startswith("r51|") else 1)
        control = report(rows, key, True)
        kept = retained(rows, prior_leaders(rows))
        out[key] = dict(control=control, skip=report(kept, key, False))
    check(len(out) == 52, "case coverage")
    return out
