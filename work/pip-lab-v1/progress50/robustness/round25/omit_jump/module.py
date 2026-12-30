"""Check the eight matched source accounts, using recorded account rows only."""
from decimal import Decimal
from itertools import product
from re import fullmatch


def _number(row, field, count=False):
    text = row.get(field)
    pattern = r"[0-9]+" if count else r"[0-9]+(?:\.[0-9]+)?"
    if not isinstance(text, str) or not fullmatch(pattern, text):
        raise ValueError(f"Invalid {field} for matched account")
    return int(text) if count else Decimal(text)


def check(accounts, sales, reviews):
    sources = ("kucoin", "binance")
    keys = list(product(("full", "restart"), sources, ("0", "200")))
    pairs = {key: {} for key in keys}
    for row in accounts:
        if not isinstance(row, dict):
            raise ValueError("Invalid account row")
        signal, execution = row.get("signal"), row.get("execution")
        if signal not in sources or execution not in sources:
            raise ValueError("Unknown account source")
        if signal != execution:
            continue
        key = (row.get("window"), signal, row.get("micro"))
        mode = row.get("mode")
        if key not in keys or mode not in ("daily", "continuation"):
            raise ValueError(f"Unexpected matched account {key} {mode}")
        if mode in pairs[key]:
            raise ValueError(f"Duplicate matched account {key} {mode}")
        pairs[key][mode] = row

    cases = []
    for key, pair in pairs.items():
        if len(pair) != 2:
            raise ValueError(f"Missing matched account for {key}")
        window, source, micro = key
        longer, daily = pair["continuation"], pair["daily"]
        gaps = sum(_number(r, k, True) for r in (longer, daily)
                   for k in ("missing", "unresolved"))
        n = _number(longer, "sales", True)
        cash = _number(longer, "cash")
        passive = _number(longer, "passive")
        if passive != _number(daily, "passive"):
            raise ValueError(f"Inconsistent passive comparator for {key}")
        deltas = {"cash": cash - 8, "passive": cash - passive,
                  "daily": cash - _number(daily, "cash")}
        margins = {k: format(v, "+f") if not gaps else None for k, v in deltas.items()}
        flags = {k: v > 0 if not gaps else None for k, v in deltas.items()}
        flags["sales_100"] = n >= 100 if window == "full" else None
        passed = not gaps and all(flag is not False for flag in flags.values())
        cases.append(dict(window=window, source=source, micro=micro, sales=n,
                          complete=not gaps, margins=margins, flags=flags, passed=passed))
    return {"passed": all(c["passed"] for c in cases), "checked": len(cases), "cases": cases}
