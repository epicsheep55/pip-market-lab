"""Independent denomination cases. No market data or application imports."""
from pathlib import Path
import runpy

_seed = runpy.run_path(str(Path(__file__).resolve().parents[1] / "seed.py"))
_forms = ("integer", "digits", "inherit_mint", "other_units", "no_amount",
          "no_platform", "null_platform")
_implicit = {"no_amount", "no_platform", "null_platform"}


def _expect(method, form):
    if form in ("mint_conflict", "wrong_side"):
        return "hold", "original_hold", "Fee headers conflict with the stated deduction."
    if form in _implicit:
        return "keep", "consistent", "No declared amount. The path balances but actual fees remain unknown."
    if method == "metis":
        return "hold", "ambiguous", "Output is reduced but the explicit amount names input units."
    if form == "other_units":
        return "hold", "contradiction", "Amount in the stated currency differs from the observed reduction."
    return "keep", "consistent", "Declared amount and currency agree with the single reduction."


def _row(side, method, form):
    name = f"{side}_{method}_{form}"
    row = _seed["seed"](name, *_expect(method, form))
    quote = row[side]
    first = quote["routePlan"][0]["swapInfo"]
    last = quote["routePlan"][-1]["swapInfo"]
    src, dst = quote["inputMint"], quote["outputMint"]
    raw = int(quote["inAmount"])
    gross = raw if form == "same_count" else int(last["outAmount"])
    last["outAmount"] = str(gross)
    charge_in, charge_out = raw // 100, gross // 100
    assert (charge_in == charge_out) == (form == "same_count")
    input_deducted = method == "input"
    first["inAmount"] = str(raw - charge_in if input_deducted else raw)
    net = gross if input_deducted else gross - charge_out
    quote["outAmount"] = str(net)
    quote["otherAmountThreshold"] = str(net * 9926 // 10000)
    currency = dst if method == "output" or form == "wrong_side" else src
    visible, other = (charge_in, charge_out) if input_deducted else (charge_out, charge_in)
    declared = other if form == "other_units" else visible
    platform = dict(feeBps=100, feeMint=currency, amount=declared if form == "integer" else str(declared))
    quote.update(feeMint=currency, feeBps=100, platformFee=platform)
    if form == "inherit_mint":
        del platform["feeMint"]
    elif form == "no_amount":
        del platform["amount"]
    elif form == "no_platform":
        del quote["platformFee"]
    elif form == "null_platform":
        quote["platformFee"] = None
    elif form == "mint_conflict":
        platform["feeMint"] = dst if currency == src else src
    if side == "buy":
        row["sale"] = _seed["leg"](int(quote["otherAmountThreshold"]), False)
    return row


def cases():
    for side in ("buy", "sale"):
        for method in ("input", "output", "metis"):
            for form in _forms:
                yield _row(side, method, form)
        yield _row(side, "input", "mint_conflict")
        yield _row(side, "output", "mint_conflict")
        yield _row(side, "input", "wrong_side")
        yield _row(side, "metis", "same_count")


if __name__ == "__main__":
    from collections import Counter
    assert __debug__
    rows = list(cases())
    assert len(rows) == len({r["id"] for r in rows}) == 50
    assert rows == list(cases())
    assert Counter(r["kind"] for r in rows) == {
        "consistent": 30, "ambiguous": 10, "contradiction": 4, "original_hold": 6,
    }
    for row in rows:
        assert row["sale"]["inAmount"] == row["buy"]["otherAmountThreshold"]
        q = row[row["id"].split("_")[0]]
        first, last = (q["routePlan"][i]["swapInfo"] for i in (0, -1))
        debit = int(q["inAmount"]) - int(first["inAmount"])
        credit = int(last["outAmount"]) - int(q["outAmount"])
        assert (debit > 0) != (credit > 0)
        assert debit + credit == int(q["inAmount"] if debit else last["outAmount"]) // 100
    print("50 synthetic denomination cases:", dict(Counter(r["kind"] for r in rows)))
