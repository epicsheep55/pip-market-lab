"""Read-only PIP-612 reproduction with an optional one-time release receipt."""
from contextlib import redirect_stdout
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
import json
from math import ceil
from pathlib import Path
import re
from runpy import run_path
import sys

BASE = Path(__file__).resolve().parent
LAB = BASE.parents[1]
RELEASE = BASE / "Release.json"
SCRIPTS = ("frontier/frontier.py verify", "frontier/check.py", "evidence/verify.py",
           "sensitivity/v2/check.py", "sensitivity/v2/challenge.py", "sensitivity/fixed/check.py",
           "falsifier/check.py", "falsifier/rates.py", "falsifier/edges.py", "decision.py")


def load(file):
    return json.loads((BASE / file).read_bytes())


def run_all():
    saved = sys.argv
    try:
        for trial in SCRIPTS:
            file, *args = trial.split()
            sys.argv = [str(BASE / file), *args]
            with redirect_stdout(StringIO()):
                run_path(sys.argv[0], run_name="__main__")
            print("Matched", trial)
    finally:
        sys.argv = saved


def count_links():
    total = 0
    for file in BASE.rglob("*.md"):
        for path in re.findall(r"\]\(([^)]+)\)", file.read_text("utf-8")):
            rel, _, anchor = path.partition("#")
            target = (file.parent / rel).resolve()
            assert target.is_relative_to(LAB) and target.is_file(), (file, path)
            if anchor.startswith("L") and anchor[1:].isdigit():
                assert 1 <= int(anchor[1:]) <= len(target.read_bytes().splitlines()), (file, path)
            elif anchor:
                assert f'id="{anchor}"' in target.read_text("utf-8"), (file, path)
            total += 1
    return total


def independent_controls():
    # The fixed milestone uses a literal recovery floor. Check the separate
    # relative stress after conversion without borrowing any worker formula.
    fixed = load("sensitivity/fixed/Results.json")
    assert fixed["authority"] is False and len(fixed["rows"]) == 6
    counts = 0
    for row in fixed["rows"]:
        mark = F(row["mark"])
        debit, credit = 500000 * max(mark,1), min(mark,1)
        total = 2 * row["fee_each_micro_usd"]
        assert row["gross_for_literal_floor"] == ceil(F(475000 + total) / credit)
        assert row["gross_for_relative_stress"] == ceil((F(19,20) * debit + total) / credit)
        assert row["max_equal_whole_micro_usd_fee_each"] == (496300 * credit - 475000) // 2
        for n, cap in enumerate(row["cap_tests"]):
            value = debit + total // 2 + n * F(90537, 2)
            assert cap["reserved_deposits"] == n and cap["entry_nano_usd"] == value * 1000
            assert cap["under_62_cent_cap"] == (value <= 620000)
            counts += 1
    assert counts == 18
    # Reconcile each whole-cent rate limit with the rendered table and
    # all three one-deposit shortfalls. Never value a resized lot.
    report = (BASE / "Review.md").read_text("utf-8")
    decision = load("Decision.json")
    assert decision["actual_fee"] is decision["actual_profit"] is decision["actual_setup"] is None
    assert decision["live_authority"] is False and decision["market_credit"] == decision["qualifying_sales"] == 0
    assert len(decision["rate_bounds"]) == 9
    for r in decision["rate_bounds"]:
        cents = r["last_cent"]
        reason = {"floor":"sizing floor"}.get(r["next_cent_fails"],r["next_cent_fails"])
        assert f"${cents // 100}.{cents % 100:02} · {reason}" in report
        if r["deposits"] == 1:
            row, = [line for line in report.splitlines()
                    if line.startswith(("| Native ", "| Exact ")) and f"{r['principal']//10000}¢" in line]
            fields = [x.strip(" ≤≥¢") for x in row.strip("|").split("|")]
            actual = [F(value) * 10000 for value in fields[1:]]
            expected = [F(r["at_60_usd"][field]) for field in
                        ("entry_including_locked","net_before_setup","gross_for_cash","unavailable_vs_principal")]
            assert expected == actual
    # Compare two-deposit qualification with the extra, stricter admission test.
    assert 500000 + 3000 + 90537 == 593537 <= 620000
    assert 492627 - 6000 == 486627 >= 475000
    assert 485000 - 3000 < F(17,20) * 593537
    assert (620000-500000-3000) * 50 // 3 == 1950000
    assert (F(482000*20,17)-503000) * 50 // 3 == 1067647
    assert 484585 * 9926 // 10000 - 6000 == 474999
    assert ceil(F(484585 * 9926, 10000)) - 6000 == 475000
    roster = load("Owners.json")["contributors"]
    assignment, = [r for r in load("../operator/Assignments.json")["items"] if r["task"]=="PIP-612"]
    expected = {assignment["lead"], *(w["id"] for w in assignment["workers"])}
    assert {item["id"] for item in roster} == expected and len(roster) == len(expected) == 5
    assert all((BASE / item["file"]).is_file() for item in roster)
    return counts


def files():
    return {p.relative_to(BASE).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in sorted(BASE.rglob("*")) if p.is_file() and p != RELEASE and p.suffix in (".py",".json",".md")}


def main():
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and
            sys.dont_write_bytecode and sys.version_info[:2] == (3,12)):
        raise SystemExit("Requires Python 3.12 -B -I -S without optimization")
    create = sys.argv[1:] == ["record"]
    assert create or not sys.argv[1:]
    before = files()
    if not create:
        assert before == load("Release.json")["sha256"], "Check changed source or output before replay"
    run_all()
    links = count_links()
    controls = independent_controls()
    assert files() == before, "Inputs changed during replay"
    receipt = dict(task="PIP-612", contributors=5, scripts=list(SCRIPTS), valid_links=links,
                   independent_rate_rows=9, fixed_reserve_crosschecks=controls, sha256=before,
                   live_authority=False, actual_proceeds=None, qualifying_sales=0)
    data = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    if create:
        with RELEASE.open("xb") as handle:
            handle.write(data)
    assert RELEASE.read_bytes() == data
    print(f"PIP-612: {len(before)} files, {links} links, 9 rate limits, {controls} reserve checks, 0 sales.")


if __name__ == "__main__":
    main()
