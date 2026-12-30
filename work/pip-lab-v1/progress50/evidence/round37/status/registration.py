"""Structural check for one proposed paper slot. No source or reuse decision."""
from datetime import datetime
import re


_REFERENCES = ("rule", "profile", "source", "review")
_TIMES = ("frozen", "start", "end")
_KEYS = frozenset(_REFERENCES + _TIMES)
_SHA256 = re.compile(r"[0-9a-f]{64}")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _instant(value):
    if type(value) is not str or not _UTC.fullmatch(value):
        raise ValueError("expected an exact UTC second in YYYY-MM-DDTHH:MM:SSZ")
    return datetime.fromisoformat(value)


def validate(spec):
    """Validate only the seven fields. Separate checks must verify origin and prior use."""
    if type(spec) is not dict or any(type(k) is not str for k in spec) or spec.keys() != _KEYS:
        raise ValueError("preregistration requires precisely four references and three times")
    refs = [spec[k] for k in _REFERENCES]
    if not all(type(ref) is str and _SHA256.fullmatch(ref) for ref in refs):
        raise ValueError("expected lowercase SHA-256 references")
    if len(set(refs)) != len(refs):
        raise ValueError("all four references must differ")
    frozen, start, end = (_instant(spec[k]) for k in _TIMES)
    if not frozen < start < end:
        raise ValueError("freeze before the start and end strictly after it")
    return True
