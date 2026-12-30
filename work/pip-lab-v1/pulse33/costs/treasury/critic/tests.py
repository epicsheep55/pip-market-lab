"""Read-only adversarial checks for the four purely fictional cases."""
from copy import deepcopy


def tests(check, rounding):
    demo = dict(days=28, discount_pct="4.000", investment_pct="4.068", price_per_100="99.688889",
                cases=[])
    for fee in (100, 500):
        demo["cases"].append(dict(budget_cents=800, fee_each_cents=fee, funded=False, face_cents=0,
            debit_cents=0, idle_cents=800, gross_discount_cents=None, received_cents=None,
            net_cents=None, ending_cents=800))
        demo["cases"].append(dict(budget_cents=4_000_000, fee_each_cents=fee, funded=True,
            face_cents=3_990_000, debit_cents=3_977_587+fee, idle_cents=22_413-fee,
            gross_discount_cents=12_413, received_cents=3_990_000-fee,
            net_cents=12_413-2*fee, ending_cents=4_012_413-2*fee))
    result = dict(research_only=True, orders=0, historical=None, observations=0,
                  source={"http":503}, illustration=demo)
    assert check(result) == 4
    assert rounding() == ((10, 99689, 99690), (399, 3977587, 3977631))
    count = 2

    def reject(changed):
        nonlocal count
        try:
            check(changed)
        except ValueError:
            count += 1
        else:
            raise AssertionError("mutated claim passed")

    for field, value in (("observations", 1), ("historical", []), ("research_only", 1),
                         ("orders", False), ("source", {"http":200})):
        reject(dict(result, **{field:value}))
    for field, value in (("days", 27), ("discount_pct", "4.068"), ("investment_pct", "4.000"),
                         ("price_per_100", "99.688888"), ("price_per_100", "99.69"),
                         ("cases", demo["cases"][:-1]+[demo["cases"][0]])):
        reject(dict(result, illustration=dict(demo, **{field:value})))
    for i, field, value in (
        (0, "net_cents", 0), (2, "funded", 0), (0, "received_cents", 0),
        (2, "gross_discount_cents", 0), (0, "debit_cents", 100),
        (1, "face_cents", 4_000_000), (1, "debit_cents", 3_977_731),
        (1, "debit_cents", 3_977_686), (1, "idle_cents", 22_312),
        (1, "received_cents", 3_990_000), (3, "net_cents", 11_913),
        (3, "ending_cents", 4_011_414), (3, "gross_discount_cents", 12_414)
    ):
        obj = deepcopy(result)
        obj["illustration"]["cases"][i][field] = value
        reject(obj)
    return count
