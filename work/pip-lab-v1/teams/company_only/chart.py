"""Two historical comparisons. Only aggregate modeled values, no quotes."""
from pathlib import Path
import csv
import hashlib
import json
import sys
import xml.etree.ElementTree as ET

HOME = Path(__file__).resolve().parent
assert sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
out = HOME/"results"
receipt = out/"Evidence.json"
assert hashlib.sha256(receipt.read_bytes()).hexdigest()=="542f8be59dab6db9fcc29ec979dc4a08697370fbb7e47897f0cc1b6a8e9904a9"

def read(name):
    f = out/(name+".csv")
    assert hashlib.sha256(f.read_bytes()).hexdigest()==json.loads(receipt.read_bytes())["csv_sha256"][name]
    with f.open(encoding="ascii",newline="") as stream:
        return [r for r in csv.DictReader(stream) if r["cost"]=="standard"]

months, accounts = read("Months"),read("Accounts")
parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 858" width="1200" height="858" role="img" aria-labelledby="headline desc">',
         '<title id="headline">One continuing account and 115 fresh years</title>',
         '<desc id="desc">The five-stock account first reached the cumulative gain target in May 2025. Its best fresh start over any twelve months was 84,952 dollars, short of 88,000. The rolling years overlap.</desc>',
         '<rect width="1200" height="858" rx="12" fill="#f8fafb"/>',
         '<g font-family="Segoe UI,Arial,sans-serif" fill="#183044">']
def label(x,y,txt,size=17,color="#183044",anchor="start",weight=400):
    parts.append(f'<text x="{x}" y="{y:.2f}" fill="{color}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}">{txt}</text>')
def line(x,y,x2,y2,tone="#d8e1e6",width=1,style=""):
    parts.append(f'<line x1="{x:.2f}" y1="{y:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{tone}" stroke-width="{width}" {style}/>')
colors = dict(drift="#006856",resize="#4454bc",qqq="#6d7b88",target="#a5591e")
names = dict(drift="Annual reset",resize="Monthly reset",qqq="QQQ",target="Target")
dash = 'stroke-dasharray="9 6"'
for x,rule in zip((87,358,645,835),colors):
    line(x,37,x+35,37,colors[rule],3,dash if rule=="target" else "")
    label(x+47,43,names[rule],19,colors[rule],weight=600)
def x(i):
    return 96+(1002-96)*i/126
for series in (0,1):
    y0 = 129+373*series
    minimum,maximum = ((0,1200000),(20000,100000))[series]
    def y(v):
        return y0+242*(maximum-v)/(maximum-minimum)
    label(36,y0-39,("One $40,000 account with all gains retained","A new $40,000 account for each 12-month period")[series],25,weight=700)
    label(36,y0-12,("The target adds $4,000 for each completed month.","Each point shows proceeds after 12 months, plotted by its ending month. Starts overlap.")[series],17,"#415e70")
    for v in range(minimum,maximum+1,(300000,20000)[series]):
        line(x(0),y(v),x(126),y(v))
        label(84,y(v)+6,("$0" if v==0 else "$"+format(v/1.e6,".1f")+"m" if v>=1.e6 else f"$"+str(v//1000)+"k"),16,"#4c5e70","end")
    for i in [0,24,48,72,96,126]:
        line(x(i),y0,x(i),y0+242,"#e2e9ed")
        label(x(i),y0+267,("Start" if i==0 else "Jun 2026" if i==126 else "Dec "+str(2015+i//12)),16,"#4c5e70","middle")
    for rule in ("qqq","resize","drift","target"):
        if not series:
            seq = [40000.] + [float(r["closing"]) for r in months if r["strategy"]==rule]
            if rule=="target":
                seq = [40000.+i*4000. for i in range(127)]
            assert len(seq)==127
        else:
            seq = [float(r["cash"]) for r in accounts if r["strategy"]==rule and r["months"]=="12"]
            if rule=="target":
                seq = [88000.]*115
            assert len(seq)==115
        assert min(seq)>=minimum and max(seq)<=maximum
        pts = " ".join(f"{x(i):.2f},{y(v):.2f}" for i,v in enumerate(seq,127-len(seq)))
        color = colors[rule]
        style = dash if rule=="target" else ""
        thickness = 3.2 if rule=="drift" else 2.3
        parts.append(f'<polyline fill="none" stroke="{color}" stroke-width="{thickness}" stroke-linejoin="round" points="{pts}" {style}/>')
        pos = y(seq[-1])
        offset = {"target":-13,"drift":2,"resize":11,"qqq":0}[rule] if series else 0
        line(1002,pos,1021,pos+offset,color,1.5)
        label(1030,pos+offset+6,"$"+format(seq[-1],",.0f"),18,color,weight=600)
label(38,825,"January 2016 to June 2026   •   After modeled trading charges   •   Survivor sample   •   No withdrawals",17,"#415e70")
parts.append("</g></svg>")
xml = ("\n".join(parts)+"\n").encode("utf8")
root=ET.fromstring(xml)
assert len(root.findall(".//{http://www.w3.org/2000/svg}polyline"))==8
f = HOME/"Balances.svg"
if not f.exists():
    with f.open("xb") as fp:
        fp.write(xml)
assert f.read_bytes()==xml
print(hashlib.sha256(xml).hexdigest())
