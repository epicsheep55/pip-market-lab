"""Consistency checks for an anonymous synthetic quote. All values in integer micro-units."""

FIELDS = ("principal", "fee", "amount", "back", "threshold", "ceiling")
MAX_SAFE = (1 << 53) - 1


def _safe(value):
    return type(value) is int and -MAX_SAFE <= value <= MAX_SAFE


def validate(row):
    """Validate supplied values only. A negative ceiling means no feasible nonnegative fee."""
    if type(row) is not dict or type(row.get("quote")) is not bool or not all(k in row for k in FIELDS):
        raise ValueError("Explicit quote status and all monetary fields are required")
    principal, fee, amount, back, threshold, ceiling = (row[k] for k in FIELDS)
    if not _safe(principal) or principal <= 0 or not _safe(fee) or fee < 0:
        raise ValueError("Expected positive principal and nonnegative fee in integer micro-units")
    floor = principal - principal // 20
    if not _safe(threshold) or threshold != floor + 2*fee:
        raise ValueError("Inconsistent recovery threshold")
    if not row["quote"]:
        if amount is not None or back is not None or ceiling is not None:
            raise ValueError("Unquoted amounts and ceiling must be null")
        return
    if not _safe(amount) or amount != principal or not _safe(back) or back <= 0:
        raise ValueError("Quoted amounts must match the principal and a positive return")
    if not _safe(ceiling) or ceiling != (back-floor) // 2:
        raise ValueError("Inconsistent equal per-side fee ceiling")


def changes(previous, row):
    """List differing monetary fields in schema order, without editing either record."""
    validate(previous)
    validate(row)
    return [field for field in FIELDS if previous[field] != row[field]]
