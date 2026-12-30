"""PIP-460. Inspect two sealed synthetic handoffs without rerunning their calculations."""
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PAIR = "live33/execution/Pair.json"
CROSS = "live33/costs/Cross.json"
SOURCES = {
    PAIR: "761607a7db0b0d06b1eec72a24ced0b36bff0958a802e07950c72d7c0b6cf1c9",
    CROSS: "baa77a3af06f9e1db347b971cb140ff943db1ff883f54df23ed27b5ff93f6a38",
}


def proof():
    checks = 0

    def check(ok, detail):
        nonlocal checks
        if not ok:
            raise ValueError(detail)
        checks += 1

    def read(path):
        raw = (ROOT / path).read_bytes()
        check(sha256(raw).hexdigest() == SOURCES[path], path)
        return json.loads(raw)

    pair, cross = read(PAIR), read(CROSS)
    check(cross["source_sha256"] == SOURCES[PAIR], "source binding")
    scenarios = {row["scenario"]: row for row in cross["cases"]}
    check(len(scenarios) == len(cross["cases"]) == 4, "unique scenarios")
    for doc in (pair, cross, *(row["result"] for row in scenarios.values())):
        check(doc["synthetic"] is True and doc["live_authority"] is False
              and doc["verified_trades"] == 0, "synthetic scope")

    keys = ("entry_quote_raw", "tokens_quote_raw", "reverse_input_raw",
            "return_quote_raw", "impact_pct")
    projection = {k: pair[k] for k in keys}
    check(pair["requested_bps"] == pair["reported_bps"] == 74, "source tolerance")
    check(pair["tokens_quote_raw"] == pair["reverse_input_raw"] > 0, "same raw lot")
    for label in ("parser_only", "illustrative_calm", "illustrative_other"):
        row = scenarios[label]
        check(row["origin"] == "execution" and row["pair"] == projection, label)

    parsed = scenarios["parser_only"]
    result = parsed["result"]
    check(parsed["assume_verified"] is False and parsed["age_ms"] is parsed["span_ms"] is None,
          "no clock evidence")
    check(result["coverage"] is False and result["verdict"] == "unavailable"
          and result["fees_micro"] is result["net_micro"] is result["principal"] is None,
          "missing evidence is not a measured fee failure")

    for label in ("illustrative_calm", "illustrative_other", "invented_boundary"):
        row = scenarios[label]
        r = row["result"]
        check(row["assume_verified"] is True and row["age_ms"] == row["span_ms"] == 1000,
              "assumed coverage")
        check(r["coverage"] and r["exact_half"] and r["assumed_par"] and r["before_rent"],
              "conditional illustration")
        if label != "invented_boundary":
            check(r["verdict"] == "fails_95" and r["shortfall_micro"] > 0, label)

    invented = scenarios["invented_boundary"]
    q, r = invented["pair"], invented["result"]
    check(invented["origin"] == "invented" and q["tokens_quote_raw"] == q["reverse_input_raw"]
          and q["tokens_quote_raw"] != pair["tokens_quote_raw"]
          and q["return_quote_raw"] != pair["return_quote_raw"], "different example")
    check(r["verdict"] == "meets_95" and r["shortfall_micro"] == 0, "recovery floor")
    check(q["return_quote_raw"] == r["need_back"] < r["restore_before_rent"],
          "required return differs from full restoration")
    check(r["net_micro"] == 475000 and r["principal"] == 500000
          and r["net_micro"] < r["principal"], "principal not preserved")

    return {
        "checks": checks,
        "decision": "Neither synthetic handoff establishes an approved scan, authenticated price pair, verified funded costs or a closed paper lot.",
        "disproof": "The only 95% pass changes the lot and return. Its reported net is 47.5¢ against 50¢ principal before rent. Zero shortfall refers to the floor.",
        "next_test": "Require the original qualifying scan, both matching unexpired receipts, independent costs and a separate funded-size rule-timed exit before considering a close.",
        "claims": {
            "retained_pair_fields": list(keys),
            "source_only": "Requested and reported 74 bps remain in Pair.json. Three scenarios share one projection.",
            "parser_only": "Timing and independent verification are absent. The fee result is unavailable.",
            "illustrations": "Both fee illustrations assume coverage and dollar parity. Both fail the recovery floor.",
            "invented_return_micro": q["return_quote_raw"],
            "restore_before_rent_micro": r["restore_before_rent"],
            "fresh_sales_added": 0,
        },
    }
