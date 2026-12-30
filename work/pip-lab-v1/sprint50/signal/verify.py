"""Recheck five isolated research contributions and their cross-report claims."""
from collections import Counter
from hashlib import sha256
from itertools import combinations
import csv
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ROOT = LAB.parents[1]
SCRIPTS = ("challenge.py", "limits.py", "dependencies/check.py", "originals/verify.py",
           "boundary/run.py", "boundary/check.py", "skeptic/check.py")


def load(relative):
    return json.loads((HERE / relative).read_bytes())


def files():
    return {p.relative_to(HERE).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in sorted(HERE.rglob("*")) if p.is_file()}


def reproduce():
    assert sys.version_info[:2] == (3, 12) and __debug__ and sys.dont_write_bytecode
    assert sys.flags.no_site and sys.flags.isolated
    # The two boundary programs use exclusive creation on first recording.
    # Verification always requires the original receipts to exist beforehand.
    before = files()
    assert {"boundary/Ballots.csv", "boundary/Checked.json"} <= before.keys()
    for name in SCRIPTS:
        script = HERE / name
        assert script.resolve() == script and name in before
        subprocess.run([sys.executable, "-B", "-I", "-S", str(script)], cwd=ROOT,
                       check=True, timeout=90, stdout=subprocess.PIPE)
    assert files() == before
    return before


def counts():
    audit = load("originals/Audit.json")
    for identity, count, rug_yes in (("native_8", 11, 4), ("reference_10", 8, 5)):
        data = audit[identity]
        assert len(data["firsts"]) == count and data["repeats"] == 36 - count
        assert not any(r["macro_yes"] for r in data["firsts"])
        assert sum(r["rug_yes"] for r in data["firsts"]) == rug_yes
    # Recompute from each twelve-member panel independently of first-reason coding.
    for study, positives in [("sixty", 4), ("study", 5)]:
        src = LAB / "live33/fixed/operator" / study / "one/Detail.json"
        rows = json.loads(src.read_bytes())["diagnostics"]
        signatures = Counter(tuple(sorted(k for k, v in r["votes"].items() if v)) for r in rows)
        assert signatures == {(): 36-positives, ("MIGRATION", "RUG_GUARD"): positives}
        assert all(len(r["votes"]) == 12 and not r["faults"] for r in rows)
    lead = load("Challenges.json")
    skeptic = load("skeptic/Receipt.json")
    assert lead["summary"] == skeptic["matched"] == dict(
        cases=18, exact_ten=10, ten_pass_tally=6, ten_pass_strength=1)
    assert all(p["reference"] and not p["history_argument"] for p in skeptic["profiles"])
    a = lead["assumptions"]
    assert a["reverse_min_micro"] - 2*a["per_side_micro"] == a["after_network_micro"] == 585153
    assert a["plan_micro"] - a["after_network_micro"] == 14847
    adverse = {r["share_pct"]: r["yes"] for r in load("Limits.json")["cases"]
               if "RUG_GUARD" in r["no"]}
    assert adverse == {"10.0001": 10, "40.0001": 10, "98.9999": 9}
    assert load("dependencies/Result.json")["comparisons"] == 108
    with (HERE / "boundary/Ballots.csv").open(encoding="ascii", newline="") as f:
        grid = list(csv.DictReader(f))
    optional = {"WHALE_TRACKER", "VOLUME_ANALYST", "X_SENTIMENT", "TG_SCANNER"}
    assert len(grid) == 384
    for target in (400000, 600000, 800000):
        cohort = [r for r in grid if int(r["target"]) == target and r["case"] == "intact"]
        assert Counter(r["yes"] for r in cohort) == {"8": 1, "9": 4, "10": 6, "11": 4, "12": 1}
        pairs = {frozenset(optional.difference(r["no"].split())) for r in cohort
                 if r["yes"] == "10" and r["strength"] == "1"}
        assert pairs == {frozenset(p) for p in combinations(optional, 2)}
    assert all(r["strength"] == "0" for r in grid if r["case"] != "intact")


def links():
    n = 0
    for path in HERE.rglob("*.md"):
        for url in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            target, _, anchor = url.partition("#")
            absolute = (path.parent / unquote(target)).resolve()
            assert absolute.is_relative_to(ROOT) and absolute.is_file(), (path.name, target)
            if re.fullmatch(r"L[0-9]+", anchor):
                assert int(anchor[1:]) <= len(absolute.read_bytes().splitlines())
            n += 1
    return n


if __name__ == "__main__":
    first = reproduce()
    counts()
    checked = links()
    assert first == files()
    print(f"Verified five contributions, {len(SCRIPTS)} offline checks, {checked} links. "
          "No files changed. No new market observations.")
