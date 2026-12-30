"""PIP-383. Read only declared public method documents and price metadata."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
inputs = {}


def read(name, fields):
    data = (ROOT / name).read_bytes()
    inputs[name] = {"sha256": sha256(data).hexdigest(), "checked": fields}
    return data


def method(name, *phrases):
    lines = read(name, []).decode("utf-8").splitlines()
    for text in phrases:
        found = [i for i, line in enumerate(lines, 1) if text in line]
        if len(found) != 1:
            raise ValueError((name, text, found))
        inputs[name]["checked"].append({"line": found[0], "phrase": text})


def bars(group, expected):
    fields = ["bar", "start", "end", "hours", "symbols"]
    doc = json.loads(read("inputs/" + group + ".json", fields))
    assert doc["symbols"] == expected
    assert doc["end"] - doc["start"] == 3600 * doc["hours"]
    assert doc["bar"] == "open high low close quote count takerQuote"
    return dict(start_utc=datetime.fromtimestamp(doc["start"], UTC).isoformat(),
                end_exclusive_utc=datetime.fromtimestamp(doc["end"], UTC).isoformat(),
                schema=doc["bar"].split(), symbols=doc["symbols"])


method("Study.md", "Binance public spot archives", "Neither the trigger nor the mark proves a fill",
       "for spread, slippage and proportional cost together", "without contemporaneous Jupiter order quotes")
major = bars("majors", [s+"USDT" for s in NAMES])
solana = bars("solana", [s+"USDC" for s in ("BONK", "JUP", "ORCA", "PYTH", "RAY", "SOL", "WIF")])
method("later_archive/Plan.md", "spot monthly klines, 1h", "Require all 28 pairs")
sources = json.loads(read("later_archive/Manifest.json", ["sources[].symbol", "sources[].month"]))["sources"]
months = ["2026-08", "2026-09", "2026-10", "2026-11"]
assert len(sources) == 28
assert {(r["symbol"], r["month"]) for r in sources} == {(s,m) for s in major["symbols"] for m in months}
ku_columns = "epoch,open,high,low,close,volume,turnover"
method("venue_public/Plan.md", ku_columns, "A candle cannot prove there was size available at the open",
       "Later public fee and minimum references cannot establish historical rules or eligibility")
ku_files = json.loads(read("venue_public/Manifest.json", ["files.keys"]))["files"]
assert sorted(ku_files) == [s+".csv" for s in NAMES]
method("teams/spot_fit_213/Plan.md", "Prepared on 28 December 2026 UTC",
       "Assume fees paid from the quote balance", "visible first-level size if interpretable",
       "No simultaneous or historical interpretation", "A displayed spread alone cannot establish recurring costs")
method("teams/quantity_hold/Plan.md", "The ticker snapshot supplies the fee assumption, never historical prices",
       "Each side charges 10 basis points in USDT", "Default fee currency, rounding, depth, price bands and execution remain unproven assumptions")
method("progress50/source/Plan.md", "0.1% adverse pricing and 0.1% commission on each side",
       "extra charges of 0 and 200 millionths of a dollar per side",
       "No execution or access to a particular exchange is established")

result = {
    "id": "07",
    "study": "PIP-383",
    "scope": "Methods and public price metadata only. No price records or outcomes inspected.",
    "inputs": inputs,
    "sources": {
        "Binance USDT hourly": major,
        "Binance USDC hourly": solana,
        "Binance USDT extension": {"months": months, "symbol_months": len(sources), "kind": "hourly candles"},
        "KuCoin USDT hourly": {"files": sorted(ku_files), "schema_from_plan": ku_columns.split(",")},
        "PIP-213": "A separate screen planned on 28 December 2026. Displayed bid, ask, interpretable first-level sizes and reference rates concern that snapshot only. No snapshot was read for this audit."
    },
    "limitations": {
        "spread": "Trades and bar ranges do not identify synchronized executable bids and asks.",
        "depth": "Volume, turnover and taker totals do not measure quantity available at a decision instant.",
        "fees": "The matched study assumes 10 basis points adverse pricing and 10 basis points commission on each side, plus zero or $0.0002 per side. Public rates do not establish the effective charge.",
        "sale": "A modeled lot or 15% stress check cannot establish a bid for the held units, gap execution or settlement."
    },
    "historical_exact_size_execution_established_by_reviewed_material": False,
    "minimum_evidence": [
        "Bind venue, pair, UTC event and receipt times, sequence continuity and validity to each entry and sale opportunity. Require the decision inputs to have arrived in time.",
        "Capture synchronized bids and asks with enough price levels for the proposed quantity, or firm expiring quotes for that exact size. Check the retained units at the later sale including stops and gaps.",
        "Apply the then-effective symbol status, minimums, tick and lot rules, fee tier, side, currency, rounding and fixed costs. Check both principal and all-in budget.",
        "Keep missing evidence unresolved. Distinguish quoted feasibility from actual execution, which needs matched quantities, charges and settlement confirmation."
    ],
}
print(json.dumps(result, indent=2, ensure_ascii=True, sort_keys=True))
