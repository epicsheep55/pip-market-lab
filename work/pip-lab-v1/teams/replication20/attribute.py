"""PIP-161. Attribute daily and realized changes without forcing year-end sales."""

import csv
import hashlib
import io
import json
import sys
from datetime import date, timedelta
from decimal import Decimal
from itertools import groupby
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT.parent / "vibe_cross"
LOCK = "9ec7d6df568ec5338e79d04d8c78d505faa6524e9297ad7feb755df2ab6844fc"
INITIAL = 8_000_000
CASES = {"standard": (20, 3100), "stress": (50, 6200)}
RULES = ("sma", "hold")


def require(test, msg):
    if not test:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def records(blob):
    return list(csv.DictReader(io.StringIO(blob.decode("utf-8-sig"))))


def read():
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    lock = (ROOT / "Freeze.json").read_bytes()
    require(digest(lock) == LOCK, "Altered precommit")
    config = json.loads(lock)
    require(config["plan_sha256"] == digest((ROOT / "Plan.md").read_bytes()), "Changed plan")
    raw = {name: (PRIOR / name).read_bytes() for name in config["PIP-153"]}
    require({k: digest(v) for k, v in raw.items()} == config["PIP-153"], "Changed PIP-153 input")
    released = json.loads(raw["Release.json"])["files"]
    for k in ("Daily.csv", "Prices.csv", "Trades.csv", "Summary.json"):
        require(released[k] == digest(raw[k]), "Recheck prior release " + k)
    prices = records(raw["Prices.csv"])
    require(len(prices) == 1126, "Withhold if any missing or additional candles")
    for i, row in enumerate(prices):
        d = date(2023, 11, 1) + timedelta(days=i)
        require(row["date"] == str(d), f"Missing, duplicate or out of order at {d}")
        o, h, lo, c = (Decimal(row[key]) for key in ("open", "high", "low", "close"))
        require(0 < lo <= min(o, c) <= max(o, c) <= h, f"Unusable prices for {d}")
    clock = {k: (ROOT / "common_clock" / k).read_bytes() for k in ("Daily.csv", "Trades.csv")}
    return raw, prices[61:], clock


def per_path(rows, case, rule):
    return [row for row in rows if row["case"] == case and row["rule"] == rule]


