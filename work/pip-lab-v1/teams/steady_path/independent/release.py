"""Local integrity and arithmetic checks for the independent PIP-212 note."""

import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECEIPT = HERE / "Release.json"


def need(condition, context):
    if not condition:
        raise ValueError(context)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    return json.loads((HERE / name).read_bytes())


def main(save):
    need(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    inventory = sorted(p for p in HERE.iterdir() if p.is_file() and p != RECEIPT)
    evidence = {p.name: digest(p) for p in inventory}
    for manifest in (
        read("Results.json")["summary"]["sha256"],
        read("ClockResults.json")["record"]["digests"],
        read("ClockSeal.json")["inputs"],
    ):
        for name, expected in manifest.items():
            need(digest(HERE / name) == expected, name)
    need(read("Results.json")["summary"]["all_controls_match"], "reference controls")
    need(read("Crosscheck.json")["report"]["all_match"], "lead comparison")
    need(read("Crosscheck.json")["report"]["code_sha256"] == evidence["crosscheck.py"], "crosscheck")
    for file, program in (("CoverCheck.json", "cover_check.py"), ("TimingCheck.json", "timing_check.py")):
        need(read(file)["checker"] == evidence[program], file)
    chronology = read("Chronology.json")
    need(len(chronology["monday_warmup_prior_window"]) == 58, "lookback")
    need(len(chronology["monday_signal_intersection"]) == 50, "signal overlap")
    note = (HERE / "Review.md").read_text(encoding="utf-8")
    linked = re.findall(r"\]\(([^)]+)\)", note)
    for name in linked:
        need((HERE / name).is_file() or (name == "Release.json" and save), ("broken link", name))
    with (HERE / "Summary.csv").open() as f:
        rows = {(r["window"], r["cost"], r["mode"]): r for r in csv.DictReader(f)
                if r["weekday"] == "0" and not r["excluded"]}
    for window in ("early", "later"):
        for cost in ("standard", "stress"):
            for mode in ("Steady", "Raw", "Hold"):
                row = rows[window, cost, mode]
                need("$" + f"{int(row['final']) / 1e6:.6f}" in note, ("account total", window, cost, mode))
            candidate = read("Assessment.json")[window][cost]
            need(not candidate["all_pass"] and candidate["candidate"]["missing"] == "0", "retire")
    record = dict(files=evidence, links=linked, owner="independent", task="PIP-212")
    if save:
        with RECEIPT.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(dict(utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), record=record),
                      f, indent=2, sort_keys=True)
            f.write("\n")
    need(read(RECEIPT.name)["record"] == record, "release mismatch")
    print("Verified", len(evidence), "files and", len(linked), "links.", digest(RECEIPT))


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    need(mode in {"check", "save"}, "save or check")
    main(mode == "save")
