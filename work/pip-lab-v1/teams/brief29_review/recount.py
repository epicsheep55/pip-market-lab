"""Python 3.12 -B. Offline verifier for the retained 29 December public decisions."""
from collections import Counter
from datetime import datetime
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
APP = HERE.parents[3] / "outputs" / "crypto_consensus"
LOG = APP / "runtime" / "mainnet"
RECEIPT = HERE / "receipt.json"
REPORT = HERE.parents[1] / "runs" / "brief29" / "ReviewCounts.json"
START = datetime.fromisoformat("2026-12-29T05:00:00+02:00")
STOP = datetime.fromisoformat("2026-12-29T18:40:53+02:00")
WATCH = {"POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER"}
COST = "Entry and immediate exit could cost over 5% before rent"


def at(ts):
    return datetime.fromtimestamp(ts, START.tzinfo).isoformat(timespec="seconds")


def select(path):
    with path.open("rb") as source:
        for line in source:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if START.timestamp() <= row["at"] < STOP.timestamp():
                    yield row, line
            except (ValueError, KeyError, TypeError) as exc:
                raise SystemExit("Broken log record. No certification.") from exc


def verification():
    entries = sorted((pair for p in LOG.glob("decisions*.jsonl") for pair in select(p)),
                     key=lambda pair: pair[0]["at"])
    if not entries:
        raise SystemExit("No rows retained. Preserve the frozen receipt.")
    rows = [r for r, _ in entries]
    counts, by_role, reasons, veto = Counter(), Counter(), Counter(), Counter()
    checked, quote_assets, unique = 0, set(), set()
    names = {v["agent"] for v in rows[0]["votes"]}
    assert len(names) == 12 and WATCH <= names
    for r in rows:
        key = r["mint"], r["at"]
        assert key[0] and key not in unique
        unique.add(key)
        assert r["source"] == r["mode"] == "live" and r["event"] == "skip"
        assert r["reference_only"] is True and r["roster"] == "flip12-v1"
        assert r["approved"] is False and r["entered"] is False and r["faults"] == []
        votes = {v["agent"]: v for v in r["votes"]}
        assert len(r["votes"]) == 12 and votes.keys() == names
        assert all(v["vote"] in {"YES", "NO"} for v in votes.values())
        assert all(votes[k]["vote"] == "NO" for k in WATCH | {"MACRO_CHIEF"})
        yes = {k: int(v["vote"] == "YES") for k, v in votes.items()}
        assert sum(yes.values()) == r["yes"]
        counts[sum(yes.values())] += 1
        by_role.update(yes)
        assert "MACRO_CHIEF" in r["vetoes"] and "Risk Gate" in r["action"]
        veto.update(r["vetoes"])
        full = r["evidence"]["quote_full"] is True and r["evidence"]["quote_status"] == "verified"
        assert full == r["quote_coverage"] == (r["quote_status"] == "Two-way quote checked")
        if full:
            checked += 1
            quote_assets.add(r["mint"])
            reason = votes["MACRO_CHIEF"]["reason"]
            if reason == COST:
                reasons["round_trip"] += 1
            elif reason.startswith("Impact ") and "exceeds the 1% cap" in reason:
                reasons["impact"] += 1
            else:
                raise SystemExit("Unrecognized quote veto.")
    best, = [r for r in rows if r["yes"] == max(counts)]
    votes = {v["agent"]: v for v in best["votes"]}
    assert best["quote_coverage"] and best["vetoes"] == ["MACRO_CHIEF"]
    assert votes["MACRO_CHIEF"]["reason"] == COST
    p = {k: Decimal(str(v)) for k, v in best["plan"].items()}
    with localcontext() as ctx:
        ctx.prec = 60
        net = p["amount"] - p["gas_usd"]
        for _ in range(2):
            net *= (100 - p["fee_pct"]) / 100
            net *= (100 - p["slippage_pct"]) / 100
        loss = (1 - (net - p["gas_usd"]) / p["amount"]) * 100
        assert loss > 5 and f"Estimated {loss:.3f}%" in votes["EXIT_MANAGER"]["reason"]
    versions = {s: sha256((APP / s).read_bytes()).hexdigest()
                for s in ("agents/trade.py", "core/pipeline.py")}
    summary = dict(day=START.date().isoformat(), start=START.isoformat(), end_exclusive=STOP.isoformat(),
                   first=at(rows[0]["at"]), last=at(rows[-1]["at"]), lineup=rows[0]["roster"],
                   reviews=len(rows), cycles=len({r["cycle"] for r in rows}),
                   assets=len({r["mint"] for r in rows}), ballots=sum(len(r["votes"]) for r in rows),
                   yes_histogram={str(k): n for k, n in counts.items()}, yes_per_role=dict(by_role),
                   watch_only=sum(r["reference_only"] for r in rows), checked_both_sides=checked,
                   quote_blocks=dict(reasons), checks=dict(veto, approved=0, entered=0, faults=0,
                   chart=sum(r["sniper_trigger"] == "Entry trigger met" for r in rows)),
                   top=[dict(time=at(best["at"]), support=max(counts), cost_percent=float(round(loss, 3)))])
    digest = sha256()
    for _, raw in entries:
        digest.update(raw)
    return dict(summary=summary, source_versions=versions, selected_lines_sha256=digest.hexdigest(),
                complete_panels=len(rows), verified_quote_assets=len(quote_assets), top_reason=COST,
                watch_ceiling=len(names - WATCH), guardian_event_count=sum(1 for _ in select(LOG / "guardian_events.jsonl")))


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 -B with assertions enabled.")
    check = verification()
    if RECEIPT.exists() and check != json.loads(RECEIPT.read_text(encoding="utf-8")):
        raise SystemExit("Retained inputs changed or rolled over. The original receipt remains unchanged.")
    if REPORT.exists():
        report = json.loads(REPORT.read_text(encoding="utf-8-sig"))
        assert all(report.get(k) == v for k, v in check["summary"].items())
        assert all(report["source_versions"][k] == v for k, v in check["source_versions"].items())
        print("Operator aggregates and the two permitted source hashes agree.")
    if sys.argv[1:] == ["--freeze"]:
        with RECEIPT.open("x", encoding="utf-8") as f:
            json.dump(check, f, indent=2, sort_keys=True)
            f.write("\n")
    print(json.dumps(check, indent=2, sort_keys=True))
