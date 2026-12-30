"""Build anonymous reconciliation tables from sealed results. No archive access."""
from collections import Counter
import csv
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay
import moves

PROOF = "0ce9ba555bd99b81903089481b15832c502375b63f1df09ffea469508d67b57e"
METHODS = ("activity", "pressure")
REFERENCES = {"opening-original": "00:10:05", "opening-shifted": "00:33:05",
              "late-original": "23:20:05", "late-shifted": "23:43:05"}
FACE, CASH = 620_000, 8_000_000


def read(name):
    return json.loads((HERE / name).read_bytes())


def dollars(value):
    if value is None:
        return ""
    assert type(value) is int
    return ("-" if value < 0 else "") + f"{abs(value)//1_000_000}.{abs(value)%1_000_000:06d}"


def table(items):
    fields = list(items[0])
    result = StringIO(newline="")
    writer = csv.DictWriter(result, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in items:
        assert list(row) == fields
        writer.writerow({key: dollars(v) if key.endswith("_usd") else v for key, v in row.items()})
    return result.getvalue().encode("utf-8")


def load():
    assert replay.seal() == PROOF
    periods = {}
    for sample in ("opening", "late"):
        report = read(sample+".json")
        assert report["seal"] == PROOF and report["archive_labels_matched"]
        for label, result in report["periods"].items():
            assert result["original_ledger_reproduced"]
            gate = result["admission"]
            assert result["admitted"] == 0 and result["cash"] == CASH
            assert not gate["minimum_fits"] and not gate["ticket_fits"]
            assert gate["minimum_required"] > gate["allowance"] == 800_000
            assert gate["stop_possible"]["reuse"] and not any(
                v for k, v in gate["stop_possible"].items() if k != "reuse")
            periods[sample+"-"+label] = result
    assert list(periods) == list(REFERENCES)
    overlap = read("overlap.json")
    assert overlap["seal"] == PROOF
    for tag in ("assets", "pools"):
        counts = overlap[tag]
        assert counts["eligible"]["by_window"] == [q["screening"]["eligible"] for q in periods.values()]
        assert counts["shared_over_date"] == 0
        assert counts["either_ranking"] == sum(counts[method]["unique"] for method in METHODS)
        for key in ("eligible", "activity", "pressure", "archive"):
            row = counts[key]
            assert row["selections"] == sum(row["by_window"]) == row["unique"] + row["repeated_starts"]
    return periods


def verify_coverage(g):
    assert g["scheduled_windows"] == 13 * g["n"]
    assert sum(g["entry_status"].values()) == g["n"]
    assert g["entry_status"].get("priced", 0) == g["entries"]
    assert 13 * g["complete"] <= g["priced_windows"] <= 13 * g["entries"]
    for name in ("large", "double"):
        group = g[name]
        assert group["witnessed"] + group["below"] + group["unknown"] == g["n"]
        assert group["complete_witnesses"] + group["below"] == g["complete"]
        assert group["complete_witnesses"] <= group["witnessed"]
    assert g["large"]["witnessed"] >= g["double"]["witnessed"]


def combine(groups):
    for g in groups:
        verify_coverage(g)
    result = {key: sum(row[key] for row in groups)
              for key in ("n", "entries", "complete", "priced_windows", "scheduled_windows")}
    result["best"] = max((g["best"] for g in groups if g["best"] is not None), default=None)
    result["entry_status"] = dict(sum((Counter(g["entry_status"]) for g in groups), Counter()))
    for tag in ("large", "double"):
        counts = result[tag] = {key: sum(g[tag][key] for g in groups)
                                for key in ("witnessed", "below", "unknown", "complete_witnesses")}
        counts["maximum_with_unknowns"] = counts["witnessed"] + counts["unknown"]
    verify_coverage(result)
    return result


def coverage(periods, cut):
    sets = [x["moves"][str(cut)]["groups"] for x in periods.values()]
    for groups in sets:
        for whole, parts in (("active", ("excluded", "eligible")),
                             ("eligible", ("pressure", "outside_pressure")),
                             ("eligible", ("activity", "outside_activity")),
                             ("eligible", ("pressure", "activity", "outside_both"))):
            assert groups["shared"]["n"] == 0
            assert combine([groups[k] for k in parts]) == combine([groups[whole]])
    return {name: combine([g[name] for g in sets]) for name in sets[0]}


def witnesses(periods):
    out = []
    for label, result in periods.items():
        for cut in (75, 150):
            data = result["moves"][str(cut)]
            seen = data["witnessed"]
            assert len(seen) == data["groups"]["eligible"]["large"]["witnessed"]
            for method in METHODS:
                assert len({x[method+"_rank"] for x in seen}) == len(seen)
                assert moves.coverage(data["selected"][method]) == data["groups"][method]
            assert max(x["peak_change"] for x in seen) == data["groups"]["eligible"]["best"]
            for x in seen:
                assert 3 <= x["first_large"] <= x["peak_window"] <= 15
                assert (x["first_double"] is not None) == (x["peak_change"] >= FACE)
                assert x["peak_change"] >= 62_000
                a, p = x["activity_rank"], x["pressure_rank"]
                out.append(dict(reference_UTC=REFERENCES[label], conversion_bps=cut, activity_rank=a,
                                pressure_rank=p, selected_by="activity" if a <= 3 else "pressure" if p <= 3 else "neither",
                                priced_of_13=x["prices"], first_10pct_j=x["first_large"],
                                doubling=x["double"], first_double_j=x["first_double"],
                                peak_j=x["peak_window"], hindsight_gain_usd=x["peak_change"]))
    return out


def reconciled(case):
    rows, ledger = case["rows"], case["ledger"]
    assert [r["rank"] for r in rows] == [1, 2, 3]
    entered = [r for r in rows if r["status"] != "no_entry"]
    settled = [r for r in rows if r["status"] == "sold"]
    pending = [r for r in rows if r["status"].startswith("unresolved")]
    assert len(entered) == ledger["entries"] == len(settled) + len(pending)
    assert len(settled) == ledger["closed"] and len(pending) == ledger["unresolved"]
    assert ledger["complete"] == (len(settled) == 3)
    assert len(entered) == 3
    for row in entered:
        assert row["paid"] == FACE + row["buy_fee"] + row["bridge"] + row["target"]
        assert row["reserved"] == row["paid"] + row["buy_fee"] <= 800_000
        if row.get("signal") is not None:
            assert 1 <= row["signal"] <= 13 and row["due"] == row["signal"] + 2
        if row["reason"] == "deadline":
            assert row["due"] == 15
        if row["status"] == "sold":
            assert row["change"] == row["recovered"] - row["paid"]
            assert row["recovered"] + row["sale_fee"] >= 0
        else:
            assert row["change"] is None and row["recovered"] is None
    assert ledger["wins"] == sum(row["change"] > 0 for row in settled)
    assert ledger["paid"] == sum(row["paid"] for row in entered)
    assert ledger["locked"] == sum(row["target"] + row["bridge"] for row in entered)
    assert ledger["buy_fees"] == sum(row["buy_fee"] for row in entered)
    assert ledger["sale_fees"] == sum(row["sale_fee"] for row in settled)
    assert ledger["recovered"] == sum(row["recovered"] for row in settled)
    assert ledger["open_debit"] == sum(row["paid"] for row in pending)
    assert ledger["net_closed"] == sum(row["change"] for row in settled)
    assert ledger["cash"] == CASH - ledger["paid"] + ledger["recovered"]
    assert ledger["cash"] == CASH + ledger["net_closed"] - ledger["open_debit"]
    assert ledger["terminal"] == (None if pending else ledger["cash"])
    assert ledger["change"] == (None if pending else ledger["cash"]-CASH)
    return ledger


def case_for(p, cut, setup, cover):
    result, = (c for x in p["conditional"] if x["haircut_bps"] == cut and x["setup"] == setup
               for c in x["cases"] if c["cover"] == cover)
    return result


def comparisons(periods):
    accounts, deltas = [], []
    for label, result in periods.items():
        for cut in (75, 150):
            for setup in ("reuse", "new"):
                for cover in ("strict", "observed"):
                    strategies = {m: case_for(p, cut, setup, cover) for m, p in result["portfolios"].items()}
                    for rule in ("separate", "clock"):
                        meta = dict(reference_UTC=REFERENCES[label], conversion_bps=cut,
                                    setup=setup, coverage=cover, policy=rule)
                        books = {}
                        for method, paths in strategies.items():
                            book = paths[rule]
                            l = books[method] = reconciled(book)
                            best = max([0] + [r["change"] for r in book["rows"] if r["status"] == "sold"])
                            assert (l["locked"] == 0) == (setup == "reuse")
                            accounts.append(dict(**meta, ranking=method, entries=l["entries"], sold=l["closed"],
                                                 wins=l["wins"], open_positions=l["unresolved"],
                                                 unavailable_checks=l["gap_checks"],
                                                 entry_network_usd=l["buy_fees"], deposits_usd=l["locked"],
                                                 paid_usd=l["paid"], sale_network_usd=l["sale_fees"],
                                                 received_after_sale_fees_usd=l["recovered"],
                                                 closed_net_usd=l["net_closed"], open_debits_usd=l["open_debit"],
                                                 liquid_cash_usd=l["cash"], terminal_cash_usd=l["terminal"],
                                                 net_change_usd=l["change"], fee_free_SOL_terminal_usd=CASH+l["passive_sol"],
                                                 without_best_cash_usd=l["terminal"]-best if l["complete"] else None,
                                                 separate_minus_clock_usd=paths["advantage"]["total_advantage"],
                                                 timing_advantage_without_best_usd=paths["advantage"]["without_best"]))
                        a, p = (strategies[k][rule]["rows"] for k in METHODS)
                        differences = [x["change"]-y["change"] for x, y in zip(p, a, strict=True)
                                       if x["status"] == y["status"] == "sold"]
                        full = len(differences) == 3
                        total = sum(differences) if full else None
                        if full:
                            assert total == books["pressure"]["terminal"] - books["activity"]["terminal"]
                        deltas.append(dict(**meta, ranks_compared=len(differences),
                                           pressure_minus_activity_usd=total,
                                           advantage_without_best_usd=total-max(0, *differences) if full else None))
    return accounts, deltas


def selections(periods):
    out = []
    for label, result in periods.items():
        for method, p in result["portfolios"].items():
            for cut in (75, 150):
                full = case_for(p, cut, "reuse", "strict")
                peaks = result["moves"][str(cut)]["selected"][method]
                immediate = [v for v in p["immediate"] if v["haircut_bps"] == cut]
                for info, x, q, r, timer in zip(p["ranks"], peaks, immediate, full["separate"]["rows"],
                                                 full["clock"]["rows"], strict=True):
                    assert info["rank"] == x["rank"] == q["rank"] == r["rank"] == timer["rank"]
                    assert q["delayed_reuse"] == r["change"]
                    assert q["minimum"] == 589_000 + 2 * r["buy_fee"]
                    for side in ("unchanged", "post_buy"):
                        assert q[side]["state"] == "priced"
                        assert q[side]["reuse_change"] == q[side]["receipt"]-2*r["buy_fee"]-FACE
                        assert q[side]["meets_floor"] == (q[side]["reuse_change"] >= -31_000)
                    for sale in (r, timer):
                        if sale["status"] == "sold":
                            assert sale["change"] <= x["peak_change"]
                            if sale["change"] >= 62_000:
                                assert x["large"] == "witnessed"
                    out.append(dict(reference_UTC=REFERENCES[label], ranking=method, conversion_bps=cut,
                                    activity_rank=info["activity_rank"], pressure_rank=info["pressure_rank"],
                                    unchanged_after_both_fees_usd=q["unchanged"]["reuse_change"]+FACE,
                                    adjusted_after_both_fees_usd=q["post_buy"]["reuse_change"]+FACE,
                                    adjusted_pass_95=q["post_buy"]["meets_floor"],
                                    priced_of_13=x["prices"], ten_percent=x["large"], first_10pct_j=x["first_large"],
                                    peak_j=x["peak_window"], hindsight_gain_usd=x["peak_change"],
                                    status=r["status"], reason=r["reason"], signal_j=r.get("signal"),
                                    signal_change_usd=r.get("signal_change"), sale_due_j=r.get("due"),
                                    unavailable_at_j=r.get("missing_at"), paid_usd=r["paid"],
                                    entry_network_usd=r["buy_fee"], sale_network_usd=r.get("sale_fee"),
                                    recovered_usd=r["recovered"], change_usd=r["change"],
                                    timer_status=timer["status"], timer_sale_due_j=timer.get("due"),
                                    timer_change_usd=timer["change"]))
    return out


def summary(periods, selected):
    report = dict(unit="micro-USDC", date_utc="2026-10-15", eligible_accounts=0,
                  cash_per_start=CASH, population_unit="pool start, with repeats",
                  exclusions=dict(sum((Counter(r["screening"]["excluded"]) for r in periods.values()), Counter())),
                  exposures=read("overlap.json")["assets"], by_cost={})
    for cut in (75, 150):
        info = report["by_cost"][str(cut)] = dict(coverage=coverage(periods, cut), selected={})
        for method in METHODS:
            sample = [x for x in selected if x["conversion_bps"] == cut and x["ranking"] == method]
            closed = [x for x in sample if x["status"] == "sold"]
            assert len(sample) == 12
            stats = info["selected"][method] = dict(
                strict_reuse_separate_sales=len(closed), unknown=12-len(closed),
                positive=sum(x["change_usd"] > 0 for x in closed),
                retained_10pct=sum(x["change_usd"] >= 62_000 for x in closed),
                peak_sale=max(x["change_usd"] for x in closed),
                outcomes=dict(Counter(x["status"] for x in sample)),
                triggers=dict(Counter(x["reason"] for x in sample)))
            for name in ("unchanged", "adjusted"):
                prices = [x[name+"_after_both_fees_usd"] for x in sample]
                stats[name] = dict(low=min(prices), high=max(prices), clears_95=sum(v >= 589_000 for v in prices))
    return report


def products():
    periods = load()
    holdings = selections(periods)
    big = witnesses(periods)
    accounts, contrasts = comparisons(periods)
    report = summary(periods, holdings)
    assert [len(rows) for rows in (holdings, big, accounts, contrasts)] == [48, 101, 128, 64]
    return {"Summary.json": replay.packed(report), "Selections.csv": table(holdings),
            "Witnesses.csv": table(big), "Accounts.csv": table(accounts),
            "Comparisons.csv": table(contrasts)}


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or len(sys.argv) != 2 or sys.argv[1] not in ("record", "verify", "check")):
        raise SystemExit("Use Python 3.12 -I -S -B and verify")
    for name, body in products().items():
        path = HERE / name
        if sys.argv[1] == "record":
            with path.open("xb") as out:
                out.write(body)
        if sys.argv[1] != "check":
            assert body == path.read_bytes()
        print("Reconciled", name)
