"""Correct one starting-cash date and clarify ticker-date units, leaving sealed originals intact."""
from collections import defaultdict
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from match import ensure_seals, load, rows
from study import BASE, check_files, json_bytes, csv_bytes, persist, sha
from engine import CAPITAL, DAY, days, require


def calculate():
    ensure_seals()
    original = load(BASE / "TimingResults.json")
    check_files(BASE, original["files"])
    readings = defaultdict(list)
    trading = defaultdict(list)
    for source, dst in [("Daily", readings), ("Sales", trading)]:
        for r in rows(source):
            if r["mode"] == "Steady" and not r["excluded"]:
                dst[r["window"], r["cost"], r["weekday"]].append(r)
    audits, corrected, changes = [], [], []
    for item in rows("ClockDetail"):
        key = item["window"], item["cost"], item["weekday"]
        for field, highest, stamp in (("equity", "peak_mark", "mark_date"),
                                      ("cash", "peak_free", "free_date"),
                                      ("settled", "peak_settled", "settled_date")):
            high = max(readings[key], key=lambda row: int(row[field]))
            level = int(high[field])
            including_start = max(CAPITAL, level)
            label = high["date"] if level >= CAPITAL else "initial"
            require(including_start == int(item[highest]), "peak amount discrepancy")
            if label != item[stamp]:
                changes.append(dict(window=key[0], cost=key[1], weekday=key[2], field=stamp,
                                    before=item[stamp], after=label, daily_max=level, initial=CAPITAL))
                item[stamp] = label
            events = [s for s in trading[key]] if field != "equity" else []
            after_sale = max(events, key=lambda row: int(row[field])) if events else None
            audits.append(dict(window=key[0], cost=key[1], weekday=key[2], field=field,
                               daily_maximum=level, daily_date=high["date"],
                               maximum_including_opening_balance=including_start, peak_label=label,
                               highest_after_a_sale=after_sale[field] if after_sale else "",
                               sale_date=after_sale["exit"] if after_sale else "",
                               sale_sequence=after_sale["sequence"] if after_sale else ""))
        corrected.append(item)
    require(len(changes) == 1 and changes[0] == {
        "window": "later", "cost": "stress", "weekday": "0", "field": "free_date",
        "before": "2024-05-20", "after": "initial", "daily_max": 7_995_068, "initial": 8_000_000},
        "unexpected peak correction")
    review = load(BASE / "TimingOverview.json")
    for window in review["windows"]:
        w, c = window["window"], window["cost"]
        overlap = window["shared_exposure"]
        by_date = []
        for weekday in map(str, range(1, 7)):
            active = set()
            for sale in trading[w, c, weekday]:
                end = date.fromisoformat(sale["exit"])
                if sale["reason"] in ("gap", "trend"):
                    end -= DAY
                active.update((d, sale["ticker"]) for d in days(date.fromisoformat(sale["entry"]), end))
            by_date.append(active)
        common = set.intersection(*by_date)
        require(overlap.pop("dates_shared_by_all_six") == len(common), "intersection count")
        overlap["ticker_dates_shared_by_all_six"] = len(common)
        overlap["utc_dates_with_same_coin_on_all_six"] = len({d for d, t in common})
        overlap["utc_dates_with_all_six_active"] = len(set.intersection(*[{d for d, t in s} for s in by_date]))
    return audits, corrected, changes, review


if __name__ == "__main__":
    mode = sys.argv[1]
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and mode in ("run", "check"), "Python or mode")
    audits, corrected, changes, review = calculate()
    files = {"PeakAudit.csv": persist("PeakAudit.csv", csv_bytes(audits), mode),
             "ClockDetailChecked.csv": persist("ClockDetailChecked.csv", csv_bytes(corrected), mode),
             "TimingOverviewChecked.json": persist("TimingOverviewChecked.json", json_bytes(review), mode)}
    note = dict(files=files, source=sha(BASE / "TimingResults.json"), calculation=sha(BASE / "peak_audit.py"),
                peak_fields_checked=len(audits), changes=changes,
                clarification="Counts for exposure shared by six clocks refer to ticker and date pairs. "
                              "The new file additionally reports distinct UTC days.",
                unchanged="All balances, sales, charges, decisions, omissions, exposure counts and ceilings.")
    print(persist("TimingCorrections.json", json_bytes(note), mode), changes)