def audit_daily(rows, trades, historic, prices, case, rule):
    """Check sale credits, scheduled signals, cash reservation and every open mark."""
    require(len(prices) == len(rows) == len(historic) == 1065, "Incomplete calendar")
    entries = {row["entry_date"]: row for row in trades}
    exits = {row["exit_date"]: row for row in trades}
    require(len(entries) == len(exits) == len(trades), "Repeated lot")
    require(all(a["exit_date"] < b["entry_date"] for a, b in zip(trades, trades[1:])), "Overlapping lots")
    bp, fixed = CASES[case]
    settled, current = INITIAL, None
    rate = Decimal(10_000 - bp)**2 / 100_000_000

    def value(sale, buy):
        return int(620_000 * sale * rate / buy) - 620_000 - 2 * fixed

    for r, old, p in zip(rows, historic, prices, strict=True):
        d = p["date"]
        require(d == old["date"] == r["date"], "Misaligned day")
        require(r["signal"] == old["signal"], "Signal shift " + d)
        carried = current is not None
        wanted = (r["signal"] == "up") if rule == "sma" else d == "2024-01-01"
        denied = wanted and not carried and 620_000 + fixed * 2 > min(settled // 10, 820_000)
        require(int(r["denied"]) == denied and int(r["blocked"]) == (wanted and carried), "Missed buy " + d)
        require(int(r["entry"]) == (d in entries) == (wanted and not denied and not carried), "Wrong entry " + d)
        if d in entries:
            current = Decimal(p["open"])
            t = entries[d]
            require(current == Decimal(t["entry_price"]) and int(t["balance_before"]) == settled, "Entry " + d)
        require(int(r["exposed"]) == (current is not None), "Exposure " + d)
        if d in exits:
            t = exits[d]
            require(current is not None and current == Decimal(t["entry_price"]), "No open inventory " + d)
            require(r["exit"] == t["reason"], "Sale label " + d)
            realized = value(Decimal(t["exit_price"]), current)
            require(realized == int(t["net"]), "Wrong proceeds " + d)
            settled += realized
            require(int(t["balance_after"]) == settled, "Wrong settlement " + d)
            current = None
        else:
            require(r["exit"] == "none", "Unrecorded sale " + d)
        mark = 0 if current is None else value(Decimal(p["close"]), current)
        reserve = 0 if current is None else 620_000 + 2 * fixed
        require(int(r["equity"]) == settled + mark and int(r["settled"]) == settled, "Value mismatch " + d)
        require(int(r["held_at_close"]) == (current is not None), "Carry mismatch " + d)
        require(int(r["free_cash"]) == settled - reserve >= 0, "Reservation error " + d)
    require(current is None and sum(int(r["entry"]) for r in rows) == len(trades), "Unresolved lot")


def calendar(rows, width):
    start_equity = start_settled = INITIAL
    carried = 0
    result = []
    for key, group in groupby(rows, key=lambda r: r["date"][:width]):
        days = list(group)
        a, b = days[0], days[-1]
        equity, settled = int(b["equity"]), int(b["settled"])
        sales = sum(d["exit"] != "none" for d in days)
        entries = sum(int(d["entry"]) for d in days)
        outgoing = int(b["held_at_close"])
        require(carried + entries - sales == outgoing, "Open lot mismatch across " + key)
        result.append(dict(
            case=a["case"], rule=a["rule"], period=key, first=a["date"], last=b["date"],
            opening_equity=start_equity, closing_equity=equity, opening_settled=start_settled,
            closing_settled=settled, equity_change=equity - start_equity,
            settled_change=settled - start_settled, sales=sales, entries=entries,
            days_exposed=sum(int(d["exposed"]) for d in days), carried_in=carried, carried_out=outgoing))
        start_equity, start_settled, carried = equity, settled, outgoing
    return result


def compare_to_resets(trades, old):
    fields = ("entry_date", "exit_date", "reason", "net")
    prior = {r["entry_date"]: {k: r[k] if k != "net" else int(r[k]) for k in fields} for r in old}
    now = {r["entry_date"]: {k: r[k] if k != "net" else int(r[k]) for k in fields} for r in trades}
    changed = [{"reset": prior.get(day), "continuous": now.get(day)} for day in sorted(set(now) | set(prior))
               if now.get(day) != prior.get(day)]
    before = sum(t["net"] for t in prior.values())
    after = sum(t["net"] for t in now.values())
    return dict(common_entries=len(set(prior) & set(now)),
                unchanged_sales=sum(t == now.get(d) for d, t in prior.items()),
                reset_sales=len(prior), continuous_sales=len(now), reset_sum=before,
                continuous_net=after, difference=after - before, changes=changed)


def signs(rows, field):
    return {"positive": sum(r[field] > 0 for r in rows), "negative": sum(r[field] < 0 for r in rows),
            "zero": sum(r[field] == 0 for r in rows)}


def run():
    raw, prices, clock = read()
    daily, sales = records(clock["Daily.csv"]), records(clock["Trades.csv"])
    history, old_sales = records(raw["Daily.csv"]), records(raw["Trades.csv"])
    require(len(daily) == len(history) == 4260, "Unaccounted rows")
    out = {"unit": "microdollars", "freeze_sha256": LOCK,
           "common_clock_sha256": {k: digest(v) for k, v in clock.items()},
           "days": len(prices), "missing_days": 0, "annual_prior_known": True,
           "unseen_observations": 0, "assets": ["BTCUSDT"], "cases": {}}
    periods = []
    for case in CASES:
        scoped = out["cases"][case] = {}
        for rule in RULES:
            rows = per_path(daily, case, rule)
            trades = per_path(sales, case, rule)
            historic = per_path(history, case, rule)
            old = per_path(old_sales, case, rule)
            audit_daily(rows, trades, historic, prices, case, rule)
            months, years = calendar(rows, 7), calendar(rows, 4)
            require(len(months) == 35 and len(years) == 3, "Wrong month or year count")
            periods += months + years
            net = sum(int(r["net"]) for r in trades)
            for yr in years:
                in_year = [m for m in months if m["period"].startswith(yr["period"])]
                for field in ("equity_change", "settled_change", "entries", "sales", "days_exposed"):
                    require(yr[field] == sum(m[field] for m in in_year), "Month attribution " + field)
                realized = sum(int(t["net"]) for t in trades if t["exit_date"].startswith(yr["period"]))
                require(realized == yr["settled_change"], "Realization year mismatch")
            for field in ("equity_change", "settled_change"):
                require(sum(r[field] for r in years) == net, "Unexplained terminal difference")
            best = max(0, max(int(t["net"]) for t in trades))
            scoped[rule] = {
                "net": net, "ending": INITIAL + net, "expenses": sum(int(t["cost"]) for t in trades),
                "sales": len(trades), "best_gain_removed_net": net - best, "best_net_gain": best,
                "by_month": {f: signs(months, f) for f in ("equity_change", "settled_change")},
                "yearly": [
                    {"period": y["period"], "mark": y["equity_change"], "realized": y["settled_change"],
                     "sales": y["sales"], "short_of_100": max(100 - y["sales"], 0) if rule == "sma" else None,
                     "ex_mark": net - y["equity_change"], "ex_realized": net - y["settled_change"]} for y in years],
                "reset_comparison": compare_to_resets(trades, old),
                "short_of_100": max(100 - len(trades), 0) if rule == "sma" else None,
                "open_at_final_close": years[-1]["carried_out"],
                "days_exposed": sum(y["days_exposed"] for y in years),
                "minimum_free_cash": min(int(d["free_cash"]) for d in rows),
                "unpriced_sales": 0, "overlaps": 0,
                "denied": sum(int(d["denied"]) for d in rows),
                "blocked": sum(int(d["blocked"]) for d in rows),
                "below_reference_entries": sum(int(t["below_min_buy"]) for t in trades),
                "below_reference_sales": sum(int(t["below_min_sale"]) for t in trades)}
        x, p = scoped["sma"], scoped["hold"]
        scoped["relative_to_hold"] = x["net"] - p["net"]
        scoped["without_best_relative_to_hold"] = x["best_gain_removed_net"] - p["net"]
        scoped["positive_mark_each_period"] = all(y["mark"] > 0 for y in x["yearly"])
    normal, stress = (out["cases"][k] for k in CASES)
    out["checks"] = dict(
        standard_beats_cash=normal["sma"]["net"] > 0, standard_beats_hold=normal["relative_to_hold"] > 0,
        standard_without_best_beats_both=normal["sma"]["best_gain_removed_net"] > max(0, normal["hold"]["net"]),
        stress_profitable=stress["sma"]["net"] > 0,
        standard_and_stress_positive_each_period=all(c["positive_mark_each_period"] for c in (normal, stress)),
        hundred_closed=normal["sma"]["sales"] >= 100,
        hundred_each_period=all(y["sales"] >= 100 for y in normal["sma"]["yearly"]),
        complete=all(c["sma"]["unpriced_sales"] == 0 for c in (normal, stress)),
        fits_prior_reference=not normal["sma"]["below_reference_entries"] and not normal["sma"]["below_reference_sales"],
        executable_minimum_verified=False, unseen_evidence=False, multiple_independent_markets=False)
    out["passes"] = all(out["checks"].values())
    f = io.StringIO(newline="")
    writer = csv.DictWriter(f, fieldnames=list(periods[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(periods)
    return {"Periods.csv": f.getvalue().encode(), "Summary.json": (json.dumps(out, indent=2) + "\n").encode()}


if __name__ == "__main__":
    require(sys.argv[1:] in (["check"], ["make"]), "Use make or check")
    for name, blob in run().items():
        path = ROOT / name
        if sys.argv[1] == "make" and not path.exists():
            path.write_bytes(blob)
        require(path.read_bytes() == blob, "Account attribution differs from " + name)
        print(name, digest(blob))
