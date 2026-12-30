"""PIP-460 synthetic counterexamples. No clock, provider call or health classifier."""
from hashlib import sha256
from pathlib import Path


LAB = Path(__file__).resolve().parents[3]
SOURCES = {
    "relay128/operator/Reuse.md": "b293160ceb0331f31cfb11145a4e631fea08346bd1072df1bf080f9b704539f0",
    "relay128/execution/Review.md": "d469b149c273502576553b09de8b6b90f0e3240d476634dbbe1c91c48c553883",
    "progress50/evidence/round59/Review.md": "43374ca59eb46b31a8c56d58e9bbcf05fb6ebc55fc6a1b9015b765095d8518e1",
}


def facts():
    """Same visible report on each side, distinct underlying evidence. Neither side earns credit."""
    return [
        ("reachability", dict(http=200, received=999, review=1000),
         dict(quote_created=998), dict(quote_created=810),
         "A recent response can contain an expired quote."),
        ("no_demand", dict(usable_pairs=0, returned_quotes=0),
         dict(required=False, attempts=0, reason="no eligible candidate"),
         dict(required=True, attempts=1, reason="timeout"),
         "No eligible candidate is different from a failed required request."),
        ("no_attempt", dict(usable_pairs=0, attempts=0),
         dict(required=False, reason="no eligible candidate"),
         dict(required=True, reason="budget exhausted"),
         "A missed required request is neither a provider rejection nor an unnecessary request."),
        ("prior_usable", dict(last_usable=810, review=1000, current_usable=0),
         dict(latest=999, reached=True, reason="impact rejection"),
         dict(latest=999, reached=False, reason="timeout"),
         "The fresh rejection proves a response only. The old usable pair stays stale in both cases."),
        ("shared_summary", dict(votes=12, returned=2, batch="fictional"),
         dict(receipts=["btc-1", "sol-2"]), dict(receipts=["btc-1", "btc-1"]),
         "A repeated feed summary cannot establish coverage for both assets."),
        ("integer_lot", dict(legs=2, buy_minimum=9007199254740996),
         dict(sale_units=9007199254740996), dict(sale_units=9007199254740997),
         "A one-unit mismatch can disappear in floating point."),
        ("leg_identity", dict(legs=2, buy_attempt="A", buy_minimum=993, sale_units=993),
         dict(sale_attempt="A"), dict(sale_attempt="B"),
         "Equal quantities cannot join different attempts."),
        ("expiry", dict(buy_age=60, sale_age=48, review=1000),
         dict(sale_expiry=1001), dict(sale_expiry=1000),
         "An explicit expiry equal to review time is already expired."),
        ("independence", dict(matching_receipts=2, summary_matches=True),
         dict(controllers=["A", "B"]), dict(controllers=["A", "A"]),
         "A matching copy from one controller does not independently attest either leg."),
        ("sale_evidence", dict(quoted_minimum=486374, entry_lot=993, sale_lot=993),
         dict(evidence="later independent paper exit", sale_record="exit-2"),
         dict(evidence="entry preview only", sale_record="preview-1"),
         "A sale preview cannot verify a later paper close."),
    ]


def collision(case):
    name, shared, left, right, limit = case
    if left.keys() != right.keys() or left.keys() & shared.keys() or left == right:
        raise ValueError("Missing discriminator in " + name)
    a, b = shared | left, shared | right
    if any(a[k] != b[k] for k in shared):
        raise ValueError("The summaries do not coincide")
    return {"id": name, "same_summary": shared, "first": left, "second": right, "limit": limit}


def proof():
    for name, expected in SOURCES.items():
        if sha256((LAB / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Changed source " + name)
    examples = [collision(pair) for pair in facts()]
    by_name = {item["id"]: item for item in examples}
    if len(by_name) != len(examples):
        raise ValueError("Duplicated trap")
    lot = by_name["integer_lot"]
    units = lot["same_summary"]["buy_minimum"]
    wrong = lot["second"]["sale_units"]
    if wrong != units+1 or float(wrong) != float(units):
        raise ValueError("Lost exact-unit counterexample")
    return dict(checks=len(examples), examples=examples, synthetic=True, verified_trades=0,
                live_authority=False, official_credit=0,
                decision="Require the underlying review facts before drawing any conclusion from the headline.",
                disproof="Ten pairs of different evidence records share ten identical pairwise summaries.",
                next_test="Pass the contrasting records through the shared matrix. Keep unmet demand, rejection and missing information distinct.")
