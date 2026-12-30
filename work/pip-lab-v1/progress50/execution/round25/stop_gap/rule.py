"""Validate normalized migration evidence without consulting votes or quotes."""
from fractions import Fraction
from math import isfinite


def _seconds(value):
    if type(value) is int and value > 0:
        return Fraction(value)
    if type(value) is float and isfinite(value) and value > 0:
        return Fraction(str(value))
    return None


def check(x):
    if type(x) is not dict:
        return ("migration_record",)
    errors = []
    for key, expected, code in (
        ("dex", "pumpswap", "migration_venue"),
        ("migration_source", "Solana finalized · PumpSwap", "migration_source"),
        ("migration_verified", True, "migration_verified"),
        ("migration_coverage", True, "migration_coverage"),
    ):
        value = x.get(key)
        if type(value) is not type(expected) or value != expected:
            errors.append(code)
    for key in ("mint", "pool"):
        value = x.get(key)
        evidence = x.get("migration_" + key)
        if (type(value) is not str or not value or any(c.isspace() for c in value)
                or type(evidence) is not str or value != evidence):
            errors.append("migration_" + key)
    if type(x.get("mint")) is str and type(x.get("pool")) is str and x["mint"] == x["pool"]:
        errors.append("migration_identity")
    at, evidence_at = _seconds(x.get("at")), _seconds(x.get("migration_at"))
    if at is None or evidence_at is None or not 0 <= at - evidence_at <= 90:
        errors.append("migration_time")
    return tuple(errors)
