"""Verify reader agreement, public numbers, graph coordinates, links and file integrity."""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record import LAB, TEAM, files, read, require, save_once, validate_runtime, verify_seal

PRIMARY = "12c961a1f75ea35e011b6db10f0de4ee0f67e361954c0ef1f912961dd55d5133"
OTHER = "10ffc9cd4dd33945eca733a6192bff1590561adfdc829fdfc4adaa818fbcf070"
MATCH = "8a85ace9497e8fbe080771f72db4c6bf6a65c904959449219e084b81ccfd1e6e"


def validate_claims():
    book, comp, cov, fee = [read(TEAM / f"{f}.json") for f in
                            ("Accounts", "Comparisons", "Coverage", "FeeRelief")]
    report = (TEAM / "README.md").read_text(encoding="utf-8")
    vals = [r.split("|")[1:-1] for r in report.splitlines() if r.startswith("| Aug") or r.startswith("| Feb")]
    times = ("explore", "validation", "later", "extension", "continuous")
    for window, columns in zip(times, vals, strict=True):
        old, new, high, low = (book[window + "/" + suffix] for suffix in
                              ("standard/baseline", "standard/persist", "stress/persist", "lower/persist"))
        expected = [old["net"], new["net"], new["sol"], high["net"], low["net"]]
        require(columns[1].strip() == f'{old["n"]} → {new["n"]}', "report sale count")
        require([v.strip().replace("−", "-") for v in columns[2:]] ==
                [f"{v/1e6:+.6f}" for v in expected], "report net figure")
    base, longer = (book["continuous/standard/" + r] for r in ("baseline", "persist"))
    require(all(v["net"] < 0 for k,v in book.items() if "/lower/" not in k), "loss coverage")
    require(not any(comp[k]["checks"]["exposure"] for k in comp), "principal-hours")
    require(not any(cov["required"].values()) and len(cov["required"]) == 8, "decision")
    require([base["end"],longer["end"],longer["sol"]+8_000_000] == [6466838,6184187,7634805], "headline")
    require(base["gross"] - longer["gross"] == 441048 and base["net"]-longer["net"] == 282651
            and comp["continuous/standard"]["charges_saved"] == 158397, "economics")
    require(longer["without_best"] - base["without_best"] == -123871, "best deletions")
    require(sum(v["net"] > 0 for v in longer["months"]) == 4 and longer["n"] == 314, "settlements")
    require([k for k,v in fee.items() if k.endswith("/standard") and v["ceiling"]>0]
            == ["validation/standard"], "positive bound")
    require(all(v["ceiling"] < 0 for k,v in fee.items() if k.endswith("/stress")), "stress bound")
    require(fee["continuous/standard"]["ceiling"] == -451181, "residual")
    svg = ET.fromstring((TEAM / "Settlements.svg").read_bytes())
    paths = [p.attrib["d"] for p in svg.iter("{http://www.w3.org/2000/svg}path") if "V" in p.attrib["d"]]
    first = cov["windows"]["continuous"]["first"]
    span = cov["windows"]["continuous"]["end_exclusive"] - first
    for path, account in zip(paths, (base,longer), strict=True):
        pairs = re.findall(r"H([0-9.]+)V([0-9.]+)", path)
        for (x,y), sale in zip(pairs, account["trades"], strict=True):
            require(abs((float(x)-84)*span/742+first-sale[3]) <= 30, "chart time tolerance")
            require(abs(8_500_000-(float(y)-96)*2_500_000/265-sale[8]) < 5, "chart cash tolerance")
    return dict(report_windows=len(vals), prices_in_graph=base["n"]+longer["n"],
                no_positive_standard_or_stress=True, failed_required_cases=len(cov["required"]))


def links(making):
    count = 0
    for doc in TEAM.rglob("*.md"):
        for name in re.findall(r"\]\(([^)]*)\)", doc.read_text(encoding="utf-8")):
            target = (doc.parent / name.split("#")[0].replace("%20"," ")).resolve()
            require(target.is_relative_to(LAB) and
                    (target.exists() or (making and target == TEAM/"Release.json")), "link " + name)
            count += 1
    return count


def check(making):
    verify_seal(PRIMARY)
    require(files(["independent/Release.json", "Match.json"]) ==
            {"independent/Release.json":OTHER, "Match.json":MATCH}, "reader pin")
    compare = read(TEAM / "Match.json")
    require(files(compare["sources"]) == compare["sources"] and compare["disagreement_count"] == 0,
            "matching receipt")
    other = read(TEAM / "independent/Release.json")
    independent = {"independent/" + k:v for k,v in other["file_sha256"].items()}
    require(files(independent) == independent, "independent files")
    require(files(["Score-1.log"])["Score-1.log"] == files(["Score-2.log"])["Score-2.log"] and
            files(["Bound-1.log"])["Bound-1.log"] == files(["Bound-2.log"])["Bound-2.log"],
            "repeat mismatch")
    docs = sorted(p.relative_to(TEAM).as_posix() for p in TEAM.rglob("*")
                  if p.is_file() and p != TEAM / "Release.json")
    return dict(records=files(docs), local_links=links(making), validation=validate_claims(),
                people=["persistence_lead","independent"], hypotheses=1, workflow="Historical research only")


if __name__ == "__main__":
    validate_runtime()
    require(sys.argv[1:] in (["issue"], ["verify"]), "release mode")
    issuing = sys.argv[1] == "issue"
    checked = check(issuing)
    if issuing:
        save_once("Release.json", checked)
    else:
        previous = read(TEAM / "Release.json")
        previous.pop("utc")
        require(checked == previous, "release changed")
        print("Verified", len(checked["records"]), "files and", checked["local_links"], "links")
        print(checked["validation"])
