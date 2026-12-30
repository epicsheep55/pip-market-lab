"""Adversarial copies of the supplied local tables. No file or provider calls."""
from copy import deepcopy


def tests(check, result, facts):
    count = 0

    def reject(record=result, inputs=facts):
        nonlocal count
        try:
            check(record, inputs)
        except ValueError:
            count += 1
        else:
            raise AssertionError("unsupported change survived")

    for key, value in (("orders", False), ("observations", 72), ("actual_eligibility", True)):
        reject(dict(result, **{key: value}))
    reject(dict(result, cases=result["cases"][:-1] + result["cases"][:1]))
    reject(inputs=dict(facts, observations=facts["observations"][1:]))
    reject(inputs=dict(facts, datekey="INDEX_DATE"))
    reject(inputs=dict(facts, observations=facts["observations"] + facts["observations"][:1]))
    for field, value in (("ROUND_B1_CLOSE_4WK_2", "0"), ("ROUND_B1_YIELD_4WK_2", "99.99"),
                         ("ROUND_B1_CLOSE_4WK_2", "3.625")):
        revised = deepcopy(facts)
        revised["observations"][0]["fields"][field] = value
        reject(inputs=revised)
    alt = deepcopy(facts)
    for row in alt["observations"]:
        fields = row["fields"]
        fields["ROUND_B1_CLOSE_4WK_2"] = fields["CS_4WK_CLOSE_AVG"]
        fields["ROUND_B1_YIELD_4WK_2"] = fields["CS_4WK_YIELD_AVG"]
    reject(inputs=alt)
    for field in ("debit_cents", "idle_cents", "received_cents", "face_cents",
                  "ending_cents", "net_cents", "gross_discount_cents", "discount_bps",
                  "equivalent_bps", "minimum_units", "break_even_bps"):
        revised = deepcopy(result)
        row = next(c for c in revised["cases"] if c["budget_cents"] == 4_000_000)["rows"][2]
        row[field] += 1
        reject(revised)
    for field in ("received_cents", "net_cents", "gross_discount_cents", "break_even_bps"):
        revised = deepcopy(result)
        row = next(c for c in revised["cases"] if c["budget_cents"] == 800)["rows"][0]
        row[field] = 0
        reject(revised)
    revised = deepcopy(result)
    revised["schedule"][0]["lag_7_date"] = revised["schedule"][0]["start"]
    reject(revised)
    return count
