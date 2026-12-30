"""Recorded completion times only. No assumed quote creation or execution time."""
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "steps/initial.json": "3b269a27853fffb7a643fd5da6829a008828dc052e4990f34f34f6d48d2ecace",
    "steps/back.json": "be0d81b57d70780264bb0307f3f5a8c7f90bfa275c5d6813ea011b89cfe28182",
    "steps/later.json": "df65d7b25da4c4bcd5a4ced9f41ca5777103ecae92acfdded7c0141dbda5812d",
    "steps/Rehearsal.json": "252019196b2ffd35cd33ebdfdcee7847c342858a3c7c1055c88bfba6ae1a9e2f",
    "steps/Pair.md": "7cd224c168cea408bb54798d0879109fe6f070840585e13129caa5f949527482",
    "steps/Eligibility.md": "68b2ec99ca799f6d9775de40f7e8d18b9c6c9cb64deba23bf52be495f68e5963",
}


def _records():
    data = {}
    for name, expected in SOURCES.items():
        path = ROOT / name
        if path.resolve() != path or not path.is_file():
            raise ValueError("Missing sealed source")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Sealed source changed")
        if name.endswith(".json"):
            data[path.stem] = json.loads(raw)
    return data


def _time(value):
    if not isinstance(value, str):
        raise ValueError("Missing completion clock")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo != UTC or stamp.isoformat(timespec="microseconds") != value:
        raise ValueError("Expected the original UTC timestamp with microseconds")
    return stamp


def _seconds(delta):
    micros = delta // timedelta(microseconds=1)
    if micros < 0:
        raise ValueError("Reversed interval")
    return f"{micros // 1000000}.{micros % 1000000:06}"


def _compare(data):
    buy = data["initial"]
    evidence = data["Rehearsal"]
    lot = buy["minimum"]
    if type(lot) is not int or lot <= 0 or evidence["minimum_units"] != lot:
        raise ValueError("Original minimum lot mismatch")
    previous, parent = None, None
    finishes = []
    for name in ("initial", "back", "later"):
        row = data[name]
        if (row["stage"] != name or row["plan"] != SOURCES["steps/Pair.md"] or
                row["parent"] != parent or row["ok"] is not True or row["transaction"] is not False):
            raise ValueError("Practice observation mismatch")
        start, finish = _time(row["start"]), _time(row["finish"])
        if start > finish or (previous is not None and previous >= start):
            raise ValueError("Invalid observation order")
        if name != "initial" and (type(row["input_units"]) is not int or row["input_units"] != lot
                or row["input_mint"] != buy["output_mint"] or row["output_mint"] != buy["input_mint"]):
            raise ValueError("Reversal does not use the original minimum lot and pair")
        if name == "later" and not (datetime(2026, 12, 29, 22, 25, tzinfo=UTC) <= start <= finish
                                   < datetime(2026, 12, 29, 22, 26, tzinfo=UTC)):
            raise ValueError("Later observation outside the predeclared minute")
        finishes.append(finish)
        previous, parent = finish, SOURCES[f"steps/{name}.json"]
    initial, immediate, later = finishes
    first_gap, later_gap = immediate - initial, later - initial
    if (evidence["pin"] != parent or evidence["received_after_seconds"] != _seconds(later_gap)
            or evidence["diagnostic_only"] is not True or evidence["eligible_pairs"] != 0
            or evidence["forward_trades"] != 0):
        raise ValueError("Rehearsal receipt mismatch")
    return {
        "minimum_ray_units_each_reversal": lot,
        "finish_utc": {k: data[k]["finish"] for k in ("initial", "back", "later")},
        "seconds_from_initial_finish": {"back": _seconds(first_gap), "later": _seconds(later_gap)},
        "seconds_from_back_to_later": _seconds(later - immediate),
        "within_12s_by_completion": {"back": first_gap <= timedelta(seconds=12),
                                    "later": later_gap <= timedelta(seconds=12)},
        "over_60s_at_later_finish": {"initial": later_gap > timedelta(seconds=60),
                                    "back": later - immediate > timedelta(seconds=60)},
        "limit": ("Completion gaps cannot establish provider quote age. The later indication cannot "
                  "replace the immediate reversal or prove an executable sale or a timed trade."),
    }


def proof():
    return _compare(_records())
