"""Optional task-local observation for one quote attempt. No logger or candidate fields."""
from contextlib import contextmanager
from contextvars import ContextVar

_split_seen = ContextVar("_split_seen", default=None)


@contextmanager
def capture_split():
    """Wrap exactly one attempted pair in the same task. Read the list after exit."""
    codes = []
    token = _split_seen.set("")
    try:
        yield codes
    finally:
        code = _split_seen.get()
        _split_seen.reset(token)
        if code:
            codes.append(code)


def _split_code(step, audited, entry):
    if type(audited) is not bool or type(entry) is not bool:
        return "unknown"
    prefix = ("entry_" if entry else "exit_") + ("candidate_" if audited else "bridge_")
    if type(step) is not dict or any(type(k) is not str for k in step) or "bps" not in step:
        return prefix + "unknown"
    bps, choices = step["bps"], step.get("candidateSwaps")
    if type(bps) is not int or (choices is not None and type(choices) is not list):
        return prefix + "malformed"
    bad = not 0 < bps <= 10_000
    if choices:
        return prefix + ("both" if bad else "alternatives") + ("3" if len(choices) == 3 else "_other")
    return prefix + ("bad_bps" if bad else "unknown")


def _note_split(step, audited, entry):
    # Call only inside the existing refusal. Never change or replace its error.
    try:
        if _split_seen.get() == "":
            _split_seen.set(_split_code(step, audited, entry))
    except Exception:
        pass
