"""Check the trial02 label classifier against inert pre-dispatch outcomes."""

from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as NS


def check():
    here = Path(__file__).resolve().parent
    classify = run_path(str(here.parent / "classify.py"))["classify"]
    pre = run_path(str(here / "pre.py"))
    proof = pre["check"]()
    fixture = run_path(str(pre["REPLAY"]))
    expected = dict(safety="safety", sale="recency", account="account", chart="chart",
                    fixed="deferral", deferred="deferral", preparation="setup", bypass="no_reader")
    labels = proof["labels"]
    if {k: classify(s) for k, s in labels.items()} != expected:
        raise AssertionError("Pre-dispatch reason mismatch")

    # Each condition below shares the account label. None proves a budget limit.
    books = [{"halt_until": 1}, {"stale": True}, {"positions": [None] * 3}]
    for book in books:
        token = NS(kind="account", source="live", migration_verified=True)
        client = NS(calls=0)
        result = fixture["_routes"](None, client, token, book)
        if client.calls or classify(result.quote_status) != "account":
            raise AssertionError("Account condition misclassified")

    # pre.check verifies the chart gate is inactive for all reference cases.
    # Descriptive trigger messages alone cannot assert any quote deferral.
    chart = proof["chart_cases"]
    if any(classify(s) != "unknown" for s in chart.values()):
        raise AssertionError("Chart input was treated as a quote outcome")
    for kind, pair in (("preparation", ("setup", "setup")), ("bypass", ("pair_missing", "no_reader"))):
        raw, published, calls = fixture["_row"](kind, False)
        if calls or tuple(classify(r["quote_status"]) for r in (raw, published)) != pair:
            raise AssertionError("Reader presence inferred at the wrong stage")
    misleading = ["Quote skipped · budget exhausted", "Quote skipped · account unavailable",
                  "Quote deferred · chart failed", "not checked", "reader unavailable",
                  labels["preparation"] + " before request", labels["account"] + " · budget"]
    if any(classify(label) != "unknown" for label in misleading):
        raise AssertionError("Unrecognized label acquired a cause")
    return dict(labels=len(labels), account_conditions=len(books), reference_charts=len(chart),
                transitions=2, misleading_rejected=len(misleading))
