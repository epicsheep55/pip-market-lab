"""Compare ledgers by identifying fields, with no imports from the other implementation."""
from collections import defaultdict
from datetime import date
from fractions import Fraction
from pathlib import Path
import csv
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import BASE, check_files, persist, json_bytes, sha, source
from engine import Case, PERIOD, NAMES, require, review_dates, snapshot

OTHER = BASE / "independent"
ACCOUNT = list(Case._fields)
SEALED = {
    "Results.json": "607997973639b95e4142691e9f3079e4a2924259974889fec773c2cdaa016083",
    "independent/Results.json": "7499e73097f4d091a59758d0c08b1e7516378a4be369ea4f7efd42fd9a6f548b",
}


def load(path):
    return json.loads(path.read_bytes())


def ensure_seals():
    check_files(BASE, SEALED)
    primary = load(BASE / "Results.json")
    review = load(OTHER / "Results.json")["summary"]
    require(primary["code_sha256"] == sha(BASE / "Code.json"), "primary seal")
    check_files(BASE, primary["files"])
    check_files(BASE, load(BASE / "Code.json")["sha256"])
    require(review["seal_sha256"] == sha(OTHER / "Seal.json"), "reviewer seal")
    check_files(OTHER, review["sha256"])
    other_lock = load(OTHER / "Seal.json")["scope"]
    require(other_lock["code_sha256"] == sha(OTHER / "reconstruct.py"), "reviewer code")
    require(other_lock["protocol"] == load(BASE / "Freeze.json"), "protocol disagreement")


def rows(name, home=BASE):
    with (home / (name + ".csv")).open(encoding="utf8", newline="") as stream:
        yield from csv.DictReader(stream)


def compare(left, right, keys, values, name):
    indexed = {}
    for r in left:
        k = tuple(str(r[f]) for f in keys)
        require(k not in indexed, f"duplicate {name} key {k}")
        indexed[k] = tuple(str(r[f]) for f in values)
    n = len(indexed)
    for r in right:
        k = tuple(str(r[f]) for f in keys)
        require(k in indexed, f"absent or repeated {name} key {k}")
        lead = indexed.pop(k)
        theirs = tuple(str(r[f]) for f in values)
        if lead != theirs:
            raise ValueError(f"{name} {k}: {[(f,x,y) for f,x,y in zip(values,lead,theirs) if x!=y]}")
    require(not indexed, f"missing rows {name}")
    return dict(rows=n, keys=keys, values=values, fields=n*(len(keys)+len(values)))


def samples():
    panel, _ = source()
    for lo, hi in PERIOD.values():
        for day in range(7):
            for d in review_dates(lo, hi, day):
                for t, values in snapshot(panel, d).items():
                    yield dict(review=str(d), ticker=t, first_close=date.fromordinal(d.toordinal()-58),
                               last_close=date.fromordinal(d.toordinal()-2), above=int(values["above_margin"] > 0),
                               positive=int(values["gain"] > 0), squared_score=values["steady"] or "",
                               ratio56=values["raw"], ratio28=values["keep"])


def normalized(name):
    aliases = dict(draw_peak_date="from_peak", draw_low_date="trough", recovered="recovery",
                   draw_micro="worst_dollars_micro", gap_stops="gaps", low_stops="stops",
                   entry_day_stops="on_entry_stops", max_open="max_positions", still_needed="short_of_100",
                   unique_coins="assets")
    for row in rows(name):
        if name == "Summary":
            for new, old in aliases.items():
                row[new] = row[old]
            if row["mode"] == "Cash":
                require(row["draw_top"] == row["draw_bottom"] == "8000000" and row["draw_micro"] == "0",
                        "cash must be constant")
                # There is no drawdown date. The lead used day one as a
                # sentinel and the reviewer left those two fields blank.
                row["draw_peak_date"] = row["draw_low_date"] = ""
        if name == "Sales":
            row["fees"] = row["costs"]
            row["entry_price"] = str(Fraction(int(row["entry_ticks"]), 100_000_000))
            row["exit_price"] = str(Fraction(int(row["exit_ticks100"]), 10_000_000_000))
        if name == "Assets":
            row["exposure_days"] = row["lot_days"]
        if name == "Years":
            row["marked_change"] = row["mark_change"]
        if name == "Capacity":
            row["options"] = row["opportunities"]
            row["layers"] = row["reviews"]
        yield row


