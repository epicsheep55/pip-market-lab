"""Draw the verified payment grid and ending-wealth reconciliation, no copied artwork."""
from xml.sax.saxutils import escape
from pathlib import Path
import csv, json, sys
ROOT=Path(__file__).resolve().parent
ink="#12344b"
muted="#435f70"
green="#076c62"
gold="#a04e16"
pale="#dce6eb"
paper="#fbfcfa"
data=json.loads((ROOT/"Results.json").read_bytes())
bills={name:data[name]["bills"]["base_recorded"] for name in ("IJS","IJR")}
with (ROOT/"Payments.csv").open(encoding="utf-8") as f:
    rows=list(csv.DictReader(f))
layout=['<svg width="1280" height="732" viewBox="0 0 1280 732" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="t d">',
    '<title id="t">A third of the monthly bills, at a cost to savings</title>',
    '<desc id="d">After 15 years of growth, IJS funded 38 of 120 payments and IJR funded 39. Both first missed October 2018. Each earned about $60,000 and used over $92,000 of earlier savings.</desc>']

def rect(x,y,w,h,color,r=0):
    layout.append(f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" rx="{r}" fill="{color}"/>')

def text(x,y,value,size=20,fill=ink,bold=False,anchor="start"):
    weight=700 if bold else 400
    layout.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="Arial, sans-serif" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" fill="{fill}">{escape(value)}</text>')

rect(0,0,1280,732,paper)
text(42,49,"FUNDING TEST   /   2001–2025",18,green,True)
text(42,101,"Both funds covered the first 33 months in a row",40,ink,True)
text(42,143,"$40,000 grew for 15 years. From 2016, a December sale set aside up to twelve monthly payments of $4,000.",22,muted)
xx=169
for i in range(10):
    x=xx+i*107
    text(x+47,207,str(2016+i),20,muted,True,"middle")
for index,(fund,result) in enumerate(bills.items()):
    y=225+67*index
    text(42,y+16,fund,23,ink,True)
    text(42,y+41,f"{result['bills']} / 120",19,muted)
    paid=[b for b in rows if b["fund"]==fund and b["case"]=="base_recorded"]
    assert len(paid)==120 and sum(int(a["funded"]) for a in paid)==result["bills"]
    for i,month in enumerate(paid):
        x=xx+i//12*107+i%12*8
        rect(x,y,6.6,38,green if int(month["funded"]) else pale,1.2)
rect(xx,358,16,16,green,1)
text(xx+25,373,"Funded",19,muted)
rect(xx+143,358,16,16,pale,1)
text(xx+168,373,"Missed",19,muted)
text(1228,373,"Each mark shows one month, January to December.",19,muted,False,"end")
rect(42,403,1190,1,"#b6cbd4")
text(42,449,"About three dollars in five came from earlier savings",30,ink,True)
text(42,481,"Net result over the spending decade, against the $480,000 needed for all 120 bills.",20,muted)
for index,(fund,result) in enumerate(bills.items()):
    y=510+60*index
    text(42,y+28,fund,22,ink,True)
    total=480000
    segments=[(result["gain"],green),(result["earlier_wealth_used"],gold),(total-result["paid"],pale)]
    assert abs(sum(a for a,b in segments)-total)<0.02
    pos=xx
    for n,(val,color) in enumerate(segments):
        width=1058*val/total
        rect(pos,y,width-2,42,color)
        text(pos+width/2,y+28,f"${val:,.0f}",19,paper if n!=2 else ink,True,"middle")
        pos+=width
for x,label,col in ((169,"Investment gains",green),(429,"Earlier savings used",gold),(777,"Unfunded bills",pale)):
    rect(x,638,16,16,col,1)
    text(x+25,653,label,19,muted)
text(42,705,"IJS tracks small value stocks. IJR tracks the full S&P 600. Simulated from SEC fund returns, before tax and currency costs.",18,muted)
layout.append("</svg>")
blob=("\n".join(layout)+"\n").encode()
target=ROOT/"Bills.svg"
if target.exists():
    assert blob==target.read_bytes()
else:
    assert sys.argv[1:]==["publish"]
    with target.open("xb") as stream:stream.write(blob)
print("Matched 240 calendar marks and six dollar segments.")
