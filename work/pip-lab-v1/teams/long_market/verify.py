"""Verify frozen inputs, published comparisons, chart values and local references, then seal once."""
import csv
import json
import re
import statistics as st
import sys
from pathlib import Path
from urllib.parse import unquote
import xml.etree.ElementTree as ET

from model import HERE as D, sha
from run import stamp, dump, same_or_new


def obj(name):
    return json.loads((D/name).read_bytes())


def rows(name):
    with (D/name).open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def files_match(files, folder=D):
    assert all(sha(folder/k)==v for k,v in files.items())


def validate():
    a = obj("independent/Receipt.json")
    b = obj("independent/trigger/Receipt.json")
    assert not a["mismatches"] and not a["nearest_cent_differences"] and not b["mismatches"]
    assert sum(a["checks_per_table"].values()) == 326848
    assert sum(b["comparisons"].values()) == 20496
    files_match(obj("Lock.json")["inputs"])
    files_match(obj("Receipt.json")["outputs"])
    files_match(obj("trigger/Lock.json")["inputs"])
    files_match(obj("trigger/Receipt.json")["hashes"],D/"trigger")
    files_match(a["independent_sha256"],D/"independent")
    files_match(a["lead_outputs"])
    files_match(b["lead"],D/"trigger")
    files_match(b["independent"],D/"independent"/"trigger")
    assert obj("Receipt.json")["lock_sha256"] == sha(D/"Lock.json")
    assert obj("Lock.json")["sealed_utc"] < obj("Receipt.json")["scored_utc"]
    assert obj("Receipt.json")["scored_utc"] < obj("trigger/Lock.json")["time_utc"]
    assert obj("trigger/Lock.json")["time_utc"] < obj("trigger/Receipt.json")["time_utc"]
    assert obj("Source.json")["sha256"] == sha(D/"private"/"histret.html")
    assert obj("Sequence.json")["critic"] == sha(D/"independent"/"OrderSensitivity.json")
    allrows = rows("Cohorts.csv")
    assert len(allrows)==a["paths"]==10_340
    assert max(int(r["spend_earned"]) for r in allrows)==14
    assert not any(int(r["growth"])<=30 and int(r["full"])==20 for r in allrows)
    assert not any(r["first_gain"]=="1" or int(r["every_year"]) for r in allrows)
    assert not any(int(r["capital_kept"]) and r["strategy"] not in ("Equity","Reserve") for r in allrows)
    main = (D/"README.md").read_text(encoding="utf8")
    trigger = (D/"trigger"/"Findings.md").read_text(encoding="utf8")
    def equity(g,c="Base",omit=False):
        return [r for r in allrows if r["strategy"]=="Equity" and r["growth"]==str(g)
                and r["cost"]==c and bool(r["removed"])==omit]
    def outcomes(group):
        return [sum(r["full"]=="20" for r in group),sum(int(r["capital_kept"]) for r in group)]
    for g in (10,20,30,40,50):
        part = equity(g)
        earned = sum(bool(r["first_gain"]) for r in part)
        wealth = st.median(float(r["growth_end"]) for r in part)
        n = st.median(int(r["full"]) for r in part)
        paid, retained = outcomes(part)
        assert f"| {g} | {len(part)} | \u0024{wealth:,.0f} | {earned} | {n} | {paid} | {retained} |" in main.replace("**","")
    for g, expected in [(40,[[12,5],[2,0],[1,0],[0,0]]),(50,[[24,22],[21,9],[21,11],[8,0]])]:
        assert [outcomes(equity(g,c,rm)) for rm in (False,True) for c in ("Base","Stress")]==expected
    kept = {r["start"] for r in equity(40) if r["capital_kept"]=="1"}
    assert kept == {"1942","1943","1947","1948","1949"}
    assert {r["removed"] for r in equity(40,omit=True) if r["start"] in kept}=={"1954"}
    assert not any(r["full"]=="20" and int(r["start"])>=1958 for r in equity(40))
    assert len([r for r in equity(40) if int(r["start"])>=1958])==7
    assert len([r for r in equity(40) if int(r["start"])<=1940])==13
    assert not any(r["full"]=="20" and int(r["start"])<=1940 for r in equity(40))
    assert sorted(r["first_average"] for r in equity(50) if r["first_average"])==["49","50"]
    assert st.median(int(r["first_gain"]) for r in equity(40))==23
    assert not any(r["first_average"] for r in equity(40))
    assert sum(bool(r["first_three"]) for r in equity(40))==16
    for row in rows("Horizon.csv"):
        if row["cost"]=="Base" and row["strongest_replaced"]=="0" and row["growth"]=="40" and row["strategy"] not in ("House","Gold","FourWay"):
            wealth = float(row["growth_end_median"])
            annual = float(row["annual_capacity_median_zero_for_infeasible"])
            assert f'| \u0024{wealth:,.0f} | {row["all_paid"]} | {row["capital_kept"]} | \u0024{annual:,.0f} |' in main
    signals = rows("trigger/Signals.csv")
    assert len(signals)==b["attempts"]==1296
    assert sum(r["wait"]!="" for r in signals)==b["activated"]==531
    assert sum(r["wait"]=="" for r in signals)==b["no_signal"]==765
    assert outcomes(signals)==[b["all_paid"],b["capital_preserved"]]==[130,53]
    assert not any(int(r["every_year"]) for r in signals)
    def on_signal(name,c="Base"):
        return [r for r in signals if r["strategy"]=="Equity" and r["cost"]==c and r["signal"]==name]
    for name in ("Gain","160000","480000","960000","1200000","1600000"):
        active = [int(r["wait"]) for r in on_signal(name) if r["wait"]]
        paid,retained=outcomes(on_signal(name))
        high = outcomes(on_signal(name,"Stress"))[1]
        assert f"| {len(active)} | {st.median(active):g} years | {paid} | {retained} | {high} |" in trigger
    plotted = [equity(40), equity(40,"Stress"), equity(50), equity(50,"Stress"),equity(50,"Stress",True)]
    plotted.extend(on_signal(n) for n in ("Gain","160000","480000","960000","1200000","1600000"))
    matrix = [r for cohort in plotted for r in cohort]
    elements = ET.parse(D/"Starts.svg").getroot().findall("{http://www.w3.org/2000/svg}g")
    assert len(matrix)==len(elements)==317
    for r,svg in zip(matrix,elements,strict=True):
        status = "idle" if r.get("wait") == "" else "kept" if int(r["capital_kept"]) else "paid" if r["full"]=="20" else "miss"
        assert status==svg.attrib["data-status"]
        tip=svg.find("{http://www.w3.org/2000/svg}title").text
        assert tip.startswith(r["start"]+" start.")
        if status!="idle":
            assert ("USD "+format(float(r["end"]),",.0f")+".") in tip and ("Full payments "+r["full"]+" of 20.") in tip
    content = (D/"Starts.png").read_bytes()
    assert content[:8]==b"\x89PNG\r\n\x1a\n"
    assert (int.from_bytes(content[16:20],"big"),int.from_bytes(content[20:24],"big"))==(1480,1088)
    count=0
    for note in D.rglob("*.md"):
        for raw in re.findall(r"\]\(([^)]+)\)",note.read_text(encoding="utf-8-sig")):
            if raw.startswith(("https://","http://","#")):
                continue
            path = (note.parent/unquote(raw.split("#")[0])).resolve()
            assert path.is_relative_to(D) and "private" not in path.relative_to(D).parts
            assert path.is_file() or (path==D/"Release.json" and sys.argv[1:]==["--seal"])
            count+=1
    return dict(cohort_fields_verified=sum(a["checks_per_table"].values()),trigger_fields_verified=sum(b["comparisons"].values()),
                svg_cases_checked=len(elements),local_reference_count=count,initial_paths=len(allrows),signals=len(signals),
                observed_years=96,executable_prices_verified=0,monthly_cash_flows_verified=0,agents=3)


if __name__ == "__main__":
    assert sys.version_info[:2] == (3,12)
    audit=validate()
    paths = sorted(p for p in D.rglob("*") if p.is_file() and p.name!="Release.json"
                   and "private" not in p.relative_to(D).parts and "__pycache__" not in p.parts)
    hashes = {p.relative_to(D).as_posix():sha(p) for p in paths}
    if sys.argv[1:]==["--seal"]:
        assert not (D/"Release.json").exists()
        same_or_new("Release.json",dump(dict(task="PIP-273",checked=stamp(),verification=audit,files=hashes)))
    else:
        assert not sys.argv[1:] and audit==obj("Release.json")["verification"]
        files_match(obj("Release.json")["files"])
    print(audit, "verified", len(hashes), "files")
