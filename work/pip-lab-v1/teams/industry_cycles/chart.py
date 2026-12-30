"""Draw aggregate payment and retention outcomes by launch year using saved study results."""
from pathlib import Path
import json
import csv
from html import escape
from collections import Counter

root=Path(__file__).resolve().parent
with (root/"Starts.csv").open(encoding="utf-8",newline="") as f:
    rows=list(csv.DictReader(f))
result=json.loads((root/"Summary.json").read_text())
stats={(r["cost_bps"],r["rule"]):r["thirty_years"] for r in result["results"]}
out=['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="523" viewBox="0 0 1160 523" role="img" aria-labelledby="title desc">',
     '<title id="title">Which accounts covered a decade of monthly payments?</title>',
     '<desc id="desc">Each column is one overlapping January start. Adaptive paid all 120 months for 15 of 69 starts and preserved the year-20 balance for just one, compared with 40 and 18 for equal monthly.</desc>',
     '<rect width="1160" height="523" fill="#f9faf8"/>']
def txt(x,y,label,size=14,weight=400,color="#182b36",align="start"):
    out.append(f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{align}">{escape(label)}</text>')
def line(x,y,x2,y2):
    out.append(f'<path d="M{x} {y}L{x2} {y2}" stroke="#cdd6d6" stroke-width="1"/>')
def mark(x,y,key):
    color=["#cbd4db","#bb661e","#007565"][key]
    h=[8,18,23][key]
    out.append(f'<rect x="{x-4.5}" y="{y-h/2}" width="9" height="{h}" fill="{color}" rx="1.5"/>')
    if key==2:
        out.append(f'<circle cx="{x}" cy="{y}" r="2.2" fill="white"/>')

txt(32,43,"Which accounts covered a decade of monthly payments?",28,700)
txt(32,72,"Each column starts with $40,000 in January of the year shown. Payments of $4,000 begin in year 21 when prior gains can cover them.",16)
mark(38,109,0)
txt(54,114,"Missed at least one payment",15)
mark(312,109,1)
txt(328,114,"Paid all 120, ended below year 20",15)
mark(638,109,2)
txt(654,114,"Paid all 120, kept or exceeded year-20 wealth",15)
line(32,138,1128,138)
txt(32,166,"January launch",14,700)
x0=214
def at(year): return x0+(year-1928)*10.8
for year in [1928,1935,1945,1955,1965,1975,1985,1996]:
    txt(at(year),166,str(year),13,700,align="middle")
    line(at(year),173,at(year),438)
txt(1017,166,"Paid all",14,700,align="middle")
txt(1100,166,"Kept",14,700,align="middle")
for bps,top in ((20,190),(50,328)):
    txt(32,top,f"{bps/100:.2f}% per side",14,700,"#406577")
    for i,(rule,label) in enumerate([("adaptive","Adaptive"),("equal","Equal monthly"),("hold","Buy and hold")]):
        selected=[r for r in rows if int(r["cost_bps"])==bps and r["rule"]==rule]
        assert [int(r["start"]) for r in selected]==list(range(1928,1997))
        c=Counter()
        y=top+24+i*36
        txt(32,y+5,label,16)
        for r in selected:
            k=0 if int(r["fixed_count"])<120 else 1+int(r["fixed_retained"]=="True")
            c[k]+=1
            mark(at(int(r["start"])),y,k)
        assert c[1]+c[2]==stats[bps,rule]["fixed_120"]
        assert c[2]==stats[bps,rule]["fixed_120_retained"]
        txt(1017,y+5,str(c[1]+c[2]),17,700,align="middle")
        txt(1100,y+5,str(c[2]),17,700,"#007565","middle")
line(32,452,1128,452)
txt(32,478,"Adjacent starts share 29 years. Clusters can reflect the same market history. Each row covers 69 overlapping starts.",15,700)
txt(32,503,"Nominal USD after modeled trading charges, before taxes. Calculated from Kenneth R. French’s 12 US industry research portfolios.",14,400,"#425765")
out.append("</svg>")
(root/"Payments.svg").write_text("\n".join(out)+"\n",encoding="utf-8")
