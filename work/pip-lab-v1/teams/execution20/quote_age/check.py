"""Compare one synthetic, pre-matched quote at a final check. No execution."""

_TIMES = ("observed_ms", "received_ms", "decision_ms", "checked_ms")
_POSITIVE = ("requested", "quoted", "expected", "current")
_FIELDS = (*_TIMES, "max_age_ms", *_POSITIVE)


def _result(status: str, reason: str, age: int | None = None) -> dict:
    return {"status": status, "reason": reason, "age_ms": age}


def assess(record: dict) -> dict:
    """Check the quote only. All nine fields must be integers on one basis."""
    if type(record) is not dict or record.keys() - _FIELDS:
        return _result("invalid", "Expected one quote with no extra fields.")

    missing = [key for key in _FIELDS if record.get(key) is None]
    if missing:
        return _result("incomplete", "Missing " + ", ".join(missing) + ".")

    invalid = [
        key for key in _FIELDS
        if type(record[key]) is not int or record[key] < (1 if key in _POSITIVE else 0)
    ]
    if invalid:
        return _result("invalid", "Invalid " + ", ".join(invalid) + ".")

    observed, received, decision, checked = (record[key] for key in _TIMES)
    if not observed <= received <= decision <= checked:
        return _result("invalid", "Observation, receipt, decision and check are out of order.")

    age = checked - observed
    problems = []
    if age > record["max_age_ms"]:
        problems.append(("stale", "Quote expired before the final check."))
    if record["quoted"] != record["requested"]:
        problems.append(("size_changed", "Quote covers a different quantity."))
    elif record["current"] != record["expected"]:
        problems.append(("price_changed", "Total changed for the same quantity."))
    if problems:
        return _result(problems[0][0], " ".join(reason for _, reason in problems), age)
    return _result("ok", "Quote matches at the check. A fill is unproven.", age)
