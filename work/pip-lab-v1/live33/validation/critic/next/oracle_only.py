"""Provisional consumer-only replay. The operator validator is NOT used here."""
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
A = runpy.run_path(str(HERE / "adapter.py"))
A["originals"]()
ENV = runpy.run_path(str(HERE.parent / "monitor_cases.py"))
NOW, _ = ENV["load_cases"]()


def oracle(sample):
    if isinstance(sample.get("scans"), list) and any(
        isinstance(row, dict) and not isinstance(row.get("quote_status"), str)
        for row in sample["scans"]
    ):
        return {}
    try:
        valid, _ = ENV["expected"](sample, NOW)
    except ValueError as exc:
        if str(exc) != "unexpected fixture label":
            raise
        return {}
    monitor = sample.get("quote_monitor")
    if valid or (valid is None and sample.get("scans") == [] and monitor):
        return {k: monitor[k] for k in A["KEYS"]}
    return {}


def replay():
    return A["evaluate"](None, A["bounded"](HERE / "Consumer1.txt"), oracle=oracle)


def verify():
    result = replay()
    if json.loads((HERE / "OracleOnly.json").read_text("utf-8")) != result:
        raise ValueError("consumer-only comparison changed")
    return A["summary"](result)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
