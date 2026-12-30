"""Verify the original and revised records, including previous versions of the independent comparison."""
import json
from pathlib import Path
from market import HERE, digest

LAB = HERE.parents[2]
TEAM = HERE.parent
OLD = TEAM / "original"
validated = {}
checks = 0


def checked(path, expected):
    global checks
    path = path.resolve()
    name = path.relative_to(LAB).as_posix()
    assert digest(path) == expected, name
    validated[name] = expected
    checks += 1


def contents(path):
    return json.loads(path.read_text(encoding="utf-8"))


def lead(folder):
    seal, results = contents(folder/"Seal.json"), contents(folder/"Summary.json")
    design = contents(folder/"Design.json")
    checked(folder/design["design"], design["sha256"])
    checked(folder/"Seal.json", results["seal_sha256"])
    for name, expected in seal["inputs"].items():
        path = LAB / name
        if folder == OLD and path.is_relative_to(TEAM):
            path = OLD / path.relative_to(TEAM)
        checked(path, expected)
    for name, expected in results["files"].items():
        checked(folder/name, expected)
    spec = folder / "breakpoints"
    tests = contents(spec / "Result.json")
    checked(spec / "Seal.json", tests["utc_seal"])
    for name, expected in contents(spec/"Seal.json")["inputs"].items():
        checked(folder/name, expected)
    for name, expected in tests["files"].items():
        checked(spec/name, expected)


def review():
    inputs = contents(HERE/"Inputs.json")
    for label, path in dict(archive=LAB/"multi_asset"/"Adjusted.csv", plan=TEAM/"Plan.md",
                            method=HERE/"Method.md", market=HERE/"market.py", rebuild=HERE/"rebuild.py").items():
        checked(path, inputs[label])
    for name in ("Rebuilt.json", "Challenge.json", "DateProof.json", "Agreement.json", "Crossings.json",
                 "RevisionCheck.json", "Discrepancy.json", "Intermediate.json", "original_comparison/Crossings.json"):
        obj = contents(HERE / name)
        for relative, expected in obj.get("hashes", obj.get("sha256")).items():
            path = HERE / relative
            if name in ("Discrepancy.json", "Intermediate.json") and relative in ("compare.py", "columns.py"):
                path = HERE / ("original_comparison" if name == "Discrepancy.json" else "tied_quote_check") / relative
            if name == "original_comparison/Crossings.json" and relative.startswith("../breakpoints/"):
                path = OLD / relative.removeprefix("../")
            checked(path, expected)
        if "tables" in obj:
            origin = TEAM if name == "Agreement.json" else OLD
            for table, info in obj["tables"].items():
                checked(origin / (table + ".csv"), info["lead_sha256"])
    page = contents(HERE / "Display.json")
    checked(TEAM / "Compare.html", page["page_hash"])
    for name, value in page["source_hashes"].items():
        checked(HERE / name, value)
    display_manifest = contents(TEAM / "view" / "Display.json")
    for field, path in dict(page_sha256="Compare.html", script_sha256="view/test_view.cjs",
                            template_sha256="view/Compare.template", generator_sha256="view/render.py").items():
        checked(TEAM / path, display_manifest[field])


def main():
    lead(OLD)
    lead(TEAM)
    review()
    files = {p.relative_to(LAB).as_posix(): digest(p)
             for p in [TEAM/"Summary.json", TEAM/"breakpoints"/"Result.json", HERE/"Review.md",
                       HERE/"RevisionCheck.json", HERE/"Display.json", Path(__file__).resolve()]}
    record = {
        "verified_cross_references": checks,
        "unique_referenced_files": len(validated),
        "referenced": dict(sorted(validated.items())),
        "published": files,
    }
    (HERE/"Receipts.json").write_text(json.dumps(record, indent=2)+"\n", encoding="ascii")
    print(checks, "verified digest references")


if __name__ == "__main__":
    main()
