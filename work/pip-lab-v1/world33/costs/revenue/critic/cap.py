"""PIP-533 follow-up. Compare the frozen original and revised status logic."""
from fractions import Fraction as F


def _run(scenario, sales, due, default, claim):
    terms = dict(base="gross", capital="100", entry_pct="1", pool_pct="10",
                 share_pct="20", cap="130", collection_pct="2", periods=3)
    rows = [
        dict(period=1, gross=sales, refunds="0", exclusions="0", due=1,
             paid_at=1, default_at=None),
        dict(period=2, gross=claim, refunds="0", exclusions="0", due=due,
             paid_at=None, default_at=default),
    ]
    return scenario(terms, rows, 2)


def check_v2(before, after):
    checks = 0
    for sales in ("6500", "6499.99"):
        paid = F(sales) / 50
        remaining = 130 - paid
        for due, default, claim, original in (
            (2, None, "1000", "overdue"),
            (3, None, "1000", "scheduled"),
            (2, 2, "1000", "defaulted"),
            (2, None, "0", "zero"),
        ):
            prior = _run(before, sales, due, default, claim)
            now = _run(after, sales, due, default, claim)
            case = (sales, original)
            for name in ("initial_outlay", "gross_paid", "cap_remaining", "collection_fee",
                         "cash_received", "recovered_face", "face_gap", "outlay_gap",
                         "surplus", "net_cash", "outlay_recovered_at"):
                assert prior[name] == now[name], (case, name)
            assert now["cap_remaining"] == remaining and now["gross_paid"] == paid, case
            assert now["cash_received"] == paid * F(49, 50), case
            assert now["actual_profit"] is None and now["hypothetical"] is True, case
            assert len(prior["details"]) == len(now["details"]) == 2, case
            before_line = prior["details"][1]
            after_line = now["details"][1]
            assert before_line["status"] == original, case
            assert now["details"][0]["status"] == "paid", case
            assert before_line["entitlement"] == after_line["entitlement"] == F(claim) / 50
            for key in ("gross_paid", "collection_fee", "cash_received"):
                assert before_line[key] == after_line[key] == 0, (case, key)
            assert after_line["default_at"] == default and after_line["paid_at"] is None, case
            if remaining == 0 and original in ("scheduled", "overdue"):
                assert after_line["status"] == "capped" and after_line["clipped"] is True, case
                assert after_line["schedule_status"] == original, case
            else:
                assert after_line["status"] == original, case
                assert after_line["clipped"] is False, case
            checks += 1
    return checks
