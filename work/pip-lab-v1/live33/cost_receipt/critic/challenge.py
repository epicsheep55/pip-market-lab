"""Trial01 economic controls. Invented inputs only, no scanner imports or records."""

_P, _Q = 500_000, 820_000
_A = (_P, 515_000, 20_000, 0.25)
_B = (_Q, 793_614, 20_000, 0.25)
_TAG = "synthetic-metadata-do-not-publish"


def _make(case):
    principal, back, estimate, impact = case
    amount = principal / 1_000_000
    plan = dict(amount=amount, fee_pct=0.3, slippage_pct=0.1)
    if estimate is not None:
        plan["gas_usd"] = estimate / 1_000_000
    evidence = dict(quote_full=True, quote_status="verified", entry_quote_raw=principal,
                    tokens_quote_raw=42, return_quote_raw=back, impact_pct=impact,
                    quote_usdc_price=None)
    return dict(mode="live", source="live", event="skip", entered=False,
                reference_only=True, quote_coverage=True, quote_status="Two-way quote checked",
                amount=amount, plan=plan, evidence=evidence)


def _uniform(values):
    outcomes = set(values)
    return outcomes.pop() if len(outcomes) == 1 else "mixed"


def _sign(n):
    return "positive" if n > 0 else "negative" if n < 0 else "zero"


def _expected(cases=None):
    result = dict(status="withheld", buckets=None, live_authority=False, verified_trades=0)
    if cases is None:
        return result
    buckets = {"500000": None, "820000": None}
    for p in (_P, _Q):
        legs = [(b, g, i) for amount, b, g, i in cases if amount == p]
        if not legs:
            continue
        bucket = dict(gross_gap=_uniform(_sign(b - p) for b, _, _ in legs),
                      modeled_95=None, modeled_cash=None,
                      impact_ok=all(i <= 1 for _, _, i in legs),
                      actual_fees=None, spread=None, rent=None, realized=None)
        if all(g is not None for _, g, _ in legs):
            # Compare integer cash flows before rent. Equality meets 95%,
            # while returning the whole principal is a separate question.
            bucket["modeled_95"] = _uniform(
                "meets" if 20 * b - 19 * p >= 40 * g else "misses" for b, g, _ in legs)
            bucket["modeled_cash"] = _uniform(_sign((b - g) - (p + g)) for b, g, _ in legs)
        buckets[str(p)] = bucket
    return dict(result, status="synthetic", buckets=buckets)


def _check(actual, expected, where):
    # Only exact aggregate fields. Type checks distinguish bool and int.
    if type(actual) is not type(expected):
        raise AssertionError(where + " type")
    if type(expected) is dict:
        if any(type(k) is not str for k in actual) or actual.keys() != expected.keys():
            raise AssertionError(where + " output keys")
        for field, value in expected.items():
            _check(actual[field], value, where + "." + field)
    elif actual != expected:
        raise AssertionError(where + " incorrect value")


