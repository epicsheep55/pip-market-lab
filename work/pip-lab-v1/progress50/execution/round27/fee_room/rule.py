"""Validate supplied costs only. All totals are integer micro-USDC."""

_TERMS = ("principal", "entry_fees", "rent", "sale_minimum", "exit_fees")
_FEES = ("network", "priority", "setup", "other")
_DETAIL = ("units", "denomination", "micro_usdc", "included")


def _fields(record, names):
    return (type(record) is dict and len(record) == len(names)
            and all(type(key) is str and key in names for key in record))


def _amount(n):
    return type(n) is int and n >= 0


def _charge(item):
    if _amount(item):
        return item, ""
    if not _fields(item, _DETAIL):
        return None, "shape"
    units, denomination, value, included = (item[k] for k in _DETAIL)
    if not _amount(units) or (value is not None and not _amount(value)):
        return None, "amount"
    if type(included) is not bool:
        return None, "inclusion"
    if type(denomination) is not str or denomination not in ("micro_usdc", "lamports"):
        return None, "denomination"
    if denomination == "micro_usdc":
        if value is not None and value != units:
            return None, "mismatch"
        value = units
    elif value is not None and (value == 0) != (units == 0):
        return None, "mismatch"
    if included or units == 0:
        return 0, ""
    if value is None:
        return None, "unpriced"
    return value, ""


def _evaluate(terms):
    if not _fields(terms, _TERMS):
        return ("terms_fields",), None
    errors = []
    p, rent, sale = (terms[k] for k in ("principal", "rent", "sale_minimum"))
    if not _amount(p) or p != 500000:
        errors.append("principal")
    if not _amount(rent):
        errors.append("rent")
    if not _amount(sale) or sale == 0:
        errors.append("sale_minimum")
    fees = {"entry": 0, "exit": 0}
    for side in fees:
        record = terms[side + "_fees"]
        if not _fields(record, _FEES):
            errors.append(side + "_fields")
            continue
        for kind in _FEES:
            amount, issue = _charge(record[kind])
            if issue:
                errors.append(side + "_" + kind + "_" + issue)
            else:
                fees[side] += amount
    if errors:
        return tuple(errors), None
    return (), {"entry_fee": fees["entry"], "rent": rent,
                "debit": p + fees["entry"] + rent, "exit_fee": fees["exit"],
                "net_minimum": sale - fees["exit"]}


def check(terms):
    return _evaluate(terms)[0]


def totals(terms):
    errors, result = _evaluate(terms)
    if errors:
        raise ValueError(errors)
    return result
