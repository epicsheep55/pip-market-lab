"""Render booked changes already present in the verified account records."""
from datetime import datetime
from html import escape
import math
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs import HERE, LEFT, RIGHT, HOUR, stamp, shift, old, require, read, save, sha, encoded
from audit import verify_inputs, summary

COLORS = {"standard":"#006d5e","stress":"#a43f2b","lower":"#604aa0","ink":"#172f37","muted":"#465b62"}


def number(amount,digits=4):
    return "$"+f"{amount/1e6:.{digits}f}"


def signed(amount):
    return ("−" if amount<0 else "+" if amount>0 else "")+f"{abs(amount)/10000:.4f}¢"


def render(data):
    books={a["cost"]:a for a in data["Accounts.json"] if a["policy"]=="Monthly" and a["sizing"]=="Growth"}
    require(len(books)==3 and all(a["complete"] for a in books.values()))
    sales={cost:[o for o in data["Positions.csv"] if o["policy"]=="Monthly" and o["sizing"]=="Growth"
                 and o["cost"]==cost] for cost in books}
    values=[old.START]+[int(r["settled_after"]) for orders in sales.values() for r in orders]
    span=max(values)-min(values)
    tick=next((step for step in (25_000,50_000,100_000,200_000,250_000,500_000,1_000_000,2_000_000,
                  5_000_000,10_000_000,20_000_000) if step>=max(20_000,span/4)),max(1,span//3))
    lo=(min(values)-tick//3)//tick*tick
    hi=((max(values)+tick//3+tick-1)//tick)*tick
    x0,x1=94,1030
    y0,y1=160,354
    x=lambda t:x0+(t-stamp(LEFT))*(x1-x0)/(stamp(RIGHT)-stamp(LEFT))
    y=lambda v:y0+(hi-v)*(y1-y0)/(hi-lo)
    doc=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 556" width="1080" height="556" role="img" aria-labelledby="title desc">',
         '<title id="title">Four monthly decisions in one $8 paper account</title>',
         '<desc id="desc">Settled balances at standard, higher and thin charges. '+escape(
             ". ".join(label+" ends at "+number(books[k]["final"],6) for k,label in
                        (("standard","Standard"),("stress","Higher"),("lower","Thin"))))+'.</desc>',
         '<rect width="1080" height="556" rx="14" fill="#fafbf7"/>',
         '<g font-family="Segoe UI, Arial, sans-serif" font-variant-numeric="tabular-nums">']
    def text(x,y,what,size=16,bold=400,color="ink",anchor="start"):
        doc.append(f'<text x="{x:.2f}" y="{y:.2f}" fill="{COLORS[color]}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}">{escape(str(what))}</text>')
    def line(x0,y0,x1,y1,color,weight=1,dashes="none"):
        doc.append(f'<path d="M{x0:.2f} {y0:.2f}L{x1:.2f} {y1:.2f}" fill="none" stroke="{color}" stroke-width="{weight}" stroke-dasharray="{dashes}"/>')
    text(31,40,"One $8 balance over four months",28,650)
    text(1030,37,"PIP 201   /   AUG – NOV 2026",14,650,"muted","end")
    text(32,68,"Each line follows the same monthly choices. Only the cost assumptions change.",16,400,"muted")
    for r in data["Choices.csv"]:
        first=stamp(r["month"])
        last=stamp(shift(r["month"],1))
        center=(x(first)+x(last))/2
        text(center,104,datetime.fromisoformat(r["month"]+"-01").strftime("%B"),17,600,"ink","middle")
        text(center,129,r["role_name"],16,400,"muted","middle")
        line(x(first),145,x(first),363,"#d7e1dd")
        delta=int(r["net"])
        text(center,392,signed(delta),18,600,"standard" if delta>0 else "stress" if delta<0 else "ink","middle")
        text(center,416,f'{r["purchases"]} buys · {r["sales"]} sales',14,400,"muted","middle")
    line(x1,145,x1,363,"#d7e1dd")
    for v in range(lo,hi+1,tick):
        text(80,y(v)+5,number(v,3 if tick<50_000 else 2),14,600 if v==old.START else 400,"muted","end")
        line(x0,y(v),x1,y(v),"#8ca09a" if v==old.START else "#d7e1dd",1.4 if v==old.START else 1,
             "4 4" if v==old.START else "none")
    patterns={"standard":"none","lower":"2 5","stress":"7 5"}
    for case in ("lower","stress","standard"):
        curve=[f'M{x0} {y(old.START):.3f}']
        for sale in sales[case]:
            curve.append(f'H{x(int(sale["observed"])+HOUR):.3f}V{y(int(sale["settled_after"])):.3f}')
        curve.append(f'H{x1}')
        d="".join(curve)
        width=3.2 if case=="standard" else 2.4
        doc.append(f'<path d="{d}" stroke="{COLORS[case]}" stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round" fill="none" stroke-dasharray="{patterns[case]}"/>')
    line(30,443,1050,443,"#d1dbd6")
    for j,(tag,label) in enumerate((("standard","Standard"),("stress","Higher"),("lower","Thin"))):
        start=63+338*j
        line(start,476,start+44,476,COLORS[tag],3,patterns[tag])
        text(start+54,482,label,17,550,"muted")
        text(start+275,482,number(books[tag]["final"],6),19,650,tag,"end")
    text(32,524,"Monthly figures use standard charges and the sale date. Unsettled gains are excluded. Historical simulation only.",15,400,"muted")
    doc.append("</g></svg>")
    raw=("\n".join(doc)+"\n").encode()
    ET.fromstring(raw)
    return raw


if __name__=="__main__":
    old.runtime()
    require(len(sys.argv)==2)
    proof=sys.argv[1]
    require(encoded(summary(proof))==read(HERE/"Checks.json"))
    print(save("Path.svg",render(verify_inputs(proof)[1])))
