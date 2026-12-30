"""Monetary projection of the two trial01 generic reference-watch sizes.

core/pipeline.py:829-848,872-874 and core/storage.py:101,172-183 append
plan and evidence as nested objects alongside the scan. The display formats
entry to two decimals, return to six and impact to three or an over-cap
label (core/evidence_status.py:36-48,75-77). Gas has four decimals and the
estimated gap has three in vote text (agents/trade.py:105-110,124-132).
No display text supplies a missing monetary input.

data/entry_quotes.py:314-315,354,406-428 binds entry_quote_raw to the
principal, tokens_quote_raw to the purchase minimum and return_quote_raw
to the reverse minimum for those tokens. agents/proof.py:71-79,89-115
uses generic par for a null rate. Fee and slip are planning percentages
and do not reduce the minimum again. Actual expenses and fills are unknown.

Input schema
  row        reference_only=True, entered=False, quote_coverage=True, amount,
             plan, evidence
  plan       amount, optional gas_usd, fee_pct, slippage_pct
  evidence   quote_full=True, quote_status="verified", quote_usdc_price=null,
             entry_quote_raw, tokens_quote_raw, return_quote_raw, impact_pct

Output schema
  principal, tokens, back    integer raw units, principal 500000 or 820000
  gas                        estimated microdollars per leg or None
  rate                       None
  fee_pct, slippage_pct      Decimal percentage points or None
  impact_ok                  bool, true at exactly 1 percent

The caller separately verifies provenance, identity, timing and display.
"""

from decimal import Decimal


def _number(value) -> Decimal:
    if type(value) not in (int, float, Decimal):
        raise ValueError("Expected a numeric field")
    number = Decimal(str(value)) if type(value) is float else Decimal(value)
    if not number.is_finite():
        raise ValueError("Expected a finite number")
    return number


def _percent(value) -> Decimal:
    number = _number(value)
    if not 0 <= number <= 100:
        raise ValueError("Percentage outside supported range")
    return number


def extract(row: dict) -> dict:
    """Return only the named fields. Never parse a label or copy free text."""
    if (type(row) is not dict or row.get("reference_only") is not True
            or row.get("entered") is not False or row.get("quote_coverage") is not True):
        raise ValueError("Expected an inert covered reference scan")
    plan, ev = row.get("plan"), row.get("evidence")
    if type(plan) is not dict or type(ev) is not dict:
        raise ValueError("Missing nested plan or evidence")
    if (ev.get("quote_full") is not True or ev.get("quote_status") != "verified"
            or "quote_usdc_price" not in ev or ev["quote_usdc_price"] is not None):
        raise ValueError("Expected a complete generic quote with explicit null rate")
    principal, tokens, back = (ev.get(k) for k in (
        "entry_quote_raw", "tokens_quote_raw", "return_quote_raw"))
    if any(type(n) is not int or not 0 < n < 2**64 for n in (principal, tokens, back)):
        raise ValueError("Each raw leg must be a positive uint64")
    if principal not in (500_000, 820_000):
        raise ValueError("Outside the two trial sizes")

    # Direct equality avoids rounding a long supplied decimal during scaling.
    expected = Decimal(f"{principal}e-6")
    if _number(row.get("amount")) != expected or _number(plan.get("amount")) != expected:
        raise ValueError("Amount differs from the raw principal")
    impact = _percent(ev.get("impact_pct"))
    gas = plan.get("gas_usd")
    if gas is not None:
        # agents/trade.py:25-48 and core/models.py:19-21. Only a calm plan
        # can reach the higher allocation under the trial reference limits.
        gas = {Decimal(".02"): 20_000, Decimal(".03"): 30_000}.get(_number(gas))
        if gas is None or (principal == 820_000 and gas != 20_000):
            raise ValueError("Unrecognized gas estimate for this size")
    return {
        "principal": principal, "tokens": tokens, "back": back, "gas": gas,
        "rate": None, "impact_ok": impact <= 1,
        **{k: None if plan.get(k) is None else _percent(plan[k])
           for k in ("fee_pct", "slippage_pct")},
    }


