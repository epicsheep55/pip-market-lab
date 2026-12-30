"""Fast offline verification of derived tables, checks and release. Python 3.12 -I -S -B."""
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tables
import replay

CHECKS = (
    ("appendix/run.py", "check"),
    ("independent/test_controls.py",),
    ("independent/compare.py", "--verify", "1"),
    ("independent/compare.py", "--detailed", "--verify", "1"),
    ("independent/appendix/compare_appendix.py", "--verify", "1"),
    ("critic/costs.py",),
    ("critic/challenge.py",),
    ("critic/clock_edges.py",),
)


def child(args):
    worker = HERE / args[0]
    result = subprocess.run([sys.executable, "-I", "-S", "-B", str(worker), *args[1:]],
                            check=False, capture_output=True)
    if result.returncode:
        raise SystemExit("Failed " + " ".join(args))
    print("Checked", " ".join(args), flush=True)


def number(value, sign=False, money=False):
    if value is None:
        return "Unknown"
    prefix = ("−" if value < 0 else "+" if sign else "") + ("$" if money else "")
    return prefix + tables.dollars(abs(value))


def printed(name):
    body = (HERE / name).read_text(encoding="utf-8")
    return [[[x.strip().replace("**", "") for x in row.split("|")[1:-1]]
             for row in block.splitlines()[2:]]
            for block in body.split("\n\n") if block.startswith("| ")]


def check_published():
    periods = tables.load()
    first, second = printed("README.md")
    costs, deletion = printed("Proof.md")
    appendix, = printed("appendix/README.md")
    prespecified, = printed("appendix/Scope.md")
    assert [len(t) for t in (first, second, costs, deletion, appendix, prespecified)] == [5, 4, 4, 4, 4, 4]
    summary = tables.read("Summary.json")
    standard = summary["by_cost"]["75"]
    eligible = standard["coverage"]["eligible"]
    assert (eligible["entries"], eligible["complete"], eligible["priced_windows"],
            eligible["scheduled_windows"]) == (618, 471, 7528, 8580)
    assert eligible["large"]["witnessed"] == 53 and eligible["large"]["unknown"] == 172
    assert eligible["double"]["witnessed"] == 4 and eligible["double"]["unknown"] == 186
    assert standard["coverage"]["outside_both"]["large"]["witnessed"] == 47
    assert standard["selected"]["pressure"]["retained_10pct"] == 0
    assert standard["selected"]["activity"]["retained_10pct"] == 1
    assert standard["selected"]["pressure"]["adjusted"]["clears_95"] == 12
    assert standard["selected"]["activity"]["adjusted"]["clears_95"] == 0
    assert summary["by_cost"]["150"]["selected"]["pressure"]["adjusted"]["clears_95"] == 0
    assert sum(r["screening"]["visible"] for r in periods.values()) == 4763
    for key, expected in zip(("positive", "zero", "negative"), (441, 12, 207), strict=True):
        assert sum(r["screening"][key] for r in periods.values()) == expected
    assert not any(r["screening"]["tie_across_third"] for r in periods.values())
    for i, (window, result) in enumerate(periods.items()):
        reference = tables.REFERENCES[window]
        groups = result["moves"]["75"]["groups"]
        e = groups["eligible"]
        assert first[i] == [reference] + list(map(str, (groups["active"]["n"], e["n"],
            e["large"]["witnessed"], e["large"]["unknown"], e["double"]["witnessed"],
            groups["pressure"]["large"]["witnessed"], groups["activity"]["large"]["witnessed"])))

        def account(method, cut=75, setup="reuse", policy="separate"):
            return tables.case_for(result["portfolios"][method], cut, setup, "strict")[policy]

        def terminal(*args, **kwargs):
            return account(*args, **kwargs)["ledger"]["terminal"]

        assert terminal("pressure") == terminal("pressure", policy="clock")
        values = [terminal("pressure"), terminal("activity"), terminal("activity", policy="clock"),
                  tables.CASH+account("pressure")["ledger"]["passive_sol"]]
        assert second[i] == [reference]+[number(x, money=True) for x in values]
        assert costs[i] == [reference]+[number(terminal(m, cut, setup))
                                        for cut, setup in ((150, "reuse"), (75, "new"), (150, "new"))
                                        for m in ("pressure", "activity")]
        removed = []
        for method in ("pressure", "activity"):
            if terminal(method) is None:
                removed.append("Unknown")
            else:
                profit = max([0] + [r["change"] for r in account(method)["rows"]])
                removed.append(number(terminal(method)-profit))
        for setup in ("reuse", "new"):
            if any(terminal(m, setup=setup) is None for m in tables.METHODS):
                removed.extend(["Unknown"]*2)
            else:
                p, a = [account(m, setup=setup)["rows"] for m in ("pressure", "activity")]
                changes = [r["change"]-s["change"] for r, s in zip(p, a, strict=True)]
                removed.extend(number(v, sign=True) for v in (sum(changes), sum(changes)-max([0]+changes)))
        assert deletion[i] == [reference]+removed

    totals = [sum(int(line[col]) for line in first[:4]) for col in range(1, 8)]
    assert first[-1] == ["Total starts"]+[str(x) for x in totals[:5]]+[f"{x} / 12" for x in totals[5:]]
    i = 0
    appendix_paths = 0
    for sample in ("opening", "late"):
        extra = tables.read("appendix/"+sample+".json")
        assert extra["hindsight_only"] and extra["primary_matched"] and not extra["admitted"]
        assert extra["seal"] == replay.sha(HERE / "appendix/Seal.json")
        reference = tables.REFERENCES[extra["period"]]
        for item in extra["names"]:
            a, p = item["activity_rank"], item["pressure_rank"]
            assert prespecified[i] == [reference, str(a), str(p)]
            assert [d["haircut_bps"] for d in item["profiles"]] == [75, 150]
            for profile in item["profiles"]:
                for side in ("unchanged", "post_buy"):
                    assert not profile["immediate"][side]["meets_floor"]
                    assert not profile["after_cost"][side]["december_remaining_95"]
                assert not profile["stops"]["october"]["possible"]
                assert not profile["stops"]["december"]["possible"]
                assert profile["stops"]["reuse"]["possible"]
                assert all(not item["provisional_admitted"] for item in profile["dated"])
                assert len(profile["paths"]) == 8
                for path in profile["paths"]:
                    appendix_paths += 1
                    row = path["row"]
                    if path["setup"] == "new":
                        assert (row["reason"], row["signal"], row["due"]) == ("stop", 1, 3)
                    if row["status"] == "sold":
                        assert path["cash"] == path["terminal"] == tables.CASH + row["change"]
                    else:
                        assert path["terminal"] is None and row["change"] is None
            standard_case = item["profiles"][0]
            observed = standard_case["hindsight"]
            strict = {(x["setup"], x["rule"]): x["row"]["change"]
                      for x in standard_case["paths"] if x["cover"] == "strict"}
            assert strict["new", "clock"] == strict["new", "separate"]
            assert appendix[i] == [reference, f"{a} / {p}", str(observed["prices"]),
                                   "j"+str(observed["first_double"]), number(observed["peak_change"], sign=True),
                                   number(standard_case["after_cost"]["post_buy"]["reuse"]),
                                   number(strict["reuse", "separate"], sign=True),
                                   number(strict["reuse", "clock"], sign=True),
                                   number(strict["new", "clock"], sign=True)]
            i += 1
    assert i == 4 and appendix_paths == 64
    return sum(len(r) for tab in (first, second, costs, deletion, appendix, prespecified) for r in tab)


