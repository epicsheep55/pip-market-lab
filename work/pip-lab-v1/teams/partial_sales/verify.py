"""Cross-check the prose tables, receipts and local links after both reviews."""
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import unquote
import csv
import hashlib
import json
import re
import sys

P = Path(__file__).resolve().parent
LAB = P.parents[1]


def hashof(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def doc(name):
    return json.loads((P/name).read_bytes())


def records(name):
    with (P/name).open(encoding="ascii", newline="") as s:
        return list(csv.DictReader(s))


def dollars(s):
    return Decimal(s).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def audit_tables():
    # Compare every numerical value in all four Markdown tables with its scored account.
    text = (P/"README.md").read_text(encoding="utf-8")
    sections = []
    for block in re.findall(r"(?:^\|[^\n]+\|\n)+", text+"\n", flags=re.M):
        sections.append([[cell.strip().replace("**", "") for cell in row.split("|")[1:-1]]
                         for row in block.strip().splitlines()[2:]])
    require(list(map(len, sections)) == [14, 4, 7, 9], "report structure")
    def code(r):
        return tuple(r[k] for k in ("start","fund","contribution","cost","scenario"))
    accounts = {(*code(r), r["policy"]):r for r in records("Accounts.csv")}
    pairs = {code(r):r for r in records("Pairs.csv")}
    require((len(accounts), len(pairs)) == (396,174), "account labels")
    checks = 0
    def verify_cell(cell, *numbers):
        nonlocal checks
        shown = [Decimal(x.replace("−","-").replace(",","").replace("$","").replace("+",""))
                 for x in re.findall(r"[+−]?\$?[0-9][0-9,]*(?:\.\d+)?", cell)]
        require(len(shown) == len(numbers), ("numeric count", cell))
        for a,b in zip(shown, numbers, strict=True):
            require(a == dollars(b), ("report",cell,b))
            checks += 1
    base = ("2017-01","QQQ","2000","standard","base")
    for col, policy in enumerate(("full","partial"),1):
        r = accounts[(*base,policy)]
        series = [(r["buys"],r["sales"],r["full_sales"]), *((r[c],) for c in
            ("turnover","fees","first_12_gain","first_16_gain","after_12_gain","spending_phase_gain","gain","average_gain")),
            (r["full_from_current"],r["spending_months"]),(r["allocated"],r["released"],r["pending"]),
            (r["paid"],),(r["available_shortfall"],),(r["final_cash"],)]
        for row, expected in zip(sections[0], series, strict=True):
            verify_cell(row[col], *expected)
    for row, field in zip(sections[1],("fees_saved","gap_gross_difference","other_gross_difference","gain_difference"), strict=True):
        verify_cell(row[1],pairs[base][field])
    settings = [("base","standard"),("base","stress"),("gap_down","standard"),("omit_full","standard"),
                ("interruption","standard"),("delay","standard"),("base","standard")]
    for n, (row,(scenario,cost)) in enumerate(zip(sections[2],settings,strict=True)):
        k = ("2021-01" if n==6 else "2017-01", "QQQ","2000",cost,scenario)
        f,p = (accounts[(*k, name)] for name in ("full","partial"))
        for i, value in enumerate((f["final_cash"],p["final_cash"],p["average_gain"]),1):
            verify_cell(row[i],value)
        verify_cell(row[4],p["full_available"],p["spending_months"])
        require(f["full_available"] == p["full_available"], "unequal coverage")
    for row in sections[3]:
        fund, amount = row[0].split(" · ")
        amount = amount.replace("$","").replace(",","")
        k = ("2017-01",fund,amount,"standard","base")
        f,p = (accounts[(*k,name)] for name in ("full","partial"))
        verify_cell(row[1],f["full_available"],f["available_shortfall"])
        verify_cell(row[2],p["full_available"],p["available_shortfall"])
        verify_cell(row[3],pairs[k]["final_cash_difference"])
    return checks


def verify():
    summary, earlier = doc("Summary.json"), doc("original/Summary.json")
    independent = doc("independent/Agreement.json")
    require(summary["version"] == 2 and earlier["version"] == 1, "versions")
    require(summary["first_year_at_target"] == summary["completely_funded"] == 0, "disproof")
    require(summary["controls"]["fields"] == 110843 and independent["checks"] == 2390376, "coverage")
    require(independent["differences"] == summary["revision"]["changed_cashflows_or_trades"] == 0, "agreement")
    require(doc("breakpoints/Result.json")["unchanged_under_revision_2"], "sensitivity update")
    require(doc("independent/Crossings.json")["all_independent_crossings_inside_lead_brackets"], "thresholds")
    require(doc("close_risk/Align.json")["total"] == 15828, "timing")
    checks = 0
    review = doc("independent/Receipts.json")
    for section in ("referenced","published"):
        for path, expected in review[section].items():
            require(hashof(LAB/path) == expected, path)
            checks += 1
    for name in ("close_risk/Align.json", "close_risk/Summary.json"):
        for path, expected in doc(name)["hashes"].items():
            require(hashof(P/"close_risk"/path) == expected, path)
            checks += 1
    view = doc("view/Display.json")
    audited = doc("independent/Display.json")
    require(hashof(P/"Compare.html") == view["page_sha256"] == audited["page_hash"], "display revision")
    require(audited["total"] == 75492 and all(
        r["configs"] == 90 and not r["errors"] and not r["failures"] for r in view["views"]), "display checks")
    require(sum(r["width"] == 1130 and r["rounds"] == 4428 for r in view["views"]) == 1, "monthly controls")
    files = ["README.md","Plan.md","Revision.md","Summary.json","Compare.html","Seal.json",
             "breakpoints/Plan.md","breakpoints/Result.json","view/Plan.md","view/Display.json",
             "independent/Review.md","independent/Method.md","independent/Agreement.json","independent/Receipts.json",
             "independent/Display.json","independent/Crossings.json",
             "close_risk/Plan.md","close_risk/Review.md","close_risk/Checks.json","close_risk/Align.json","verify.py"]
    links = 0
    for name in files:
        f = P / name
        if f.suffix not in (".md", ".html"):
            continue
        text = f.read_text(encoding="utf-8")
        destinations = re.findall(r"href=\"([^\"]+)\"", text) if f.suffix == ".html" else re.findall(r"\]\(([^)]+)\)",text)
        for link in destinations:
            require("://" not in link and (f.parent/unquote(link.split("#")[0])).exists(), (name,link))
            links += 1
    checked = dict(task="PIP-282", status="Historical illustration only", simulation_version=2,
                   report_numeric_table_entries=audit_tables(), local_links=links,
                   digest_checks=checks, confirmed_live_trades=0, comparable_accounts=396,
                   earlier_agreement=summary["controls"]["fields"], independent_fields=independent["checks"],
                   timing_fields=doc("close_risk/Align.json")["total"], display_fields=audited["total"],
                   display_widths=[r["width"] for r in view["views"]], discrepancies=0,
                   files={f:hashof(P/f) for f in files})
    body = (json.dumps(checked,sort_keys=True,indent=2)+"\n").encode()
    target = P/"Verification.json"
    if not target.exists():
        with target.open("xb") as handle:
            handle.write(body)
    require(target.read_bytes()==body,"changed handoff materials")
    print(hashof(target), checked["report_numeric_table_entries"],"report numbers,",links,"links,",checks,"digests")


if __name__ == "__main__":
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"Python 3.12 -B")
    verify()
