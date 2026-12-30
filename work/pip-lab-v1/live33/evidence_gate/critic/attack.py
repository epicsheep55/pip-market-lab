"""Aggregate interpretation checks for PIP-460. All gate inputs are fictional."""
from hashlib import sha256
from pathlib import Path


LAB = Path(__file__).resolve().parents[3]
SOURCES = {
    "live33/visual/Review.md": "2492445025c7c89b1b0d58ca005f768eda40c039f74146841a4163fa29cdb4d4",
    "live33/validation/Review.md": "828a34b1e4f23d92902bca186dceac0db95cf006dcfbd78547006b23e2a9afbc",
}


def pinned():
    for name, expected in SOURCES.items():
        data = (LAB / name).read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError("Review changed: " + name)


def examples():
    # The 02:26 public summary provides counts only. The reference marks
    # are not candidate quote checks. Clocks and outage flags are invented.
    baseline = dict(candidates=3, reports=0, omissions=3, requested=0, complete=0,
                    now_ms=100000, fresh_until_ms=0, workers=12, risk_outage=True, holds=0)
    reviewed = baseline | dict(reports=3, omissions=0, risk_outage=False)
    paired = reviewed | dict(requested=1, complete=1, fresh_until_ms=120000)
    return [
        ("baseline pattern", baseline, "no_reports", False),
        ("same counts later", baseline | dict(now_ms=200000), "no_reports", False),
        ("same omissions without outage flag", baseline | dict(risk_outage=False), "no_reports", False),
        ("same proportions twice the rows", baseline | dict(candidates=6, omissions=6), "no_reports", False),
        ("no observations", reviewed | dict(candidates=0, reports=0), "no_candidates", False),
        ("partial reports before demand", reviewed | dict(reports=2, omissions=1), "partial_reports", False),
        ("no reader handoff", reviewed, "no_checks", False),
        ("reader reached no pair", reviewed | dict(requested=1), "no_pair", False),
        ("current aggregate", paired, "pass", True),
        ("more rows same completions", paired | dict(candidates=6, reports=6), "pass", True),
        ("deadline instant", paired | dict(now_ms=120000), "pass", True),
        ("after deadline", paired | dict(now_ms=120001), "expired", False),
        ("old despite hold", paired | dict(now_ms=120001, holds=1), "expired", False),
        ("twelve workers no safety", paired | dict(reports=0, omissions=3, risk_outage=True), "no_reports", True),
        ("partial with recent pair", paired | dict(reports=2, omissions=1), "partial_reports", True),
        ("outage despite counts", paired | dict(risk_outage=True), "blocked", True),
        ("independent hold", paired | dict(holds=1), "blocked", True),
        ("worker missing", paired | dict(workers=11), "blocked", True),
    ]


def proof(assess):
    pinned()
    cases = examples()
    errors = []
    for name, inputs, state, fresh in cases:
        actual = assess(inputs.copy())
        expected = dict(state=state, fresh=fresh, technical_pass=state == "pass",
                        credit_added=0, verified_trades=0, live_authority=False,
                        patch_effect="unknown")
        for key, value in expected.items():
            if type(actual.get(key)) is not type(value) or actual[key] != value:
                errors.append((name, key, value, actual.get(key)))
    if errors:
        raise AssertionError(errors)
    return dict(checks=len(cases), synthetic=True, patch_effect="unknown", verified_trades=0,
                credit_added=0, live_authority=False,
                decision="Keep report coverage, reader checks and quote expiry separate.",
                disproof="One completed pair on three rows and one on six can both pass. Equal pass labels cannot establish equal coverage. Twelve workers cannot replace missing safety reports.",
                next_test="Compare a publication with its own expiry and preserve both the total rows and the requested checks.")
