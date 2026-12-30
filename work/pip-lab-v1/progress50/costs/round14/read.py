"""One saved public study table only. No requests, market histories or simulation."""
import csv
import hashlib
import io
import sys
from collections import defaultdict
from decimal import Decimal as D
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "router_clock"
ASSETS = ("JUP", "PYTH", "RAY")
KINDS = ("minimum", "expected")
STARTS = {1: range(21), 3: range(19), 20: (1,)}
BUY, FEE, CENT = 620000, 6200, 10000


def write(name, rows):
    with (HERE / name).open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read(stem):
    data = (SOURCE / (stem + ".csv")).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if stem == "Preview-22":
        assert digest == "e8488fa2da0d1534d16a1ba157afa22e2d9f6f8304e8694dee912e072241e5bd"
    print(stem, digest)
    pairs, starts, choices, controls = defaultdict(dict), {}, {}, set()
    nets = completed = 0
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig")), strict=True):
        h, s, e = (int(row[k]) for k in ("delay", "start", "end"))
        asset, lot, out = (row[k] for k in ("asset", "units", "proceeds"))
        assert s in STARTS[h] and e == s + h and lot in KINDS and out in KINDS
        if asset == "WSOL":
            assert (h, s, lot, out) not in controls
            controls.add((h, s, lot, out))
            continue
        assert asset in ASSETS
        assert row["decision_available"] == str(bool(row["choice"]))
        assert row["selected"] == str(row["choice"] == asset)
        assert choices.setdefault(s, row["choice"]) == row["choice"]
        assert s or not row["choice"]
        assert row["choice"] in ("", *ASSETS)
        lot_id = (s, asset, lot)
        buy = (row["acquired"], row["original_cost"])
        assert starts.setdefault(lot_id, buy) == buy
        if row["buy"] == "ok":
            assert int(row["acquired"]) > 0 and int(row["original_cost"]) == BUY
        else:
            assert buy == ("", "")
        now, later = row["immediate_received"], row["delayed_received"]
        assert bool(now) == (row["immediate"] == "ok")
        assert bool(later) == (row["delayed"] == "ok") == bool(row["standard"])
        if later:
            assert int(later) - BUY - FEE == int(row["standard"])
            nets += 1
        assert bool(now and later) == (row["summary"] == "complete") == bool(row["change"])
        if now and later:
            assert int(later) - int(now) == int(row["change"])
            assert int(row["buy_to_sell_ms"]) - int(row["immediate_ms"]) == int(row["sale_to_sale_ms"]) > 0
            completed += 1
        pair = pairs[h, s, asset, lot]
        assert out not in pair
        pair[out] = row
    assert len(controls) == 164
    assert set(pairs) == {(h, s, asset, lot) for h in STARTS for s, asset, lot in product(STARTS[h], ASSETS, KINDS)}
    different = {"proceeds", "immediate_received", "delayed_received", "change", "standard", "base", "high", "failure"}
    gaps = []
    for (h, s, asset, lot), pair in sorted(pairs.items()):
        a, b = (pair[k] for k in KINDS)
        assert len(pair) == 2
        assert all(a[k] == b[k] for k in a.keys() - different)
        if a["acquired"]:
            assert int(pairs[h, s, asset, "minimum"]["minimum"]["acquired"]) <= int(
                pairs[h, s, asset, "expected"]["minimum"]["acquired"])
        for key in ("immediate_received", "delayed_received"):
            assert bool(a[key]) == bool(b[key])
            if a[key]:
                assert int(a[key]) <= int(b[key])
        if a["summary"] != "complete":
            gaps.append(dict(hours=h, start=s, asset=asset, lot=lot, reason=a["summary"],
                             decision_window=int(s != 0), selected=a["selected"]))
    assert completed == (len(pairs) - len(gaps)) * 2
    assert all((pairs[h, s, asset, "minimum"]["minimum"]["summary"] == "complete")
               == (pairs[h, s, asset, "expected"]["minimum"]["summary"] == "complete")
               for h in STARTS for s in STARTS[h] for asset in ASSETS)
    print("Control rows excluded", len(controls), "paired outputs", len(pairs),
          "standard nets checked", nets, "complete output rows", completed, "unmatched pairs", len(gaps))
    write(stem + "-gaps.csv", gaps)
    return pairs, choices


def summarize(stem, pairs, choices):
    results = []
    for h, subset, asset, lot, out in product(STARTS, ("coverage", "decision_window", "selected"), ("ALL", *ASSETS), KINDS, KINDS):
        window = [s for s in STARTS[h] if subset == "coverage" or s != 0]
        rows = [pair[out] for (delay, s, name, kind), pair in pairs.items()
                if h == delay and s in window and kind == lot and asset in ("ALL", name)
                and (subset != "selected" or choices[s] == name)]
        complete = [r for r in rows if r["summary"] == "complete"]
        n = len(complete)
        if asset == "ALL":
            expected = sum(bool(choices[s]) for s in window) if subset == "selected" else len(window) * len(ASSETS)
            assert len(rows) == expected
        now = [int(r["immediate_received"]) - BUY for r in complete]
        later = [int(r["delayed_received"]) - BUY for r in complete]
        delta = [int(r["change"]) for r in complete]
        net = [int(r["standard"]) for r in complete]
        assert sum(later) == sum(now) + sum(delta) == sum(net) + n * FEE
        def count(values, threshold=0):
            return sum(v > threshold for v in values)
        def mean(total):
            return format(D(total) / (n * CENT), ".8f") if n else ""
        result = dict(hours=h, subset=subset, asset=asset, lot=lot, sale=out,
                      slots=len(window), ranked=sum(bool(choices[s]) for s in window),
                      cases=len(rows), complete=n, missing=len(rows)-n,
                      now_before=count(now), now_after=count(now, FEE), now_rescued=count(now)-count(now, FEE),
                      delayed_before=count(later), delayed_after=count(net), delayed_rescued=count(later)-count(net),
                      wait_improved=count(delta), wait_tied=delta.count(0), wait_worse=n-count(delta)-delta.count(0),
                      mean_immediate_shortfall_cents=mean(-sum(now)), mean_wait_change_cents=mean(sum(delta)),
                      mean_delayed_net_cents=mean(sum(net)))
        results.append(result)
    write(stem + "-summary.csv", results)
    for r in results:
        if r["asset"] == "ALL" and r["sale"] == r["lot"]:
            print(r["hours"], r["subset"], r["lot"], r["complete"], "/", r["cases"],
                  "delayed gains", r["delayed_before"], r["delayed_after"], "mean wait", r["mean_wait_change_cents"])


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    name, = sys.argv[1:]
    assert name in ("Preview-22", "Final-22")
    summarize(name, *read(name))
