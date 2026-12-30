"""Print 01.json from published metadata only. All date boundaries are UTC."""
from calendar import monthrange
from datetime import datetime, timedelta, UTC
from hashlib import sha256
import json
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
here = Path(__file__).resolve().parent
lab = here.parents[3]
inputs = {}


def read(name):
    raw = (lab / name).read_bytes()
    inputs[name] = sha256(raw).hexdigest()
    return json.loads(raw) if name.endswith(".json") else raw.decode("utf-8")


plan = read("Study.md")
usdc = read("inputs/solana.json")
prior = read("progress50/ideas/steady/round2/Note.md")
spec = read("solana_history/Source-design.json")["data"]
log = read("solana_history/Downloads.json")
receipt = read("solana_history/Prepared.json")
protocol = read("solana_history/Sources.md")
assert "Binance public spot" in plan and "168-hour histories" in plan and "Binance spot archive" in protocol
assert "5,664 earlier hours and 11,856 study hours" in prior and "2,892" in prior
assert log["pin"] == receipt["source"] == inputs["solana_history/Source-design.json"]
assert receipt["downloads"] == inputs["solana_history/Downloads.json"]
assert spec["sources"]["Sources.md"] == inputs["solana_history/Sources.md"]
trio = spec["groups"]["three"]
assert trio == ["JUPUSDT", "PYTHUSDT", "RAYUSDT"]
assert usdc["symbols"] == [s+"USDC" for s in "BONK JUP ORCA PYTH RAY SOL WIF".split()]
assert len(log["files"]) == log["count"] == 99
assert {(r["symbol"], r["month"]) for r in log["files"]} == {(s, m) for s in trio for m in spec["dates"]}
for row in log["files"]:
    info = row["info"]
    year, month = map(int, row["month"].split("-"))
    start = int(datetime(year, month, 1, tzinfo=UTC).timestamp())
    n, unit = 24*monthrange(year, month)[1], info["unit"]
    assert unit == (1000 if year < 2025 else 1000000)
    assert row["status"] == "verified" and info["bars"] == info["usable"] == info["expected"] == n
    assert not info["missing"] and not info["discarded"]
    assert info["first_open"] == start*unit and info["last_close"] == (start+3600*n)*unit-1
for symbol in trio:
    assert receipt["groups"]["three"]["coverage"][symbol] == dict(active=24120, dropped=0, files=33, hours=24120)

end = datetime.fromtimestamp(usdc["end"], UTC)
assert end == datetime(2026, 12, 1, tzinfo=UTC)


def clock(begin, hours):
    assert end - begin == timedelta(hours=hours)
    first = begin + timedelta(hours=168)
    return dict(start=begin.date().isoformat(), calendar_hours=hours, first_possible_review=first.date().isoformat(),
                first_possible_entry=(first+timedelta(hours=1)).strftime("%Y-%m-%dT%H:%MZ"),
                six_hour_review_slots=(hours-168)//6)


small = clock(datetime(2024, 3, 1, tzinfo=UTC), 24120)
large = clock(datetime.fromtimestamp(usdc["start"], UTC), usdc["hours"])
assert usdc["hours"] == 5664+11856 and large["six_hour_review_slots"] == 2892
assert spec["dates"][0] == "2024-03" and spec["dates"][-1] == "2026-11"
assert len(set(spec["dates"])) == 33
assert "Require four eligible assets" in plan and "two fixed rules" in protocol
assert "March 2024 supplies warm-up only" in protocol
assert not set(trio).intersection(usdc["symbols"])
shared = sorted({s[:-4] for s in usdc["symbols"]} & {s[:-4] for s in trio})
record = {
    "inputs": inputs, "venue": "Binance spot", "midnight_dates": "UTC", "exclusive_end": end.date().isoformat(),
    "USDC": dict(large, pairs=usdc["symbols"], prior_SOLUSDC_hours=5664+11856, complete_seven_hours=None,
                 prior_rules=plan.split("Require four eligible assets. The ")[1].split(" rules are fixed")[0],
                 prior_use="Round 1. Twelve fixed rules, January 2025 through November 2026. Four eligible names required."),
    "USDT": dict(small, pairs=trio, complete_three_hours=24120, verified_month_files=99, hourly_rows=72360,
                 prior_use="Two earlier timing rules, April 2024 through November 2026. March was warmup. Exact rules absent from this source protocol."),
    "common": dict(large, shared_bases=shared, identical_pairs=[], complete_both_quotes_hours=None,
                   prior_study_overlap_from="2025-01-01"),
    "limits": [
        "Review and entry dates are calendar bounds under a 168-hour warmup and one-hour delay. They do not certify a signal or fill.",
        "USDC grid length and feature row counts cannot establish seven complete histories or identify gap times. Unknown counts remain null.",
        "Three names cannot meet the Round 1 four-name minimum. That would require a separately specified study.",
        "Both archives reuse one venue and studied dates. Matching bases have different quote currencies. Do not splice, pool or claim independent replication.",
        "Exchange bars are not executable order quotes. Neither archive proves an exact-size route, available lots, stablecoin parity or a PumpSwap fill."
    ]
}
print(json.dumps(record, indent=2, sort_keys=True))
