"""Run the complete frozen historical grid offline, with reproducible relative references."""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from ledger import DOLLAR, POLICIES, Settings, require
from replay import Prices, run

ROOT = Path(__file__).resolve().parent
PLAN = "952eb268eb2967523ea90e40b7e96f212896f1ede7b76ec021e9a077384d3596"
SCENARIOS = dict(base=Settings(), no_cost=Settings(bps=0), high=Settings(bps=50),
                 fixed=Settings(fixed=50_000), latency=Settings(delay=2),
                 no_buffer=Settings(buffer=False))
WINDOWS = {"full": ("2024-08-01", "2026-08-01"),
           "aug24": ("2024-08-01", "2025-08-01"),
           "nov24": ("2024-11-01", "2025-11-01"),
           "feb25": ("2025-02-01", "2026-02-01"),
           "may25": ("2025-05-01", "2026-05-01"),
           "aug25": ("2025-08-01", "2026-08-01")}
STARTS = (8, 32, 128, 512)


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def encode(value, pretty=False):
    return (json.dumps(value, allow_nan=False, sort_keys=True, indent=2 if pretty else None,
                       separators=None if pretty else (",", ":")) + "\n").encode()


def emit(name, payload, check):
    destination = ROOT / name
    if check:
        require(destination.read_bytes() == payload, name + " differs")
    else:
        destination.write_bytes(payload)


def evaluate(check=False):
    require(digest("Protocol.md") == PLAN, "frozen plan changed")
    prices = Prices.validated()
    rows = []
    events = {}
    totals = Counter()
    for window, (start, end) in WINDOWS.items():
        for scenario, settings in SCENARIOS.items():
            if window != "full" and scenario != "base":
                continue
            primary = window == "full" and scenario == "base"
            for initial in STARTS:
                for policy in POLICIES:
                    trace = [] if primary else None
                    row = run(prices, policy, initial*DOLLAR, settings, start, end, trace)
                    row.update(window=window, scenario=scenario)
                    rows.append(row)
                    totals.update({k: row[k] for k in ("blocked_sales", "open_lots", "restarts")})
                    if primary:
                        events[f"{initial}/{policy}"] = trace
                        print(initial, policy, row["final_mark"]/DOLLAR, "dd", row["max_drawdown_pct"],
                              "sweeps", row["sweeps"], "failures", row["failures"],
                              "restarts", row["restarts"], "open", row["open_lots"])
    require(len(rows) == 352, "incomplete grid")
    data = {
        "model": "offline research-only paper comparisons, no fill evidence",
        "units": "integer micro-USDT except percentages, counts, basis points and hour delays",
        "windows_utc_end_exclusive": WINDOWS, "settings": {k: asdict(v) for k, v in SCENARIOS.items()},
        "policies": {k: asdict(v) for k, v in POLICIES.items()},
        "inputs_sha256": {k: digest(k) for k in ("Protocol.md", "ledger.py", "replay.py",
                                                 "experiment.py", "data/hourly.py", "data/manifest.json")},
        "rows": rows,
    }
    emit("results.json", encode(data), check)
    emit("trace.json", encode(dict(units="micro-USDT cash, prices and base quantities times 1e8",
                                   scope="base full window only", events=events)), check)
    emit("primary.json", encode([v for v in rows if v["scenario"] == "base" and v["window"] == "full"], True), check)
    print("Grid", len(rows), dict(totals), digest("results.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    evaluate(parser.parse_args().check)

