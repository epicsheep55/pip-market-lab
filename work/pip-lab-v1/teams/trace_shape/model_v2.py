"""Require complete independent verification before using the first symbolic model."""
from dataclasses import fields

import model as original
from model import IndependentChecks, INCONCLUSIVE, NO_DETAIL, OBSERVED, REPORT_ONLY


REQUIRED = frozenset(field.name for field in fields(IndependentChecks))


def describe(facts, checked):
    if type(checked) is not IndependentChecks:
        return NO_DETAIL
    observed = vars(checked)
    if (observed.keys() != REQUIRED or any(type(key) is not str for key in observed)
            or any(observed[name] is not True for name in REQUIRED)):
        return NO_DETAIL
    return original.describe(facts, checked)
