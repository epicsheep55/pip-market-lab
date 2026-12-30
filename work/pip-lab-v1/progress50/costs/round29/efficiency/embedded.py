"""Paired recovery at the threshold, changing only charge inclusion or value."""


def _item(units, denomination, value, included):
    return dict(units=units, denomination=denomination, micro_usdc=value, included=included)


def _fixtures(sample):
    # Each leg starts at 12,500. Never infer a lamport exchange rate.
    single = (
        ("embedded micro", _item(1, "micro_usdc", 1, True), "within", 0),
        ("extra micro", _item(1, "micro_usdc", 1, False), "outside", 1),
        ("cash units supply value", _item(1, "micro_usdc", None, False), "outside", 1),
        ("embedded native unknown", _item(19, "lamports", None, True), "within", 0),
        ("extra native unknown", _item(19, "lamports", None, False), "unresolved", None),
        ("embedded native priced", _item(19, "lamports", 1, True), "within", 0),
        ("extra native priced", _item(19, "lamports", 1, False), "outside", 1),
        ("unknown inclusion", _item(19, "lamports", 1, None), "unresolved", None),
        ("inconsistent embedded cash", _item(1, "micro_usdc", 2, True), "unresolved", None),
        ("inconsistent extra native", _item(19, "lamports", 0, False), "unresolved", None),
        ("zero native positive cash", _item(0, "lamports", 1, True), "unresolved", None),
    )
    cases = []
    for side in ("entry", "exit"):
        for label, item, status, addition in single:
            packet = sample()
            terms = packet["terms"]
            terms["entry_fees"]["network"] = 12500
            terms["exit_fees"]["network"] = 12500
            terms[side + "_fees"]["other"] = item.copy()
            figures = None
            if addition is not None:
                figures = (12500 + (addition if side == "entry" else 0),
                           12500 + (addition if side == "exit" else 0),
                           475000 - addition)
            cases.append((side + " " + label, packet, status, figures))
    for entry_embedded, exit_embedded, status, figures in (
        (True, True, "within", (12500, 12500, 475000)),
        (True, False, "outside", (12500, 12501, 474999)),
        (False, True, "outside", (12501, 12500, 474999)),
        (False, False, "outside", (12501, 12501, 474998)),
    ):
        packet = sample()
        terms = packet["terms"]
        terms["entry_fees"]["network"] = 12500
        terms["exit_fees"]["network"] = 12500
        terms["entry_fees"]["other"] = _item(1, "micro_usdc", 1, entry_embedded)
        terms["exit_fees"]["other"] = _item(19, "lamports", 1, exit_embedded)
        cases.append((("both", entry_embedded, exit_embedded), packet, status, figures))
    return cases


def check(assess, sample):
    cases = _fixtures(sample)
    for label, packet, status, expected in cases:
        result = assess(packet)
        if result["status"] != status:
            raise AssertionError((label, "status", result["status"], status))
        figures = result["figures"]
        if expected is None:
            if figures is not None:
                raise AssertionError((label, "unresolved charges produced figures"))
            continue
        if type(figures) is not dict:
            raise AssertionError((label, "missing recovery"))
        actual = tuple(figures[key] for key in ("entry_fee", "exit_fee", "net_recovery"))
        if actual != expected or any(type(n) is not int for n in actual):
            raise AssertionError((label, actual, expected))
    return len(cases)
