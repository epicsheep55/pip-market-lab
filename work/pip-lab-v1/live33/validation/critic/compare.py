"""Run the same malformed-monitor cases against a supplied isolated reader."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
CONTRACT = runpy.run_path(str(HERE / "monitor_cases.py"))
MATRIX = runpy.run_path(str(HERE.parent / "matrix.py"))


def samples():
    now, cases = CONTRACT["load_cases"]()
    if now != MATRIX["NOW"]:
        raise ValueError("different synthetic clocks")
    for case in cases:
        sample = MATRIX["status"]([])
        # Do not fill in intentionally missing identity fields from the template.
        for key in ("at", "cycle", "scans", "quote_monitor"):
            sample.pop(key, None)
        sample.update(case["status"])
        if isinstance(sample["scans"], list):
            for item in sample["scans"]:
                if isinstance(item, dict):
                    item.update(reference_only=True, amount=.50)
        yield case, sample


def evaluate(env):
    rows = []
    for case, sample in samples():
        try:
            report = MATRIX["report"](env, sample)
            actual = report["jupiter_recent_quotes"]
            if type(actual) is not bool:
                raise TypeError("expected a boolean")
        except Exception as exc:
            actual = type(exc).__name__
        expected = case["recent"]
        if type(actual) is not bool:
            status = "error"
        elif expected is None:
            status = "unspecified"
        elif expected == actual:
            status = "match"
        else:
            status = "false_positive" if actual else "false_negative"
        rows.append(dict(name=case["name"], valid=case["valid"], expected=expected,
                         observed=actual, outcome=status))
    return rows


def summary(rows):
    info = dict(Counter(row["outcome"] for row in rows))
    info["malformed_positive"] = sum(r["valid"] is False and r["observed"] is True for r in rows)
    return info


def baseline():
    return evaluate(MATRIX["reader"]())


def verify():
    CONTRACT["verify"]()
    rows = baseline()
    if rows != json.loads((HERE / "Before.json").read_bytes()):
        raise ValueError("frozen before-comparison changed")
    return summary(rows)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