def tests(aggregate) -> int:
    n = 0

    def trial(rows, cases=None, **gate):
        nonlocal n
        n += 1
        _check(aggregate(rows, **gate), _expected(cases), f"case {n}")

    def accept(*cases):
        trial([_make(c) for c in cases], cases, independently_checked=True)

    def reject(rows):
        trial(rows, independently_checked=True)

    trial([_make(_A)])
    for flag in (False, 1, None, "True"):
        trial([_make(_A)], independently_checked=flag)
    for invalid in ([], (), None, _make(_A), [None]):
        reject(invalid)

    # Gross parity, 95% after fees, then cash parity. The minimum already
    # embeds swap charges. Equality catches any additional deduction.
    for p, g, target, whole in ((_P, 20_000, 515_000, 540_000),
                                (_P, 30_000, 535_000, 560_000),
                                (_Q, 20_000, 819_000, 860_000)):
        for threshold in (p, target, whole):
            for d in (-1, 0, 1):
                accept((p, threshold + d, g, 1.0))
    accept(_B)
    accept((_P, 499_842, 20_000, 0.25))
    accept((_P, 515_000, 30_000, 0.25))
    accept((_P, 515_000, 20_000, 1.01))
    accept(_A, _B)
    accept(_B, _A)
    accept(_A, (_P, 514_999, 20_000, 0.5), _B)
    accept(_A, (_P, 515_000, 30_000, 0.5))
    accept(_A, (_P, 540_000, 20_000, 0.5), (_P, 540_001, 20_000, 1.01))
    accept((_P, 499_999, 20_000, 0.25), (_P, 500_001, 20_000, 0.25))
    accept((_P, 514_999, 20_000, 0.25), (_P, 515_001, 20_000, 0.25))
    accept((_Q, 819_000, 20_000, 0.25), (_Q, 818_999, 20_000, 1.01), _A)

    # Withhold both modeled labels for the affected size, regardless of
    # row order or whether the other size has a known estimate.
    missing = (_P, 1, None, 0.5)
    accept(missing)
    accept(_A, missing, _B)
    accept(missing, _B, _A)
    accept(_A, (_Q, 860_001, None, 1.01))
    accept(missing, (_Q, 819_000, None, 0.5))
    null = _make(missing)
    null["plan"]["gas_usd"] = None
    trial([_make(_A), null, _make(_B)], (_A, missing, _B), independently_checked=True)
    trial((_make(_B), _make(_A)), (_B, _A), independently_checked=True)
    accept(*([_A] * 1023 + [_B]))
    reject([_make(_A) for _ in range(1025)])

    # Neither rounded text nor metadata belongs in the amount comparison.
    annotated = _make(_A)
    annotated.update(action=_TAG, symbol=_TAG, evidence_hash=_TAG,
                     quote_check="0.82 to 0.900000", price=999, market_context=_TAG)
    annotated["evidence"].update(notes=[_TAG], quote_check=_TAG)
    annotated["plan"].update(meta=_TAG, slippage_pct=0.9, fee_pct=0.9)
    trial([annotated], (_A,), independently_checked=True)
    trial([dict(_make(_A), event="approval")], (_A,), independently_checked=True)

    # One bad row must withhold the entire result, even alongside a different
    # well-formed size. Explicit conversion, even at par, is out of scope.
    for section, key, values in (
        (None, "mode", ("mock",)),
        (None, "source", ("paper",)),
        (None, "event", ("buy", "preview")),
        (None, "entered", (True, 0)),
        (None, "reference_only", (False, 1)),
        (None, "quote_coverage", (False, 1)),
        (None, "quote_status", ("verified",)),
        (None, "amount", (0.82, 0.5000001, "0.5")),
        ("plan", "amount", (0.82, 0.5000001, "0.5")),
        ("plan", "gas_usd", (0, -0.02, 0.0200001, 20_000, "0.02", True)),
        ("evidence", "entry_quote_raw", (820_000, 499_999, 500_000.0, True)),
        ("evidence", "return_quote_raw", (0, 2**64, "515000", 515_000.0, True)),
        ("evidence", "tokens_quote_raw", (0, True)),
        ("evidence", "quote_full", (False, 1)),
        ("evidence", "quote_status", ("Two-way quote checked",)),
        ("evidence", "quote_usdc_price", (0.995, 1.0, 1.005, False)),
        ("evidence", "impact_pct", (True, -0.01, 100.01, "0.25")),
        (None, "cost_preview", ({}, None, {"fees_usd": 0, "net_usd": 1, "label": _TAG})),
    ):
        for bad in values:
            row = _make(_A)
            (row if section is None else row[section])[key] = bad
            reject([_make(_B), row])
    for section, key in ((None, "amount"), ("plan", "amount"), ("evidence", "impact_pct"),
                         ("evidence", "quote_usdc_price"), ("evidence", "entry_quote_raw"),
                         ("evidence", "return_quote_raw")):
        row = _make(_A)
        del (row if section is None else row[section])[key]
        reject([row])
    reject([_make((_Q, 860_000, 30_000, 0.25))])
    reject([_make((750_000, 800_000, 20_000, 0.25))])
    return n
