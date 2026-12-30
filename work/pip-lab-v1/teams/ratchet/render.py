"""Render the two target comparisons from the frozen CSV, without external resources."""
from decimal import Decimal
from pathlib import Path
import csv
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
NAMES = {"no_split":"No split", "immediate":"Immediate root", "delayed":"Delayed root",
         "marginal20":"20% of new gains", "example_fit":"Through both examples"}


def render():
    with (ROOT/"levels.csv").open(encoding="utf-8", newline="") as f:
        rows = {(r["policy"], int(Decimal(r["high"]))):r for r in csv.DictReader(f)}
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox="0 0 1100 438",
                     role="img", attrib={"aria-labelledby":"title desc"})
    ET.SubElement(svg, "title", id="title").text="Growth ceilings at two settled account highs"
    ET.SubElement(svg, "desc", id="desc").text=(
        "The five allocations each divide the entire account between Growth and locked cash. "
        "The last rule allocates 50 dollars of 100 and 100 dollars of 1,000 to Growth.")
    def rect(x,y,w,h,color):
        ET.SubElement(svg, "rect", x=str(x), y=str(y), width=str(w), height=str(h), fill=color)
    def text(x,y,label,size=16,weight=400,color="#113341"):
        ET.SubElement(svg,"text",x=str(x),y=str(y),fill=color,
                      attrib={"font-family":"Segoe UI,Arial,sans-serif", "font-size":str(size),
                              "font-weight":str(weight)}).text=label
    teal, pale = "#006C68", "#DAE5E9"
    rect(0,0,1100,438,"#FFFFFF")
    text(25,41,"Growth ceilings at two settled highs",26,650)
    for x,color,label in ((25,teal,"Growth"),(138,pale,"Locked Core")):
        rect(x,62,17,13,color)
        text(x+24,74,label,15)
    text(330,74,"Bars show each share of the total. Labels show Growth dollars.",15,400,"#45636D")
    text(25,121,"Rule",18,650)
    for h,x in ((100,260),(1_000,680)):
        text(x,121,f"At ${h:,}",18,650)
    for j,(k, name) in enumerate(NAMES.items()):
        y = 137+j*49
        if j == 4:
            rect(10,y,1070,48,"#F0F7F6")
        rect(18,y,1050,1,"#DCE6E9")
        text(25,y+30,name,17,650 if j == 4 else 400)
        for h,x in ((100,260),(1_000,680)):
            amt = Decimal(rows[k,h]["growth"])
            pct = amt / h
            label = f"${amt:,.2f}" if int(amt) != amt else f"${int(amt):,}"
            rect(x,y+15,250,18,pale)
            rect(x,y+15,round(250*pct,4),18,teal)
            text(x+263,y+30,label,17,650)
    text(25,414,"Illustrative allocations only. Actual order limits apply separately.",15,400,"#45636D")
    result = ET.tostring(svg,encoding="utf-8",xml_declaration=True)
    ET.fromstring(result)
    return result


if __name__ == "__main__":
    (ROOT/"allocation.svg").write_bytes(render())
