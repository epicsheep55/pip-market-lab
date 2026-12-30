"""Compare public summaries only. No intake of records or execution of study code."""
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
MARKET = "evidence/round35/Review.md"
EXAMPLE = "evidence/round47/Review.md"
SAVED = "evidence/round52/Verification.json"
PUBLISHED = "evidence/round57/Summary.json"
SOURCES = {
    MARKET: "cc3c848603636ad42b8d4c0e3cf9631025b833dc3e4d4e753cb2ec9b992f7dc4",
    EXAMPLE: "c7a17516e66be92205154069b1e90965fd2e8c4b2ec627900ccb860cfdbf7381",
    SAVED: "5cc5f5a62b28fd093b96a2bbbb2ab58855775f0d4b5a0d069c523c8c05f2d108",
    PUBLISHED: "41a9f0ad8ebece816b1bcc7f8d3590fc1a2ee4577e0c635fca81a4f7919cd68b",
}


def _read(name):
    digest = SOURCES[name]
    data = (ROOT / name).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Changed publication {name}")
    return json.loads(data) if name.endswith(".json") else data.decode("utf-8")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _expect(report, **expected):
    for key, value in expected.items():
        # Exact JSON comparisons distinguish a false flag from a zero count.
        _require(key in report and json.dumps(report[key]) == json.dumps(value),
                 f"Unexpected summary field {key}")


def _compare(market, example, saved, published):
    _require(all(line in market for line in (
        "The required market is known.", "first original qualifying PumpSwap observation",
        "Only a separate rule-timed sale with reconciled costs could count toward 100.")),
        "Missing original evidence requirements")
    _require(all(line in example for line in (
        "1/4 market checks and 0/100 fresh paper trades", "is invented.",
        "Every result fixes trust and trading authority to false and both credit counters to zero.",
        "Independent custody cannot be inferred from matching hashes.")),
        "Missing synthetic limits")
    _expect(saved, task="PIP-401", independent_saved_first=True,
            all_original_ids_once_per_view=True, lost_rows=0, totals_exact=True,
            operator_attestations_only=["capture time", "source completeness and continuity",
                                        "one attempt", "public-only scope", "disarmed state"],
            verified_trades=0, official_credit=0, live_authority=False)
    _expect(published, task="PIP-417", verified_trades=0, credit_added=0, live_authority=False,
            steps=[[1, 4], [0, 1], [0, 1], [0, 100], [0, 4], None])
    q = saved["qualification"]
    _expect(q, first=None, qualified=[], first_50=False, first_usable=False,
            verified_trades=0, official_credit=0, live_authority=False)
    _expect(q["all"], rows=60, repetitions=38, preliminary=8, approved=0, usable=0, both_risk=0)
    exact = q["exact50"]
    _expect(exact, rows=19, repetitions=13, markets=6, preliminary=3,
            usable=0, approved=0, both_risk=0)
    _expect(published["saved_reviews"], original_rows=q["all"]["rows"],
            repeats=q["all"]["repetitions"], first=q["all"]["rows"]-q["all"]["repetitions"])
    _expect(published["subset"], all_reviews=q["all"]["rows"], all_preliminary=q["all"]["preliminary"],
            reviews_50=exact["rows"], repeats_50=exact["repetitions"], markets_50=exact["markets"],
            preliminary_50=exact["preliminary"], usable_50=exact["usable"], both_risk_50=exact["both_risk"])
    return {
        "summary": {
            "can_establish": "The two reports agree on the saved counts. Each retained ID was "
                             "accounted for once per view. No saved row qualified.",
            "all": {k: q["all"][k] for k in ("rows", "repetitions", "preliminary", "approved", "usable")},
            "exact_50c": {k: exact[k] for k in ("rows", "markets", "repetitions", "preliminary", "approved", "usable")},
            "operator_only": saved["operator_attestations_only"],
            "cannot_establish": "The summary alone cannot authenticate a complete original capture, "
                                "a first qualifying ballot, paired route receipts or an independent "
                                "cost review. It cannot rule out events outside the saved rows.",
        },
        "synthetic": {
            "can_establish": "The fictional fields agree. Even matching hashes cannot establish independent custody.",
            "trusted": False, "official_credit": 0, "live_authority": False,
        },
        "fresh_required": {
            "next": "An operator and independent reviewer must verify the first qualifying original "
                    "PumpSwap observation and ballot, preserving earlier rejections.",
            "later": "Keep both route receipts for the same minimum and the independent costs linked to that observation.",
            "trade": "A fresh paper trade needs a funded-size test and a separate rule-timed sale with reconciled costs.",
        },
        "market_checks": published["steps"][0],
        "verified_trades": published["verified_trades"],
        "official_credit": saved["official_credit"],
        "live_authority": published["live_authority"],
    }


def proof():
    return _compare(_read(MARKET), _read(EXAMPLE), _read(SAVED), _read(PUBLISHED))
