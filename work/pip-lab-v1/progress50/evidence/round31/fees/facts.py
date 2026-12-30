"""Retained paper receipts and reference settings only. No pricing or cash replay."""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "costs/round27/Returns.json": "e1b4f122cbfd97e7f831825aa64e9dc4850c92c8b36560bf6521f617a55eab92",
    "evidence/round27/Examples.json": "726c74ffdb457daee3637a5787cf7f6d5e9baa6b72cdb6f24c1e0c4ee1c9b0f0",
    "costs/round29/Frozen.json": "90596000d09ab2f46ba1f2672a6c23d51206b2c9e60ba2256f6d5ea7c03ca38f",
    "costs/round29/Results.json": "ce065fd65d2318dc2aab366943649e99929a10638ba5b7ee29925e42d4c4a325",
    "costs/round29/Cases.json": "acfddf011bfdb83e9f197ec69cdd006b9858ef58c2489d61f601bfd6a4fc79d7",
    "steps/diagnosis/Counts.json": "95b6151d2d47714b5f524a7ca7e53f2437f8a453d3b311942f2e24993d3f0aa9",
    "steps/Rehearsal.json": "252019196b2ffd35cd33ebdfdcee7847c342858a3c7c1055c88bfba6ae1a9e2f",
    "steps/Filtered.json": "a29b5954cc5f924e810f251bd4cd500b37928fcc8116c9d0e04896cab3efda4e",
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _read(name):
    path = ROOT / name
    _require(path.resolve() == path, "Unexpected source path")
    raw = path.read_bytes()
    _require(sha256(raw).hexdigest() == SOURCES[name], "Changed paper source " + name)
    return json.loads(raw)


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def _synthetic(record):
    _require(record["synthetic"] is True and record["live_authority"] is False
             and record["verified_trades"] == 0, "Expected a synthetic record")


def _linked(costs):
    _synthetic(costs)
    run = costs["month_boundary"]
    _synthetic(run["result"])
    buy, sale, *returns = run["packet"]["events"]
    envelope = run["result"]["envelope"]
    case = envelope["case"]
    row, = case["rows"]
    receipt = case["receipts"][row["costs_ref"]]
    review = case["receipts"][row["review_ref"]]
    unsigned = {k:v for k,v in row.items() if k != "review_ref"}
    _require(_digest(review) == row["review_ref"] and review["record"] == _digest(unsigned)
             and review["confirmed"] is True and review["role"] == "evidence"
             and review["costs_ref"] == row["costs_ref"], "Detached review")
    unsigned.pop("costs_ref")
    _require(_digest(receipt) == row["costs_ref"] and receipt["role"] == "costs"
             and receipt["record"] == _digest(unsigned), "Detached cost receipt")
    charges = {}
    for k, item in receipt["items"].items():
        source = sale if k == "exit_fee" else buy
        _require(item["source"] == _digest(["synthetic source", k, source])
                 and type(item["amount"]) is int, "Detached charge")
        charges[k] = item["amount"]
    _require(charges == dict(entry_fee=400, setup=1601, refundable_setup=117999, exit_fee=502),
             "Unexpected synthetic charge split")
    claim, = envelope["claims"]
    _require(claim["trade_id"] == row["id"] and charges["setup"] == buy["fees"]["setup"]
             and buy["rent"] == charges["refundable_setup"] == claim["refundable_setup"],
             "Detached setup deposit")
    credits = []
    for seq, (source, credit, event) in enumerate(zip(returns, envelope["refunds"],
                                                     run["dated_events"][2:], strict=True), 2):
        at = datetime.fromtimestamp(source["at"], UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        core = dict(id=source["id"], trade_id=row["id"], rule=row["rule"],
                    at=at, amount=source["amount"], sequence=seq)
        expected = _digest(dict(source=_digest(source), event=core, sale=row["review_ref"]))
        _require(source["kind"] == event["kind"] == "refund" and source["buy_id"] == buy["id"]
                 and credit == dict(core, source_ref=_digest(source), review_ref=expected)
                 and event["amount"] == source["amount"] and event["at"] == at
                 and event["sequence"] == seq, "Detached return")
        credits.append([at, source["amount"]])
    _require(len(credits) == 2, "Missing credit")
    return dict(items=charges, month_boundary_returns=credits,
                partial_return=costs["comparison"]["partial"]["returned"])


def _practice(first, filtered, archive):
    for record, result in zip((first, filtered), archive["rehearsals"], strict=True):
        _require(record["fees_known"] is False and result["actual_cost_status"] == "unresolved"
                 and result["counterfactual_only"] is True and result["quote_only"] is True,
                 "Practice cost status changed")
    for label in ("purchase", "sale"):
        optional = filtered[label]["optional"]
        _require(optional["feeBps"] == 10 and all(type(optional[k]) is int and optional[k] == 0 for k in
                 ("prioritizationFeeLamports", "rentFeeLamports", "signatureFeeLamports")),
                 "Practice fields changed")
    return dict(pairs=2, actual_fees=None, actual_deposit=None, actual_return=None)


def proof():
    """Return freshly read facts. Monetary line items are micro-USDC at assumed parity."""
    frozen = _read("costs/round29/Frozen.json")
    result = _read("costs/round29/Results.json")
    _require(result["frozen"] == SOURCES["costs/round29/Frozen.json"], "Detached frozen comparison")
    for name in ("costs/round29/Cases.json", "steps/diagnosis/Counts.json",
                 "steps/Rehearsal.json", "steps/Filtered.json"):
        _require(frozen[name] == SOURCES[name], "Changed frozen input")
    cases = {v[0]:v for v in _read("costs/round29/Cases.json")}
    _require(cases["both fees zero"][2:4] == [0,0] and all(cases[name][i] is None and
             cases[name][5] == "unresolved" for i, name in enumerate(
             ("unknown entry", "unknown exit", "unknown deposit"), 2)), "Unknown charge replaced")
    costs = _linked(_read("costs/round27/Returns.json"))
    examples = _read("evidence/round27/Examples.json")
    for name in ("partial", "month_boundary", "no_deposit"):
        _synthetic(examples[name])
    evidence = dict(month_boundary_returns=[[e["at"], e["amount"]]
                    for e in examples["month_boundary"]["events"] if e["kind"] == "refund"],
                    partial_return=examples["partial"]["returned"])
    _require(examples["no_deposit"]["refund_state"] == "not_required"
             and examples["no_deposit"]["returned"] == 0, "Missing zero-deposit control")
    demo = result["published_synthetic"]
    _synthetic(demo)
    _require(demo["source_verified"] is False, "Synthetic example cannot authenticate costs")
    counts = _read("steps/diagnosis/Counts.json")["all"]
    archive = result["archive"]
    settings = {r["reference_fee"] for r in archive["reference_settings"]}
    _require(settings == {row[1] for row in counts["thresholds"]} == {20000}
             and counts["total"] == archive["observations"] == 30
             and counts["fees_if_quoted"] == [] and counts["usable"] == archive["usable"] == 0,
             "Reference setting or coverage changed")
    return dict(unit="micro-USDC at assumed parity", synthetic_costs27=costs,
                synthetic_evidence27=evidence,
                synthetic_costs29={k:demo["figures"][k] for k in ("entry_fee", "exit_fee", "rent")},
                watch_estimate_per_leg=archive["reference_settings"][0]["reference_fee"],
                practice=_practice(_read("steps/Rehearsal.json"), _read("steps/Filtered.json"), archive))
