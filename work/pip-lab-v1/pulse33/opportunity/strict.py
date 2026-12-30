"""Published interface for a single unverified private exchange close.

Keep the earlier parser for replay only. Require two independently sourced unit
declarations. A caller cannot establish either permission or provenance by code.
"""
from pathlib import Path
import runpy

_parser = runpy.run_path(str(Path(__file__).resolve().with_name("adapter.py")))
FIELDS = _parser["FIELDS"]


def _check(permitted, unit):
    if permitted is not True:
        raise ValueError("authorization_required")
    if type(unit) is not str or unit not in ("agorot","ILS"):
        raise ValueError("documented_unit_required")


def _match(record, unit):
    if record["unit"] != unit:
        raise ValueError("documented_unit_conflict")
    return record


def read_close(row, *, as_of_utc, permitted=False, documented_unit=None):
    _check(permitted, documented_unit)
    return _match(_parser["read_close"](row,as_of_utc=as_of_utc,permitted=True),documented_unit)


def read_export(payload, *, columns, context, as_of_utc, permitted=False, documented_unit=None):
    _check(permitted, documented_unit)
    if type(columns) is not dict or "unit" not in columns:
        raise ValueError("row_unit_required")
    record = _parser["read_export"](payload,columns=columns,context=context,
                                    as_of_utc=as_of_utc,permitted=True)
    return _match(record,documented_unit)
