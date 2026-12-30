"""Find misleading comparisons in otherwise correct research figures. Offline only."""
import csv
import io
import json
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
pins = {}


def source(name):
    raw = (LAB / name).read_bytes()
    pins[name] = sha256(raw).hexdigest()
    if name.endswith(".json"):
        return json.loads(raw)
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def require(condition, issue):
    if not condition:
        raise ValueError(issue)


def usd(micros):
    return format(Decimal(micros) / 1_000_000, ".6f")


def challenge():
    evidence = {}
    vibe = source("teams/vibe_cross/Daily.csv")
    sample = next(r for r in vibe if (r["case"], r["rule"], r["date"]) ==
                  ("standard", "sma", "2024-03-13"))
    require((sample["equity"], sample["settled"], sample["exit"]) ==
            ("8308041", "8000000", "none"), "Recheck the unrealized peak")
    evidence["V1"] = {"day": sample["date"], "liquidation_mark": usd(sample["equity"]),
                      "last_settled": usd(sample["settled"]), "exit": sample["exit"]}
    periods = source("teams/vibe_cross/Summary.json")["windows"]
    sma = [p for p in periods if p["rule"] == "sma" and p["case"] == "standard"]
    require(len(sma) == 3 and all(p["closed"] == 4 and p["ending"] - p["net"] ==
            8_000_000 and p["net_without_best"] < 0 < p["net"] for p in sma),
            "Recheck annual resets, count and largest win dependence")
    evidence["V2"] = [{"year": p["year"], "sales": p["closed"], "start": usd(p["ending"] - p["net"]),
                       "net": usd(p["net"]), "net_less_best": usd(p["net_without_best"])} for p in sma]

    sales = source("teams/breezy_check/Sales.csv")
    paths = source("teams/breezy_check/Results.json")["paths"]
    full = next(p for p in paths if p["window"] == "full" and p["case"] == "standard")
    first, near = (full["controls"][k] for k in ("first", "BTC"))
    require(first > 0 > near and full["first_symbol"] == "BTC", "Recheck the two BTC controls")
    evidence["B1"] = {"first_BTC_held": usd(8_000_000 + first),
                      "BTC_bought_near_start": usd(8_000_000 + near),
                      "difference": usd(first - near)}
    unique = {(row["sale"], row["symbol"]) for row in sales}
    require(len(sales) == 332 and len(unique) == 83, "Recheck overlapping scenarios")
    later = [p for p in paths if p["window"] in {"validation", "later"} and p["case"] == "standard"]
    require(len(later) == 2 and all(p["gross"] < 0 for p in later), "Recheck before-fee losses")
    evidence["B2"] = {"all_rows": len(sales), "distinct_sales": len(unique),
                      "gross_by_period": {p["window"]: usd(p["gross"]) for p in [full, *later]}}

    early, late = source("jev_replay/Results.json")["periods"]
    a, b = (window["accounts"]["standard"] for window in (early, late))
    require(a["end_cash"] is None and a["summary"]["peer_sum_by_five"] is None,
            "Recheck early result and missing peer")
    evidence["J1"] = {"last_settled": usd(a["summary"]["last_cash"]), "final": a["end_cash"],
                      "first_missing_choice": early["missing_scheduled"][0],
                      "first_missing_peer": early["missing_scheduled_peer"][0]}
    _, ledger = source("jev_replay/Recorded.json")
    std, stress = ledger["standard"], ledger["stress"]
    balance = std[-1]["after"]
    floor = 10 * (620_000 + std[-1]["fixed"])
    require(b["status"] == "size_limit" and balance == b["end_cash"] < floor and
            round(Decimal(usd(balance)), 2) == round(Decimal(usd(floor)), 2),
            "Recheck size threshold and cent rounding")
    evidence["J2"] = {"final": usd(balance), "required_equity": usd(floor),
                      "shortfall": usd(floor - balance), "both_at_cent_precision": f"{Decimal(usd(balance)):.2f}"}
    n = len(stress)
    require(all(s["t"] == h["t"] and s["symbol"] == h["symbol"]
                for s, h in zip(std[:n], stress, strict=True)), "Unmatched trades")
    require(balance < stress[-1]["after"] < std[n - 1]["after"], "Recheck apparent cost reversal")
    evidence["J3"] = {"standard_sales": len(std), "stress_sales": n, "standard_final": usd(balance),
                      "stress_final": usd(stress[-1]["after"]), "standard_same_count": usd(std[n - 1]["after"]),
                      "stress_minus_standard_matched": usd(stress[-1]["after"] - std[n - 1]["after"])}

    csv_rows = source("teams/beebots/beebots-30-days-hourly.csv")
    series = {datetime.fromisoformat(r["hour_utc"]): Decimal(r["total_usd"]) for r in csv_rows}
    times = list(series)
    spans = [int((b - a).total_seconds() / 3600) for a, b in zip(times, times[1:]) if (b - a).total_seconds() > 3600]
    require(len(series) == len(csv_rows) == 632 and spans == [15, 76], "Recheck missing marks")
    evidence["H1"] = {"elapsed_hours": spans, "missing_marks": [s - 1 for s in spans],
                      "observed": len(series), "first": str(series[times[0]]), "last": str(series[times[-1]])}
    starts = [t for t in times if t.date().isoformat() in ("2026-10-13", "2026-10-14")]
    changes = {t.isoformat(): series[times[-1]] - series[t] for t in starts}
    require(len(starts) == 48 and min(changes.values()) < 0 < max(changes.values()) and
            Decimal("0.22") not in changes.values(), "Recheck endpoint sensitivity")
    evidence["H2"] = {"tested_hourly_starts": len(starts), "same_end": times[-1].isoformat(),
                      "matches_reported_22_cents": 0, "sample_changes": {
                          t.isoformat(): f"{changes[t.isoformat()]:.2f}" for t in (starts[0], starts[17], starts[24])}}
    return {"units": "USD strings unless labeled otherwise", "cases": evidence, "source_sha256": pins}


if __name__ == "__main__":
    output = HERE / "Counterexamples.json"
    report = challenge()
    if sys.argv[1:] == ["--save"]:
        with output.open("x", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(report, indent=2) + "\n")
    elif sys.argv[1:]:
        raise SystemExit("Use --save only for the initial snapshot, or no arguments to check.")
    require(report == json.loads(output.read_bytes()), "Evidence changed. Retain original and review separately.")
    print(f"{len(report['cases'])} claim checks across {len(pins)} source files agree. Dashboard review pending.")
