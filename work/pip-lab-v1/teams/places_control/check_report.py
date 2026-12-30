"""Check the published tables and links against the verified study without modifying results."""
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
import re
import json
import sys
from control import HERE, rows, require, digest, write_or_check, json_bytes


def dollars(value, denominator=1, plus=True):
    sign = "−" if int(value)<0 else "+" if plus else ""
    return f"{sign}${abs(D(value))/D(denominator*1_000_000):.6f}"


def report():
    text = (HERE/"README.md").read_text(encoding="utf-8")
    references = re.findall(r"\]\(([^)]+)\)",text)
    require(all((HERE/p).is_file() for p in references),"missing link")
    tables = []
    for body in re.findall(r"(?m)(?:^\|.*\|\n)+",text):
        tables.append([[cell.strip() for cell in line.strip("|").split("|")]
                       for line in body.splitlines()[2:]])
    require([len(t) for t in tables] == [4,7,4,3,4],"unexpected Markdown tables")
    result = {(r["window"],r["cost"],r["year"],r["scenario"]):r for r in rows(HERE/"Results.csv")}
    exposures = {(r["window"],r["cost"]):r for r in rows(HERE/"Exposure.csv")}
    verification = json.loads((HERE/"Verification.json").read_bytes())
    bounds = {(r["window"],r["cost"]):r for r in verification["clocks"]["gap_bounds_sum_11"]}
    checked = 0

    def expect(table, index, values):
        nonlocal checked
        shown = tables[table][index][1:]
        require(shown == values,f"table {table} row {index} expected {values!r} saw {shown!r}")
        checked += len(values)

    index = 0
    for i, (w,c) in enumerate(exposures):
        a = exposures[w,c]
        r = result[w,c,"all","frozen"]
        net = dollars(r["keep"])
        edge = dollars(r["edge_sum_11"],11)
        expect(0,i,[dollars(a["final_cash"],plus=False),net,dollars(r["alt_sum_11"],11),
                    dollars(r["alt_median"]),edge,r["rank"]])
        if i != 1:
            active = sum(int(a["days_with_"+x]) for x in ("one","two","three"))
            expect(3,index,[r["lots"],r["starts"],r["repeated_starts"],str(active),
                            f'{int(r["keep_dates"]):,}',str(int(float(a["median_dates"]))),
                            f'{D(r["alt_dates_sum_11"])/11:,.1f}',
                            f'{r["earlier_date_sum_11"]} / {int(r["lots"])*11:,}'])
            index+=1
        sensitivity = [dollars(result[w,c,"all",s]["edge_sum_11"],11)
                       for s in ("same_close","omit_keep_low")]
        expect(4,i,[edge,sensitivity[0],dollars(bounds[w,c]["upper"],11),sensitivity[1]])
    for year in range(2020,2027):
        cells = []
        for c in ("standard","stress"):
            r = result["early" if year<2024 else "later",c,str(year),"frozen"]
            cells.extend([r["lots"],dollars(r["keep"]),dollars(r["edge_sum_11"],11),r["rank"]]
                         if int(r["lots"]) else ["0","—","—","—"])
        expect(1,year-2020,cells)
    cohort = [r for r in rows(HERE/"Original.csv") if r["cost"]=="standard" and r["entry"]=="2024-10-07"]
    for i,r in enumerate(cohort):
        y,m,d = r["exit"].split("-")
        month = {"10":"October","11":"November","12":"December"}[m]
        require(y=="2024" and tables[2][i][0]==r["ticker"],"cohort label mismatch")
        expect(2,i,[str(int(d))+" "+month,dollars(r["net"])])
    expect(2,3,["",dollars(sum(int(r["net"]) for r in cohort))])
    return dict(verified_table_values=checked,local_references=len(references),tables=len(tables),
                sha256={name:digest(HERE/name) for name in ("README.md","Verification.json",
                        "check_report.py","critic/README.md","critic/Clock.md","critic/Verified.json")})


if __name__=="__main__":
    result = report()
    write_or_check({"ReportCheck.json":json_bytes(result)},"--write" in sys.argv)
    print(json.dumps(result,indent=2))
