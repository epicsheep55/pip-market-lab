"""Trace pre-existing nominations to purchases. No strategy or price inputs."""
from collections import Counter
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
import hashlib
import io
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]
NAMES = "BNB BTC ETH SOL TAO XRP ZEC".split()
RULES = ("original", "robustness/omit_jump", "costs/impulse")
FROZEN = {
    "all": (
        "3fb75abb07f17a36e1e11271a20682714d2c054abcba83315323d19529cd5465",
        "3814b6fac5de9d28fcdeae803096a2b4c3493d486bf0cd7fc7a34af9d32bd15f",
        "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925",
    ),
    "early": (
        "fba2bfc1b57aabf26a9a5bba1c31ea567ca9cae62e24988ce18866b8b22b68d4",
        "43f5fc581d870d7dcf612b11880f4a632931c9015affab4886cd8ce6d0a4f408",
        "b0b6ecceba31fa2cdeefca60629721338690fbbcb1b4e845b187c2ccb8040f8a",
    ),
}
BOUNDS = {"all": ("2025-08-01", "2026-12-28"), "early": ("2024-07-08", "2025-07-25")}
H = timedelta(hours=1)


def read(period, idx):
    folder = STUDY / "transfer" if period == "early" else STUDY
    file = ("Nominations.csv", "Accounts.csv", "Sales.csv")[idx]
    path = folder / file
    with path.open("rb") as f:
        assert hashlib.file_digest(f, "sha256").hexdigest() == FROZEN[period][idx]
    with path.open(encoding="ascii", newline="") as f:
        for r in csv.DictReader(f):
            if r["rule"] not in RULES or r.get("micro", "0") != "0":
                continue
            if r.get("period", r.get("span", "all")) == period:
                yield r


def pct(n, d):
    return f"{D(n) * 100 / d:.4f}" if d else ""


def shares(group, stage):
    amounts = {k: D(row[stage]) for k, row in group.items()}
    total = sum(amounts.values())
    return {k: x * 100 / total for k, x in amounts.items()}


def trace(period):
    start, stop = (datetime.fromisoformat(d + "T00:00Z") for d in BOUNDS[period])
    picks = {rule: [] for rule in RULES}
    for r in read(period, 0):
        pick = r["symbol"]
        assert pick in ("", *NAMES)
        group = picks[r["rule"]]
        assert datetime.fromisoformat(r["decision_utc"]) == start + len(group) * 6 * H
        group.append(pick)
    for rule in RULES:
        assert len(picks[rule]) == (stop-start) // (6 * H)
        assert all(p in ("", original)
                   for p, original in zip(picks[rule], picks["original"], strict=True))
    sections = list(read(period, 1))
    assert len(sections) == 3 and {r["rule"] for r in sections} == set(RULES)
    sales = {rule: {} for rule in RULES}
    for r in read(period, 2):
        d, entry, exit_time = map(datetime.fromisoformat, (r["decision"], r["entry"], r["exit"]))
        assert start <= d and d + H == entry <= exit_time <= d + 25 * H < stop
        assert D(".42") <= D(r["debit"]) <= D(".62")
        assert d not in sales[r["rule"]]
        sales[r["rule"]][d] = (r["symbol"], exit_time, D(r["debit"]))

    tokens, accounts = [], []
    for rule in RULES:
        account, = (r for r in sections if r["rule"] == rule)
        assert int(account["missing"]) == int(account["unresolved"]) == 0
        counts = {k: Counter() for k in NAMES}
        occupied_until = start - H
        for i, ticker in enumerate(picks[rule]):
            d = start + i * 6 * H
            if not ticker:
                continue
            row = counts[ticker]
            row["picks"] += 1
            if d <= occupied_until:
                row["busy"] += 1
            elif d + 25 * H >= stop:
                row["late"] += 1
            else:
                row["sized"] += 1
                if d in sales[rule]:
                    bought, occupied_until, debit = sales[rule].pop(d)
                    assert bought == ticker
                    row["bought"] += 1
                    row["debit"] += debit
                else:
                    row["failed"] += 1
        assert not sales[rule]
        fields = ("picks", "busy", "late", "sized", "failed", "bought", "debit")
        totals = {k: sum(row[k] for row in counts.values()) for k in fields}
        assert len(picks[rule]) - totals["picks"] == int(account["no_signal"])
        for field, key in (("busy", "busy"), ("late", "too_late"), ("bought", "sales"),
                           ("failed", "size_fail")):
            assert totals[field] == int(account[key])
        weights = {key: shares(counts, key) for key in ("picks", "sized", "bought", "debit")}
        summary = dict(period=period, rule=rule, reviews=len(picks[rule]),
                       no_signal=int(account["no_signal"]), **totals)
        for stage, vals in weights.items():
            summary[stage + "_leader"] = "/".join(k for k, x in vals.items() if x == max(vals.values()))
            summary[stage + "_leader_pct"] = f"{max(vals.values()):.4f}"
            summary[stage + "_hhi"] = f"{sum(x*x for x in vals.values()):.2f}"
        accounts.append(summary)
        for ticker, row in counts.items():
            assert row["picks"] == row["busy"] + row["late"] + row["sized"]
            assert row["sized"] == row["failed"] + row["bought"]
            result = dict(period=period, rule=rule, symbol=ticker, **{k: row[k] for k in fields})
            for stage, vals in weights.items():
                result[stage + "_share_pct"] = f"{vals[ticker]:.4f}"
            result["bought_per_pick_pct"] = pct(row["bought"], row["picks"])
            result["bought_per_sized_pct"] = pct(row["bought"], row["sized"])
            result["timing_change_pp"] = f"{weights['sized'][ticker] - weights['picks'][ticker]:.4f}"
            result["sizing_change_pp"] = f"{weights['bought'][ticker] - weights['sized'][ticker]:.4f}"
            tokens.append(result)
    return tokens, accounts


def output(name, records):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(records[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(records)
    data = buf.getvalue().encode("ascii")
    path = HERE / name
    if sys.argv[1:] == ["--record"]:
        with path.open("xb") as f:
            f.write(data)
    assert path.read_bytes() == data
    print(name, len(records), "records verified")


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled.")
    rows, overview = [], []
    for span in BOUNDS:
        a, b = trace(span)
        rows.extend(a)
        overview.extend(b)
    output("ByAsset.csv", rows)
    output("Stages.csv", overview)
