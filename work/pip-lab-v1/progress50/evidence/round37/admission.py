"""PIP-361. Frozen exposure audit and an in-memory rehearsal, never a real enrollment."""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
_FLOOR = "2026-12-29T23:25:00Z"  # This proposal cannot be backdated ahead of its design.
SOURCES = {
    "../next_six/Plan.md":"b96eabcebe7578039985eb5a074ce703435d3a493b8e665143d30194379aae5e",
    "../next_six/Match.json":"bd75b116f051daeb257ad2b2fef06df1472004457e02e3a189482751d7c0c432",
    "coverage/README.md":"814f0e7f3cba177361496bfdf9533de72034a073f3ea0af44adb53d2822ac30d",
    "coverage/Shared.md":"6666f2e7cf34f8744b053d4d7c46cbc2642536e177968d57e8309da20606896a",
    "steps/window/Plan.md":"e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76",
}
_REG = run_path(str(HERE/"status/registration.py"))["validate"]
_TIME = run_path(str(HERE/"months/intervals.py"))
_CALENDAR = run_path(str(HERE/"calculator/calendar.py"))["proof"]
_WATCH = run_path(str(HERE/"progress_bars/watch.py"))["proof"]
_BLOCKED = [dict(start="2024-07-01",end="2026-12-28")]
_PARTIAL = dict(start="2026-12-28T20:00:00Z",end="2026-12-28T22:21:00Z",
                source="binance",role="incomplete",note="Primary histories were missing. Preserve the attempt.")
_RESERVED = dict(start="2026-12-29T23:23:00Z",end="2026-12-29T23:53:00Z",
                 source="reference",role="reserved",note="Plan dates only. Reserved for a separate market check.")


def _days(ranges):
    return sum((date.fromisoformat(b)-date.fromisoformat(a)).days for a,b in ranges)


def _read():
    docs = {}
    for name, fingerprint in SOURCES.items():
        path = (BASE/name).resolve()
        if not path.is_relative_to(BASE.parent) or not path.is_file():
            raise ValueError("Unavailable metadata")
        data = path.read_bytes()
        if sha256(data).hexdigest() != fingerprint:
            raise ValueError("Previously reviewed metadata changed")
        docs[name] = data
    match = json.loads(docs["../next_six/Match.json"])["comparison"]
    if match["complete"] is not False or match["primary_missing"] != 3:
        raise ValueError("Inconsistent missing record")
    return match


def blocklist():
    """Only verified prior exposure and separately protected dates. No inference about gaps."""
    partial = _read()
    windows = _CALENDAR()["windows"]
    watch = _WATCH()["observed"]
    used = [row for row in windows if row["role"] == "used"]
    total = _TIME["coalesce"](used)
    inputs = _TIME["coalesce"](windows)
    if total != [["2024-07-08","2026-12-28"]] or inputs != _TIME["coalesce"](_BLOCKED):
        raise ValueError("Exposure calendar requires a new independent review")
    by_venue = {}
    for name in ("binance","kucoin"):
        dates = _TIME["coalesce"]([r for r in used if r["source"] == name])
        by_venue[name] = dict(periods=dates,days=_days(dates))
    overlap = sum(r["days"] for r in by_venue.values()) - _days(total)
    if overlap != 487 or _days(total) != 903 or _days(inputs) != 910:
        raise ValueError("Prior exposure does not reconcile")
    return dict(scope="Known overlap and protected periods in the reviewed $8 studies.",
                utc="All intervals include the start and exclude the end.",
                outcomes=total, outcome_days=_days(total), venues=by_venue,shared_days=overlap,
                including_context=inputs, input_days=_days(inputs),records=windows,
                incomplete=[dict(_PARTIAL,missing=partial["primary_missing"])],
                reference=watch,reserved=[dict(_RESERVED)],floor=_FLOOR,
                other_periods="No presumption of fresh data. Independent source review required.")


def status():
    """No argument or caller-supplied history can serve as official registration."""
    catalog = blocklist()
    return dict(eligible=False,retained_slots=0,fresh_trades=0,live_authority=False,
                observed_history_days=catalog["outcome_days"],
                reason="No independently retained prospective paper registration in this release.")


def _intersects(x,y):
    return x["start"] < y["end"] and y["start"] < x["end"]


def _reason(spec, prior):
    if _TIME["conflicts"](_BLOCKED, spec["start"], spec["end"]):
        return "known_calendar"
    if _intersects(spec,_PARTIAL):
        return "incomplete_previous_attempt"
    if _intersects(spec,_RESERVED):
        return "separately_reserved"
    if spec["frozen"] < _FLOOR:
        return "preexisting_or_unknown_history"
    if any(spec["review"] == other["review"] for other in prior):
        return "review_already_used"
    if any(_intersects(spec,other) for other in prior):
        return "interval_already_reserved"
    if prior and spec["frozen"] < prior[-1]["frozen"]:
        return "backdated_registration"
    return None


def rehearse(spec,prior):
    """Only a consistency test. Caller-supplied state can never count as retained evidence.

    Reserve the complete evaluation window before any results. Once reserved an
    attempt has no release path, even for failure, timeout or a missing outcome.
    """
    if type(prior) is not list:
        raise ValueError("Expected a complete ordered list of proposed reservations")
    checked = []
    for other in prior:
        _REG(other)
        if _reason(other,checked) is not None:
            raise ValueError("Contradictory history")
        checked.append(dict(other))
    _REG(spec)
    reason = _reason(spec,checked)
    if reason is None:
        checked.append(dict(spec))
    return dict(available=reason is None,synthetic=True,reason=reason or "rehearsal_only",
                next_prior=checked,fresh_trades=0,live_authority=False)


class Rehearsal:
    """One test run. No removal or caller-supplied reset inside the session."""
    def __init__(self):
        self._slots = []

    def reserve(self, spec):
        result = rehearse(spec,self._slots)
        self._slots = deepcopy(result["next_prior"])
        return result
