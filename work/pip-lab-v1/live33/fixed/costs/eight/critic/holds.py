"""Synthetic quote binding and withholding. No trade or sizing inference."""


def tests(fn) -> int:
    count = 0
    pair = dict(entry=600_000, buy_min=123, sell_in=123, sell_min=651_269)
    terms = dict(p=600_000, sol="60", rate="1", buy=50_000, sell=50_000,
                 rent=754_475, reserve=1_508_950)

    def run(expect="hold", **changes):
        nonlocal count
        inputs = dict(terms, pair=pair.copy())
        inputs.update(changes)
        count += 1
        try:
            output = fn(*(inputs[key] for key in (*terms, "pair")))
        except ValueError:
            if expect != "reject":
                raise
            return
        if expect == "reject":
            raise AssertionError(("malformed pair accepted", count))
        if type(output) is not dict or "status" not in output or "restores" not in output:
            raise AssertionError(("missing comparison fields", count))
        if expect == "hold":
            if output["status"] == "conditional" or output["restores"] is not None:
                raise AssertionError(("unsupported recovery claim", count))
        elif output["status"] != "conditional" or output["restores"] is not expect:
            raise AssertionError(("valid binding lost", count))

    run(True)
    run(False, pair=dict(pair, sell_min=651_268))
    for wrong in (dict(entry=599_999), dict(entry=800_000), dict(sell_in=122),
                  dict(buy_min=124), dict(sell_in=600_000)):
        run(pair=dict(pair, **wrong))
    for field in ("pair", "buy", "sell", "rent", "reserve"):
        run(**{field: None})
    for field in pair:
        partial = pair.copy()
        del partial[field]
        run(pair=partial)
        run(pair=dict(pair, **{field: None}))
    # The 80-cent plan is cut under these terms. Neither the nominal pair
    # nor one relabeled with the revised amount can validate the old lot.
    for entry in (800_000, 706_463):
        run(p=800_000, pair=dict(pair, entry=entry, sell_min=900_000))
    for field in pair:
        for bad in (True, 0, 2**64):
            run("reject", pair=dict(pair, **{field: bad}))
    run("reject", pair=dict(pair, reported_cost=0))
    return count
