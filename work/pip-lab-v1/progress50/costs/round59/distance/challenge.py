"""Fictional inputs only. Report categories of failure without record content."""
from copy import deepcopy


def tests(validate):
    a = dict(batch="red", id="same", principal="500000", buy_min="13",
             sale_input="13", back="41", state="provisional", admissible=False)
    b = dict(a, batch="blue", buy_min="17", sale_input="17", back="59")
    c = dict(a, id="separate")
    ra, rb, rc = ("red", "same"), ("blue", "same"), ("red", "separate")
    va, vb = ("500000", "13", "41"), ("500000", "17", "59")
    oa = dict(principal=500_000, units=13, back=41)
    ob = dict(principal=500_000, units=17, back=59)
    expected = {ra: va, rb: vb, rc: va}
    good = (
        ([a], {ra: va}, [oa]),
        ([b, a], {ra: va, rb: vb}, [ob, oa]),
        ([a, c], {rc: va, ra: va}, [oa, oa]),
        ([c, b, a], expected, [oa, ob, oa]),
        ([dict(a, buy_min="1", sale_input="1", back="1")], {ra: ("500000", "1", "1")},
         [dict(principal=500_000, units=1, back=1)]),
    )
    for rows, reference, wanted in good:
        inputs = deepcopy((rows, reference))
        output = validate(*inputs)
        if inputs != (rows, reference):
            raise AssertionError("Modified accepted input")
        if type(output) is not list or output != wanted or not all(
                type(item) is dict and all(type(amount) is int for amount in item.values())
                for item in output):
            raise AssertionError("Output is not the ordered anonymous integer projection")

    # In these paired tests the sums of each amount column are unchanged.
    # A multiset check misses a whole-row swap and an ID-only index loses a batch.
    invalid = [
        ("cross-batch swap", [dict(a, batch="blue"), dict(b, batch="red"), c], expected),
        ("reversed sales", [dict(a, back="59"), dict(b, back="41"), c], expected),
        ("reassigned lots", [dict(a, buy_min="17", sale_input="17"),
                             dict(b, buy_min="13", sale_input="13"), c], expected),
        ("offset proceeds", [dict(a, back="42"), dict(b, back="58"), c], expected),
        ("offset lots", [dict(a, buy_min="14", sale_input="14"),
                         dict(b, buy_min="16", sale_input="16"), c], expected),
        ("duplicate instead of identical distinct row", [a, b, a], expected),
        ("duplicate after complete set", [a, b, c, b], expected),
        ("missing identical row", [a, b], expected),
        ("unexpected identity", [a, b, c], {ra: va, rb: vb}),
        ("expected batch mismatch", [a], {rb: va}),
        ("buy and sale quantities differ", [dict(a, sale_input="12")], {ra: va}),
        ("wrong agreed principal", [dict(a, principal="499999")], {ra: ("499999", "13", "41")}),
        ("nonprovisional state", [dict(a, state="receipt")], {ra: va}),
        ("unexpected receipt field", [dict(a, receipt=None)], {ra: va}),
        ("unavailable state", [dict(a, state="unavailable")], {ra: va}),
        ("admitted", [dict(a, admissible=True)], {ra: va}),
        ("numeric false", [dict(a, admissible=0)], {ra: va}),
        ("unknown admissibility", [dict(a, admissible=None)], {ra: va}),
        ("empty both", [], {}),
        ("missing rows", None, {ra: va}),
        ("tuple rows", (a,), {ra: va}),
        ("nonrecord", [None], {ra: va}),
        ("missing reference", [a], None),
        ("list reference", [a], [(ra, va)]),
        ("string key", [a], {"red": va}),
        ("wrong key length", [a], {("red",): va}),
        ("wrong reference tuple length", [a], {ra: va[:2]}),
        ("list of amounts", [a], {ra: list(va)}),
        ("unknown reference amounts", [a], {ra: None}),
    ]
    for field in a:
        invalid.append(("absent record field", [{k: v for k, v in a.items() if k != field}], {ra: va}))
    for field, index in (("batch", 0), ("id", 1)):
        for bad in (None, "", " ", " padded", "padded ", False, 3):
            key = list(ra)
            key[index] = bad
            invalid.append(("malformed matching identity", [dict(a, **{field: bad})], {tuple(key): va}))
    numbers = ("0", "01", "-1", "+1", " 1", "1 ", "1\n", "1.0", "1e1", "1_0",
               "１", "١", 1, 1.0, True, None, "")
    for value in numbers:
        # A mutually consistent malformed value is still invalid.
        invalid.append(("noncanonical unit pair", [dict(a, buy_min=value, sale_input=value)],
                        {ra: ("500000", value, "41")}))
        invalid.append(("noncanonical reverse", [dict(a, back=value)], {ra: ("500000", "13", value)}))
        invalid.append(("noncanonical principal", [dict(a, principal=value)], {ra: (value, "13", "41")}))
    for index, field in enumerate(("principal", "buy_min", "back")):
        text = va[index]
        changed = list(va)
        changed[index] = int(text)
        invalid.append(("reference amount not text", [a], {ra: tuple(changed)}))
        invalid.append(("record amount not text", [dict(a, **{field: int(text)})], {ra: va}))
    failures = []
    for category, rows, reference in invalid:
        inputs = deepcopy((rows, reference))
        try:
            validate(*inputs)
        except ValueError:
            pass
        except Exception as exc:
            failures.append((category, type(exc).__name__))
        else:
            failures.append((category, "accepted"))
        if inputs != (rows, reference):
            failures.append((category, "modified rejected input"))
    if failures:
        raise AssertionError(failures)
    return len(good) + len(invalid)