def sources():
    files, links = {}, 0
    for path in sorted(HERE.rglob("*")):
        if not path.is_file() or path == HERE / "Handoff.json":
            continue
        assert path.resolve().is_relative_to(HERE) and path.suffix in (".md", ".json", ".csv", ".py")
        files[path.relative_to(HERE).as_posix()] = replay.sha(path)
        text = path.read_text(encoding="utf-8")
        if path.suffix != ".py":
            assert not re.search(r"(?<![A-Za-z0-9])[1-9A-HJ-NP-Za-km-z]{32,44}(?![A-Za-z0-9])", text), path.name
        if path.suffix == ".md":
            for ref in re.findall(r"\]\(([^)]+)\)", text):
                if ref.startswith("https://"):
                    continue
                target = (path.parent / ref).resolve()
                assert target.is_file() or target == HERE / "Handoff.json", (path.name, ref)
                links += 1
    return files, links


def verify(mode):
    for args in CHECKS:
        child(args)
    for name, body in tables.products().items():
        assert (HERE / name).read_bytes() == body, name
    cells = check_published()
    full, supplement = tables.read("independent/Detailed-1.json"), tables.read("independent/appendix/Agreement-1.json")
    assert not full["disagreements"] and full["matched_groups"] == 1121
    assert not supplement["differences"] and supplement["matches"] == 188
    files, links = sources()
    result = dict(study="PIP-199", python=sys.version.split()[0], contributors=["lead", "execution_critic", "cost_boundary"],
                  date_utc="2026-10-15", fresh_dates=0, actual_orders=0, admitted=0, qualified=False,
                  retained_starts=660, large_witnesses=53, unresolved_large=172, pressure_witnesses=0,
                  activity_witnesses=6, doubling_witnesses=4, doubling_hits=0, pressure_book_wins=0,
                  main_comparison_groups=full["matched_groups"], posthoc_comparison_groups=supplement["matches"],
                  table_cells=cells, internal_references=links, files=files)
    path = HERE / "Handoff.json"
    if mode == "seal":
        with path.open("xb") as f:
            f.write(replay.packed(result))
    if mode != "check":
        assert path.is_file() and path.read_bytes() == replay.packed(result)
        print("Release SHA-256", replay.sha(path))
    print("Verified", len(files), "files,", cells, "printed table cells and", links, "local references")


if __name__ == "__main__":
    if (not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode
            or sys.version_info[:2] != (3, 12) or sys.argv[1:] not in ([], ["check"], ["seal"])):
        raise SystemExit("Use Python 3.12 -I -S -B")
    verify(sys.argv[1] if len(sys.argv)>1 else "verify")