def verify_upper_witness():
    allowed = {(r["window"], r["entry"], r["ticker"]): (r["exit"], r["reason"])
               for r in rows("Opportunities")}
    counts = {}
    for w, (first, last) in PERIOD.items():
        witness = [r for r in rows("Witness", OTHER) if r["window"] == w]
        require(len(witness) == next(int(r["ceiling"]) for r in rows("Capacity") if r["window"] == w),
                "independent capacity witness length")
        require(len({(r["buy"], r["coin"]) for r in witness}) == len(witness), "duplicate witness")
        for r in witness:
            require(allowed[w, r["buy"], r["coin"]] == (r["sell"], r["reason"]), "witness exit")
        for day in review_dates(first, last, 0):
            involved = [r for r in witness if r["buy"] <= str(day) <= r["sell"]]
            require(len(set(r["coin"] for r in involved)) == len(involved), "same-day overlap")
            count = sum(not (r["sell"] == str(day) and r["reason"] in ("gap", "trend")) for r in involved)
            require(count <= 3, "over capacity")
        counts[w] = len(witness)
    return counts


def original():
    ensure_seals()
    tests = {}
    specs = [
        ("Summary", "Summary", ACCOUNT,
         "sales wins rejected gross fees net final peak draw_top draw_bottom lot_days held_days without_sale "
         "without_asset without_year losses credits draw_peak_date draw_low_date recovered draw_micro draw_pct "
         "settled_draw_pct gap_stops low_stops entry_day_stops max_open still_needed unique_coins missing"),
        ("Daily", "Daily", ACCOUNT + ["date"], "positions cash settled equity"),
        ("Sales", "Sales", ACCOUNT + ["sequence"],
         "ticker entry exit reason gross credit net cash settled entry_price exit_price elapsed fees"),
        ("Denials", "Denials", ACCOUNT + ["date", "ticker"], "cash settled required"),
        ("Reviews", "Reviews", ACCOUNT + ["date"], "known_close breadth top3 held"),
        ("Assets", "Contributions", ACCOUNT + ["ticker"], "sales exposure_days net"),
        ("Years", "SettlementYears", ACCOUNT + ["year"], "sales net marked_change"),
        ("Capacity", "Capacity", ["window"], "ceiling options layers max_states"),
    ]
    for name, other, key, fields in specs:
        tests[name] = compare(normalized(name), rows(other, OTHER), key, fields.split(), name)
    tests["Features"] = compare(samples(), rows("Features", OTHER), ["review", "ticker"],
                                "first_close last_close above positive squared_score ratio56 ratio28".split(), "Features")
    lead = load(BASE / "Metrics.json")
    review = load(OTHER / "Chronology.json")
    require(lead["later_warmup_days"] == review["monday_warmup_prior_window"] and
            lead["reused_signal_days"] == review["monday_signal_intersection"] and
            lead["monday_signal_days"] == review["monday_signal_distinct_days"], "calendar discrepancy")
    return dict(agreed=True, seals=SEALED, tables=tests, witness=verify_upper_witness(),
                calendar=dict(warmup=len(lead["later_warmup_days"]), overlapping_signal_dates=len(lead["reused_signal_days"])),
                matching_fields=sum(t["fields"] for t in tests.values()),
                normalization=["Cash has no decline. Lead uses day one and reviewer uses blank for two absent dates.",
                               "Integer entry and sale prices converted to exact rational USDT.",
                               "Distinct records compared by account, day, ticker, sale sequence or year as applicable."])


def timing():
    ensure_seals()
    check_files(BASE, load(BASE / "TimingResults.json")["files"])
    checks = {
        "Reranks": compare(rows("Reranks"), rows("Reranks", OTHER), ["window", "cost", "weekday", "excluded"],
                           ["sales", "net"], "Reranks"),
        "ClockCapacity": compare(rows("ClockCapacity"), rows("ClockCapacity", OTHER), ["window", "weekday"],
                                 ["ceiling"], "ClockCapacity")}
    return dict(agreed=True, tables=checks, files={str(p.relative_to(BASE).as_posix()): sha(p)
                for home in (BASE, OTHER) for p in (home / "Reranks.csv", home / "ClockCapacity.csv")})


if __name__ == "__main__":
    mode, scope = sys.argv[1:]
    require(mode in ("run", "check") and scope in ("original", "timing") and sys.version_info[:2] == (3, 12)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site, "Python flags or action")
    result = original() if scope == "original" else timing()
    name = "Match.json" if scope == "original" else "TimingMatch.json"
    print(name, persist(name, json_bytes(result), mode))
    print({k: v["rows"] for k, v in result["tables"].items()})
