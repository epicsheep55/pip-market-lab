"""Read public decisions and count cost thresholds without importing the app."""
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parents[4] / "outputs" / "crypto_consensus"
PUBLIC = APP / "runtime" / "mainnet"
START, STOP = 1798562874, 1798570385
FILES = ("agents/proof.py", "agents/trade.py", "core/models.py", "core/opportunities.py")
COST = "Entry and immediate exit could cost over 5% before rent"


def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def records():
    for path in PUBLIC.glob("decisions*.jsonl"):
        with path.open("rb") as src:
            for line in src:
                row = json.loads(line)
                if START <= row["at"] < STOP:
                    yield row, line


def chart(r):
    return r["sniper_trigger"] == "Entry trigger met"


def describe(rows):
    return dict(rows=len(rows), distinct_assets=len({r["mint"] for r in rows}),
                chart_rows=sum(chart(r) for r in rows),
                chart_distinct_assets=len({r["mint"] for r in rows if chart(r)}))


def minimum_ok(r, per_leg):
    e = r["evidence"]
    # The recorded quotes have no bound conversion. Compare in integer millionths.
    assert e["quote_usdc_price"] is None
    debit, proceeds = e["entry_quote_raw"], e["return_quote_raw"]
    assert type(debit) is int and type(proceeds) is int and min(debit, proceeds) > 0
    return 100 * (proceeds - 2 * per_leg) >= 95 * debit


def check():
    entries = sorted(records(), key=lambda x: x[0]["at"])
    reviews = [r for r, _ in entries]
    assert len(reviews) == len({(r["mint"], r["at"]) for r in reviews})
    assert all(r["reference_only"] is True and r["mode"] == r["source"] == "live" for r in reviews)
    assert all((r["quote_status"] == "Two-way quote checked") == r["quote_coverage"] for r in reviews)
    quotes = [r for r in reviews if r["quote_status"] == "Two-way quote checked"]
    impact_fails, remaining = [], []
    for r in quotes:
        e = r["evidence"]
        assert e["quote_full"] is True and e["quote_status"] == "verified"
        assert e["quote_usdc_price"] is None
        assert "MACRO_CHIEF" in r["vetoes"]
        reason, = [v["reason"] for v in r["votes"] if v["agent"] == "MACRO_CHIEF"]
        assert r["plan"]["gas_usd"] == .02
        if Decimal(str(e["impact_pct"])) > 1:
            assert reason.startswith("Impact ") and "exceeds the 1% cap" in reason
            impact_fails.append(r)
        else:
            assert reason == COST and not minimum_ok(r, 20000)
            remaining.append(r)
    thresholds = {}
    for fee in (20000, 3100, 0):
        passing = [r for r in remaining if minimum_ok(r, fee)]
        thresholds[str(fee)] = describe(passing)
    digest = sha256()
    for _, line in entries:
        digest.update(line)
    return dict(start_inclusive=START, end_exclusive=STOP, start_utc=utc(START), end_utc=utc(STOP),
                first_review=utc(reviews[0]["at"]), last_review=utc(reviews[-1]["at"]),
                retained_lines_sha256=digest.hexdigest(),
                public_source_sha256={k: sha256((APP / k).read_bytes()).hexdigest() for k in FILES},
                watch_only=describe(reviews), checked_two_ways=describe(quotes),
                per_leg_usd_counts=dict(Counter(str(r["plan"]["gas_usd"]) for r in quotes)),
                rejected_on_impact=describe(impact_fails), rejected_on_reference_cost=describe(remaining),
                passed_impact_and_cost_by_per_leg_millionths=thresholds)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 -B with assertions on.")
    receipt = HERE / "receipt.json"
    result = json.dumps(check(), sort_keys=True, indent=2) + "\n"
    if sys.argv[1:] == ["--freeze"]:
        with receipt.open("x", encoding="utf-8") as f:
            f.write(result)
    assert receipt.read_text(encoding="utf-8") == result, "Public records or code changed. Preserve original receipt."
    print(result)
