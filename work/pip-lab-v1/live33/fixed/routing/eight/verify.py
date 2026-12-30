"""Read-only synthetic checks. Run with Python 3.12 -B -I -S from the lab root."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys


HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[1] / "operator/trial01"


def need(test, why):
    if not test:
        raise AssertionError(why)


def check():
    need(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    owners = json.loads((HERE / "Owners.json").read_bytes())
    need([v["id"] for v in owners] == ["routing", "barriers", "critic"]
         and all(v["task"] and (HERE / v["file"]).is_file() for v in owners), "missing owner")
    # Inspect the frozen text only. No account, storage, application or signup code is run.
    boundaries = {
        "live/watch.py": "view.update(equity=float(BUDGET), cash=float(BUDGET), reference_only=True)",
        "core/portfolio.py": "MIN_ENTRY <= debit <= min(MAX_ENTRY, b.cash, b.equity / 10)",
        "live/admission.py": "principal * rate >= limits.min_entry",
        "data/cost_preview.py": 'row.get("reference_only") is not False',
        "data/select_preview.py": "_number(amount, .50, 1.)",
        "data/market_checks.py": "PREVIEW_UNITS = int(MIN_ENTRY * 1_000_000)",
    }
    paths = {"sizing": HERE / "sizing.py", "control": HERE.parent / "control/dispatcher.py",
             "fixture": HERE / "witness.py"}
    for name, predicate in boundaries.items():
        path = TRIAL / name
        need(predicate in path.read_text(encoding="utf-8-sig"), name)
        paths[name] = path
    result = {"sources": {n: sha256(p.read_bytes()).hexdigest() for n, p in paths.items()}}
    need(result["sources"]["control"] ==
         "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
         "frozen reader changed")
    for name in ("witness", "barriers/sizes", "critic/origins", "critic/hostile"):
        result[name] = run_path(str(HERE / (name+".py")))["check"]()
    return result


if __name__ == "__main__":
    result = check()
    need(result == json.loads((HERE / "Result.json").read_bytes()), "source or result drift")
    print("PASS. Synthetic $8 sizing only. No reference, quote or order authority.")
