"""Offline arithmetic for public Jev Pulse paper-contest records, 2026-10-05/07."""
import csv
import hashlib
import json
from datetime import datetime, UTC
from decimal import Decimal as D
from pathlib import Path


ROOT = Path(__file__).resolve().parent
FILES = {
    "Oct05.csv": "f530e1a2673a245bef865b8d090d6fc9e806a770e38f171f57d68cdeab304068",
    "Oct06.csv": "49791e3596f90411d858ae50391e30f8477adb8cf6f8e58a55a31eb0b773327d",
    "Oct05Fills.csv": "94a68b82510d98dfccdf2c2d3a8b7465e2634ccfde1852cfd1758d8ea2bb8d77",
}
RATES = {"maker": D("0.0002"), "taker": D("0.0006")}
REPORT = D("0.000000001")
METALS = {"XAUUSDT", "XAGUSDT"}
START = 1791187163150
MID = int(datetime(2026, 10, 5, 13, 25, tzinfo=UTC).timestamp()) * 1000


def read(name):
    path = ROOT / name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == FILES[name]
    with path.open(encoding="ascii") as src:
        rows = list(csv.DictReader(src))
    stamps = [int(row["ts_ms"]) for row in rows]
    assert stamps == sorted(stamps)
    return rows


def close(expected, actual):
    assert abs(D(expected)-D(actual)) < REPORT, (expected, actual)


def validate(trips):
    keys = set()
    for row in trips:
        kin = row["symbol"], row["opened_ms"], row["ts_ms"]
        assert kin not in keys and int(row["opened_ms"]) < int(row["ts_ms"])
        keys.add(kin)
        q, e, x, funding = [D(row[k]) for k in ("qty", "entry", "exit", "funding")]
        assert min(q, e, x) > 0
        sign = {"long": 1, "short": -1}[row["side"]]
        gross = q * (x-e) * sign
        entry_fee = q * e * RATES[row["entry_liq"]]
        exit_fee = q * x * RATES[row["exit_liq"]]
        list_fee = entry_fee + exit_fee
        close(gross, row["gross"])
        close(entry_fee / 2, row["fee_open_net"])
        close(exit_fee / 2, row["fee_close_net"])
        close(list_fee, row["fee_full"])
        close(list_fee / 2, row["rebate"])
        close(gross - list_fee/2 - funding, row["pnl"])
        row["calc"] = gross - list_fee / 2 - funding
        row["full"] = list_fee
        row["gross_calc"] = gross


def show(n):
    return format(D(n).quantize(REPORT), "f")


def stats(rows):
    assert rows
    net = sum(row["calc"] for row in rows)
    fees = sum(row["full"] for row in rows) / 2
    return dict(round_trips=len(rows), wins=sum(r["calc"] > 0 for r in rows),
                losses=sum(r["calc"] < 0 for r in rows),
                gross=show(sum(r["gross_calc"] for r in rows)),
                net_fees=show(fees), signed_funding_subtracted=show(sum(D(r["funding"]) for r in rows)),
                after_rebate=show(net), no_rebate=show(net - fees),
                without_best=show(net - max(D(0), max(r["calc"] for r in rows))))


def detail(rows):
    groups = {"all": stats(rows)}
    for field in ("symbol", "exit_kind", "side"):
        for value in sorted({r[field] for r in rows}):
            groups[value] = stats([r for r in rows if r[field] == value])
    crypto = [r for r in rows if r["symbol"] not in METALS]
    groups["crypto"] = stats(crypto)
    groups["metals"] = stats([r for r in rows if r["symbol"] in METALS])
    for direction in ("long","short"):
        subset = [r for r in crypto if r["side"] == direction]
        if subset:
            groups["crypto_"+direction] = stats(subset)
    return groups


def reconcile(trips, fills):
    # The published five remaining entries have fees but no matching sale.
    unmatched = {}
    for row in fills:
        key = row["symbol"], int(row["ts_ms"]), row["side"]
        assert key not in unmatched and key[1] >= START
        price, units = D(row["px"]), D(row["qty"])
        fee = price * units * RATES[row["liq"]]
        close(fee, row["fee_full"])
        close(fee/2, row["rebate"])
        close(fee/2, row["fee_net"])
        unmatched[key] = row
    for row in trips:
        op, cl = ("buy", "sell") if row["side"] == "long" else ("sell", "buy")
        for column, stamp, side, reason in (
            ("entry", "opened_ms", op, "jev_entry"),
            ("exit","ts_ms",cl,row["exit_kind"])
        ):
            fill = unmatched.pop((row["symbol"], int(row[stamp]), side))
            assert fill["liq"] == row[column+"_liq"] and fill["reason"] == reason
            close(fill["qty"], row["qty"])
            close(fill["px"], row[column])
    assert all(row["reason"] == "jev_entry" for row in unmatched.values())
    open_fees = sum(D(x["fee_net"]) for x in unmatched.values())
    total_fees = sum(D(x["fee_net"]) for x in fills)
    net_closed = sum(r["calc"] for r in trips)
    cash_change = net_closed - open_fees
    close(total_fees, open_fees + sum(trip["full"] for trip in trips)/2)
    return dict(fills=len(fills), matched=2*len(trips), open=len(unmatched),
                open_fees=show(open_fees), total_fees=show(total_fees),
                net_closed=show(net_closed), realized_after_all_entry_fees=show(cash_change),
                realized_if_no_rebate=show(cash_change-total_fees))


def check():
    initial, later = read("Oct05.csv"), read("Oct06.csv")
    raw = read("Oct05Fills.csv")
    assert (len(initial),len(later),len(raw)) == (38,137,81)
    validate(initial)
    validate(later)
    partial = [x for x in initial if int(x["ts_ms"]) <= MID]
    early = reconcile(partial,[x for x in raw if int(x["ts_ms"]) <= MID])
    export = reconcile(initial,raw)
    assert len(partial) == 31 and len(initial) == 38
    assert all(r["calc"] > 0 for r in partial) and initial[31]["calc"] < 0
    assert D(export["realized_after_all_entry_fees"]).quantize(D("0.0001")) == D("3.5331")
    # Mark is the publisher's rounded figure. No remaining position is priced here.
    published_change = D("10000.6087") - 10000
    export.update(marked_change_reported=str(published_change),
                  implied_unrealized=show(published_change-D(export["realized_after_all_entry_fees"])),
                  marked_without_rebate_same_marks=show(published_change-D(export["total_fees"])))
    return dict(October_5_1325_UTC=early, October_5_134919_UTC=export,
                first31=detail(partial), first38=detail(initial), last7=stats(initial[31:]),
                later137=detail(later))


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