def tests() -> int:
    from copy import deepcopy

    sample = {
        "reference_only": True, "entered": False, "quote_coverage": True,
        "amount": .50, "quote_check": "ignored synthetic label",
        "plan": {"amount": Decimal(".50"), "gas_usd": .02,
                 "fee_pct": .30, "slippage_pct": .10001},
        "evidence": {"quote_full": True, "quote_status": "verified",
                     "quote_usdc_price": None, "impact_pct": 1,
                     "entry_quote_raw": 500_000, "tokens_quote_raw": 7,
                     "return_quote_raw": 515_001},
    }
    expected = {
        "principal": 500_000, "tokens": 7, "back": 515_001, "gas": 20_000,
        "rate": None, "fee_pct": Decimal(".30"), "slippage_pct": Decimal(".10001"),
        "impact_ok": True,
    }
    assert extract(sample) == expected
    row = deepcopy(sample)
    row["plan"] = {"amount": .5}
    assert extract(row) == dict(expected, gas=None, fee_pct=None, slippage_pct=None)
    row["plan"]["gas_usd"] = None
    assert extract(row)["gas"] is None
    row["plan"]["gas_usd"] = Decimal(".0300")
    row["evidence"].update(impact_pct=Decimal("1.00000000001"), tokens_quote_raw=2**64 - 1)
    assert extract(row) == dict(expected, gas=30_000, tokens=2**64 - 1, impact_ok=False,
                                fee_pct=None, slippage_pct=None)
    count = 4

    def rejected(record):
        try:
            extract(record)
        except ValueError:
            return
        raise AssertionError("Invalid monetary row accepted")

    row = deepcopy(sample)
    row["amount"] = row["plan"]["amount"] = .82
    row["evidence"]["entry_quote_raw"] = 820_000
    assert extract(row) == dict(expected, principal=820_000)
    row["plan"]["gas_usd"] = .03
    rejected(row)
    del row["plan"]["gas_usd"]
    assert extract(row)["gas"] is None
    row["amount"] = row["plan"]["amount"] = .75
    row["evidence"]["entry_quote_raw"] = 750_000
    rejected(row)
    count += 4

    missing = object()
    raw_bad = (missing, True, 0, -1, 2**64, 1.0, "1")
    near = Decimal(".5000000000000000000000000000000000000001")
    for section, key, bad in (
        (None, "reference_only", (missing, False, 1)),
        (None, "entered", (missing, True, 0)),
        (None, "quote_coverage", (missing, False, 1)),
        (None, "amount", (missing, True, .500001, ".50", float("nan"), near)),
        (None, "plan", (missing, "display only")),
        (None, "evidence", (missing, None)),
        ("plan", "amount", (missing, .499999, near)),
        ("plan", "gas_usd", (False, 0, .01, .020001, ".02", float("inf"))),
        ("plan", "fee_pct", (False, -1, Decimal("NaN"))),
        ("plan", "slippage_pct", ("0.1", 101)),
        ("evidence", "quote_full", (missing, False, 1)),
        ("evidence", "quote_status", (missing, "incomplete")),
        ("evidence", "quote_usdc_price", (missing, 1, .999, False)),
        ("evidence", "impact_pct", (missing, None, False, -1, 101, float("nan"))),
        ("evidence", "entry_quote_raw", raw_bad + (820_000,)),
        ("evidence", "tokens_quote_raw", raw_bad),
        ("evidence", "return_quote_raw", raw_bad),
    ):
        for value in bad:
            row = deepcopy(sample)
            target = row if section is None else row[section]
            if value is missing:
                target.pop(key)
            else:
                target[key] = value
            rejected(row)
            count += 1
    return count
