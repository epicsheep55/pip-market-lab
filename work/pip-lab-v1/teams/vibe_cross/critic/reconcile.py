"""Read-only comparison after both PIP-153 computations were sealed."""
import csv
from datetime import date, timedelta
from fractions import Fraction as F
from hashlib import sha256
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path
import sys
from zipfile import ZipFile

if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode
        and sys.flags.no_site and sys.version_info[:2] == (3, 12)):
    raise SystemExit("Use Python 3.12 -I -B -S")
here = Path(__file__).resolve().parent
lead = here.parent
digest = lambda path: sha256(path.read_bytes()).hexdigest()


def pinned(path, expected):
    assert digest(path) == expected, path
    return json.loads(path.read_bytes())


release = pinned(lead / "Release.json", "b243fd2109d660f588b629d6d55adffc9fc470bf5c14dc1ed075ce1df314d024")
mine = pinned(here / "Independent.json", "cfdcccd13948e039c8e85678ed0a9eb60092cf749181c4a95f9e5b7c04ad064b")
sources = pinned(lead / "Collection.json", "43795a08e4db9239bb8f64d84368e2158be67d7539f28de89d281a734647e143")
assert not sources["fallback"] and not sources["issue"] and len(sources["daily"]) == 37
for folder, record in ((here, mine), (lead, release)):
    for name, checksum in record["files"].items():
        assert digest(folder / name) == checksum, name
for name in ("Prices.csv", "Daily.csv", "Trades.csv"):
    assert (lead / name).read_bytes() == (here / name).read_bytes(), name


def rows(name):
    with (here / name).open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f))


# Verify the lead's daily archive against my independently aggregated hourly prices.
price_table = rows("Prices.csv")
day = date(2023, 11, 1)
prices = {}
for month, hashes in sorted(sources["daily"].items()):
    assert day.strftime("%Y-%m-%d") == month + "-01"
    archive = lead / "archive" / ("BTCUSDT-1d-" + month + ".zip")
    sidecar = archive.with_suffix(".zip.CHECKSUM")
    assert [digest(archive), digest(sidecar)] == hashes
    assert sidecar.read_text("ascii").split() == [hashes[0], archive.name]
    with ZipFile(BytesIO(archive.read_bytes())) as z:
        assert z.namelist() == [archive.with_suffix(".csv").name]
        assert z.infolist()[0].file_size < 65536
        with TextIOWrapper(z.open(z.infolist()[0]), encoding="ascii") as fh:
            for r in csv.reader(fh):
                assert day.strftime("%Y-%m") == month
                ticks = 86400 * (1000 if day.year < 2025 else 1000000)
                start = (day - date(1970, 1, 1)).days * ticks
                assert len(r) == 12 and int(r[0]) == start and int(r[6]) == start + ticks - 1
                assert int(r[8]) > 0 and all(F(r[i]) > 0 for i in (5, 7, 9, 10))
                rec = price_table[len(prices)]
                assert day.isoformat() == rec["date"]
                o, h, l, c = (F(rec[k]) for k in ("open", "high", "low", "close"))
                assert (o, h, l, c) == tuple(map(F, r[1:5]))
                assert 0 < l <= min(o, c) <= max(o, c) <= h
                prices[day.isoformat()] = o, c
                day += timedelta(days=1)
assert day == date(2026, 12, 1) and len(prices) == len(price_table) == 1126

summary = json.loads((lead / "Summary.json").read_bytes())
ledger = json.loads((lead / "Ledger.json").read_bytes())
assert summary["cash"] == mine["cash_control"] == 8000000
key = lambda row: (int(row["year"]), row["case"], row["rule"])
ident = lambda row: (*key(row), row["entry_date"])
my_trades = {ident(r): r for r in rows("Trades.csv")}
assert len(my_trades) == len({ident(r) for r in ledger}) == len(ledger) == 30
history = {(key(r), r["date"]): int(r["settled"]) for r in rows("Daily.csv")}
assert len(history) == 4260
for trade in ledger:
    other = my_trades[ident(trade)]
    assert all(str(trade[k]) == v for k, v in other.items())
    fixed, bp = (3100, 20) if trade["case"] == "standard" else (6200, 50)
    buy = prices[trade["entry_date"]][0]
    sale = prices[trade["exit_date"]][trade["reason"] == "end"]
    if trade["reason"] == "stop":
        sale = buy * F(17, 20)
    assert buy == F(trade["entry_px"]) and sale == F(trade["exit_px"])
    gross = 620000 * sale / buy
    paid = int(gross * F(10000 - bp, 10000) ** 2)
    assert paid == trade["proceeds"] and int(gross) - 620000 == trade["gross"]
    assert paid - 2 * fixed - 620000 == trade["net"]
    assert int(gross) - paid + 2 * fixed == trade["cost"]
    assert (gross < 5000000) == trade["below_min_sale"]
    assert (gross < 527000) == trade["below_15_price"]
    assert (trade["net"] < -93000) == trade["below_15_net"]
    assert trade["ending"] == history[key(trade), trade["exit_date"]]

paths = {key(r): r for r in mine["paths"]}
assert len(paths) == len({key(r) for r in summary["windows"]}) == 12
for row in summary["windows"]:
    other = paths[key(row)]
    for k in ("up", "down", "closed", "exits", "losses", "wins", "ties", "missing_exits",
              "net", "net_without_best"):
        assert other[k] == row[k], (key(row), k)
    pairs = dict(best_gain="best_positive", net_breach="beyond_stop_net", denied="budget_denied",
                 below_min_buys="below_minimum_entries", below_min_sales="below_minimum_sales",
                 gross="gain_before_friction", held_at_close_days="held_at_close",
                 exposed_days="any_position_days", days="n_days", ending="settled", buys="closed")
    for a, b in pairs.items():
        assert row[a] == other[b], (key(row), a, b)
    assert row["fixed"] * 2 * row["closed"] == other["fixed"]
    assert row["cost"] == other["fixed"] + other["proportional_and_rounding"]
    assert row["price_breach"] == sum(r["below_15_price"] for r in ledger if key(r) == key(row))
    assert row["basis_points"] == (20 if row["case"] == "standard" else 50)
    a, b = row["max_drawdown"], other["max_drawdown"]
    assert a["peak_day"] == b["peak"] and a["trough_day"] == b["trough"]
    assert a["peak"] == b["peak_cash"] and a["trough"] == b["trough_cash"]
    assert a["recovery"] == b["recovery"]
    assert abs(F(str(a["signed_percent"])) - 100 * F(b["exact"])) <= F(1, 200000000)
for year in (2024, 2025, 2026):
    rule = paths[year, "standard", "sma"]
    held = paths[year, "standard", "hold"]
    stress = paths[year, "stress", "sma"]
    tests = dict(beats_cash=rule["net"] > 0, beats_hold=rule["net"] > held["net"],
                 complete=not (rule["missing_exits"] or stress["missing_exits"] or mine["missing_bars"]),
                 fits_observed_minimum=not (rule["below_minimum_entries"] or rule["below_minimum_sales"]),
                 hundred=rule["closed"] >= 100, removed_beats_both=rule["net_without_best"] > max(0, held["net"]),
                 stress_positive=stress["net"] > 0)
    assert summary["criteria"][str(year)] == tests and not all(tests.values())
print("Matched 37 published daily archives to hourly reconstruction, 1126 days, 4260 daily states,")
print("30 ledger entries, 12 drawdown and cost summaries, and all three period decisions.")
