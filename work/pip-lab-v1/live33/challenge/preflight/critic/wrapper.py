"""PIP-470. Reuse the original fabricated mixed-refusal example at export.

No hourly run. The independent synthetic receipts come from the original
decision and leg lists before any export is altered. Real custody is untested.
"""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
WRAPPER = HERE.parents[2] / "ideas" / "next" / "validated.py"
PIN = "22fce0433550d555be6c5bbff5e0d6a8659287c896e17dad0249a34c9407796a"
FIXTURE = "e27ac91f9698ff555db1c59f8d811b1d05e5f8a03156e234d82d78c8bfe68d65"


def receipt(items):
    """Independent encoding of the observer's exact Decimal representation."""
    def encode(value):
        if isinstance(value, D):
            return {"decimal": str(value)}
        if isinstance(value, dict):
            return {key: encode(val) for key, val in value.items()}
        if isinstance(value, (list, tuple)):
            return [encode(v) for v in value]
        return value
    body = json.dumps(encode(items), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(body.encode("ascii")).hexdigest()


def verify():
    assert sha256(WRAPPER.read_bytes()).hexdigest() == PIN
    assert sha256((HERE / "attack.py").read_bytes()).hexdigest() == FIXTURE
    old = runpy.run_path(str(HERE / "attack.py"))
    api = runpy.run_path(str(WRAPPER))
    verify_export = api["verify_export"]
    extra, arm_set = old["EXTRA"], old["ARMS"]
    appointments = {2184*b + 30*j for b in range(4) for j in range(25)} | {extra}
    records = [old["receipt"](d, arm, "gain" if d != extra else
                              ("refusal" if arm[0] == "kucoin" else "loss"))
               for d in sorted(appointments) for arm in arm_set]

    def review(d, admitted):
        choice = ("BNB", 24) if admitted else ("", 0)
        item = dict(d=d, known_by=d*3600+1800, kucoin=choice, binance=choice,
                    status="admitted" if admitted else "blank")
        if admitted:
            item["prior_ok"] = (True,) * 4
        return item

    reviews = [review(d, d in appointments) for d in range(0, 8736, 6)]
    trusted = {"decisions": receipt(reviews), "bookings": receipt(records)}

    def export(log, legs):
        # Let even a corrupted claim carry internally consistent totals. This
        # isolates whether the original external receipts actually block it.
        cash = old["endings"](legs)
        result = api["BASE"]["endpoint"](log, legs, cash)
        return dict(synthetic=True, real_authority=False, fresh_sales=0, withheld=False,
                    at_hour=8736, causes=(), reviews=log, records=legs, unresolved=(),
                    retained_cash=cash, outstanding=D(0), result=result)

    initial = export(reviews, records)
    assert verify_export(initial, trusted) is True and not initial["result"]["passed"]
    assert initial["result"]["protected"][0] == D("-.0770634")
    omitted = [r for r in records if r["d"] != extra]
    hidden = [review(extra, False) if r["d"] == extra else r for r in reviews]
    refused = [old["receipt"](extra, (r["feed"], r["micro"]), "refusal")
               if r["d"] == extra else r for r in records]
    renamed = [dict(r, symbol="ZEC") if r["d"] == 0 else r for r in records]
    revised = [dict(r, kucoin=("ZEC", 24), binance=("ZEC", 24))
               if r["d"] == 0 else r for r in reviews]
    # A coherent, unbooked disagreement leaves the legs and cash untouched.
    # It must still fail validation of the separately preserved decision list.
    edited = [dict(r, kucoin=("ZEC", 24), status="disagree") if r["d"] == 6 else r
              for r in reviews]
    blocked = {}
    for name, log, legs in (
        ("omit_mixed_group", hidden, omitted),
        ("replace_losses_with_refusals", reviews, refused),
        ("rename_all_four_legs", revised, renamed),
        ("edit_unbooked_decision", edited, records),
    ):
        data = export(log, legs)
        assert data["result"]["counts"] == (25,) * 4
        if name in {"omit_mixed_group", "replace_losses_with_refusals"}:
            assert data["result"]["passed"] and data["result"]["protected"][0] == D(".1073736")
        try:
            verify_export(data, trusted)
        except ValueError as exc:
            reason = "unmatched decision receipt" if legs is records else "bookings differ from receipt"
            assert str(exc) == reason
            blocked[name] = reason
        else:
            raise AssertionError("Corrupted export accepted: " + name)
    assert trusted == {"decisions": receipt(reviews), "bookings": receipt(records)}
    assert verify_export(initial, trusted) is True
    return dict(wrapper=PIN, original_verified=True, original_passed=False,
                original_protected="-.0770634", false_pass_protected=".1073736",
                false_passes_blocked=2, blocked=blocked, hourly_runs=0, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
