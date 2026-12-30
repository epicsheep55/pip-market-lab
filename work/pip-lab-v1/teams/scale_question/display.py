"""Render audited monetary results without loading price data or selecting trades."""
from datetime import datetime, UTC
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tape import ROOT, RATES, CASES, WINDOWS, Q, sha, load, check, record, csv_body


def dollars(v,signed=True,places=2):
    if v is None:
        return "—"
    prefix="−" if v<0 else "+" if v>0 and signed else ""
    value=(Decimal(abs(v))/Q).quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_UP)
    return f"{prefix}${value:,.{places}f}"


def pc(v,places=3):
    return f"{Decimal(v):.{places}f}%".replace("-","−")


def table(labels,rows):
    out=["| "+" | ".join(labels)+" |","|---|"+"---:|"*(len(labels)-1)]
    for data in rows:
        check(len(data)==len(labels),"table dimensions")
        out.append("| "+" | ".join(str(x) for x in data)+" |")
    return out+[""]


def render(months):
    """A common horizontal dollar scale with a fixed $400 reference in both resets."""
    chart=['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="834" viewBox="0 0 1100 834" role="img" aria-labelledby="heading explanation">',
      '<title id="heading">Four months out of twelve exceeded $400</title>',
      '<desc id="explanation">Adaptive mix, $40,000 with hypothetical $3,100 purchases. Independent six-month starts. The table alongside this chart provides all amounts.</desc>',
      '<rect width="1100" height="834" rx="18" fill="#101d29"/>',
      '<g font-family="Segoe UI, Arial, sans-serif">']
    def text(x,y,msg,size=18,color="#e6eef4",weight=400,anchor="start"):
        chart.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" font-size="{size}" font-weight="{weight}">{escape(msg)}</text>')
    def line(x1,y1,x2,y2,stroke,dash=""):
        attr=f' stroke-dasharray="{dash}"' if dash else ""
        chart.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="1.6"{attr}/>')
    text(42,44,"PIP   /   ADAPTIVE MIX     •     STANDARD COSTS",14,"#91b7c9",700)
    text(40,91,"Four of twelve months exceeded $400",36,"#f4f9fc",700)
    text(42,124,"Each six-month period starts at $40,000. The same $3,100 purchase size is used throughout.",19,"#bfd0dd")
    zero=429
    factor=0.146
    threshold=zero+400*factor
    text(43,166,"Sale month",15,"#a5bdce",600)
    text(269,166,"Net change",15,"#a5bdce",600,"end")
    text(zero-9,166,"$0",15,"#c3d4de",600,"end")
    text(threshold+8,166,"$400 target",15,"#f6cf75",600)
    text(1056,166,"Month return",15,"#a5bdce",600,"end")
    hits=0
    for number,window in enumerate(WINDOWS):
        y0=189+number*284
        rows=[r for r in months if r["window"]==window and r["case"]=="scaled" and r["rate"]=="standard"]
        check(len(rows)==6,"month count")
        total=sum(r["net"] for r in rows)
        chart.append(f'<rect x="28" y="{y0}" width="1044" height="34" rx="5" fill="#20374a"/>')
        text(43,y0+23,"AUG 2025 – JAN 2026" if number==0 else "FEB – JUL 2026",15,"#d5e5f1",700)
        text(1056,y0+23,"Six-month net   "+dollars(total),16,"#d5e5f1",600,"end")
        for j,m in enumerate(rows):
            center=y0+58+38*j
            v=m["net"]
            val=zero+factor*v/Q
            check(285<val<922,"bar clipping")
            hits+=int(v>400*Q)
            label=datetime.fromisoformat(m["month"]+"-01").strftime("%b %Y")
            hue="#72dac2" if v>=0 else "#ffa48f"
            if j:
                line(43,center-19,1056,center-19,"#20313f")
            text(43,center+6,label,17)
            text(269,center+6,dollars(v),18,hue,600,"end")
            text(1056,center+6,pc(Decimal(100)*v/m["opening"],2),17,"#e2edf4",600,"end")
            chart.append(f'<rect data-month="{m["month"]}" x="{min(zero,val):.4f}" y="{center-8.5}" width="{abs(val-zero):.4f}" height="17" rx="2" fill="{hue}"/>')
        line(zero,y0+39,zero,y0+267,"#a3b7c6")
        line(threshold,y0+39,threshold,y0+267,"#f6cf75","4 3")
    check(hits==4,"chart target")
    text(42,778,"The dashed line marks 1% of the initial balance. Month returns use opening settled equity.",16,"#b9cfdd")
    text(42,806,"Hypothetical historical fills at 0.20% plus $0.0031 per side. Liquidity at $3,100 remains unknown.",16,"#b9cfdd")
    chart+=["</g>","</svg>"]
    raw=("\n".join(chart)+"\n").encode("utf-8")
    tree=ET.fromstring(raw)
    bars={s.attrib["data-month"]:s for s in tree.iter() if "data-month" in s.attrib}
    check(len(bars)==12,"chart identity")
    for result in months:
        if result["case"]!="scaled" or result["rate"]!="standard":
            continue
        left=bars[result["month"]].attrib
        pixels=float(left["width"])*(-1 if float(left["x"])<zero else 1)
        check(abs(pixels-factor*result["net"]/Q)<=.000051,"chart geometry")
    return raw


def present():
    paths=load(ROOT/"Accounts.json")
    costs=load(ROOT/"Details.json")
    months=load(ROOT/"Monthly.json")
    markers=load(ROOT/"MonthChecks.json")
    limits=load(ROOT/"Slippage.json")
    detail={(r["window"],r["case"],r["rate"]):r for r in costs}
    table_rows=[]
    for row in paths:
        add=detail[row["window"],row["case"],row["rate"]]
        table_rows.append(dict(**row,**add["settled_gain_percent"],fixed_cost=add["fixed_cost"],
           proportional_cost=add["proportional_cost"],original_cap_budget_end=add["original_cap_budget_end"],
           literal_best_month=add["cuts"]["literal"]["removed"],without_literal_net=add["cuts"]["literal"]["net"],
           no_month_budget_end=add["cuts"]["month"]["budget_end"],no_sale_budget_end=add["cuts"]["sale"]["budget_end"]))
    calendar=[]
    for row,marker in zip(months,markers,strict=True):
        check(all(row[k]==marker[k] for k in ("window","case","rate","month")),"month table")
        calendar.append({**row,**marker})
    label={"free":"Zero","lower":"Lower","standard":"Standard","higher":"Higher"}
    title={"small":"$8 with 62¢ purchases","idle":"$40,000 with 62¢ purchases","scaled":"$40,000 with hypothetical $3,100 purchases"}
    window={"validation":"Aug 2025–Jan 2026","later":"Feb–Jul 2026"}
    body=["# PIP-197 | All sizes and cost assumptions","",
         "[Findings](README.md) · [Accounts](Accounts.csv) · [Monthly cash](Monthly.csv) · [Slippage tests](Slippage.csv)","",
         "Each period starts separately. Every original path uses 124 fixed purchases. The monthly equivalent is the constant rate giving the same six-month total. "
         "Each monthly observation assigns the full round trip to its UTC sale date. Cash earns zero. The SOL reference holds one purchase of the same size for the period.","",
         "| Case | Percentage each way | Fixed fee each way |","|---|---:|---:|","| Zero | 0% | $0 |","| Lower | 0.10% | $0.000310 |",
         "| Standard | 0.20% | $0.003100 |","| Higher | 0.50% | $0.006200 |","",
         "The enlarged order requires enlarged dollar caps, stable pricing and adequate liquidity. None has been established for live execution. "
         "A dagger (†) marks an arithmetic result beyond an unaffordable purchase in the original $8 higher-cost later account. "
         "The $40,000 account with unchanged 62¢ orders could cover that sequence under the modeled cash rule. "
         "A dash in a slippage column means the starting rate already failed.",""]
    for c in CASES:
        body+=["## "+title[c],""]
        places=2 if c=="scaled" else 6
        unit=lambda v:dollars(v,True,places)
        for w in WINDOWS:
            current=[r for r in table_rows if r["case"]==c and r["window"]==w]
            body+=["### "+window[w]+" · Net changes",""]
            def row_label(d):
                return label[d["rate"]]+(" †" if d["budget_end"] is None else "")
            body+=table(["Costs","Fixed only","Percent only","Both","SOL","6-month return","Monthly equivalent","Months >1%"],
                  [[row_label(r),unit(r["fixed_only"]),unit(r["proportional_only"]),unit(r["net"]),unit(r["sol"]),
                    pc(r["six_month_pct"],6 if c=="idle" else 3),pc(r["constant_monthly_pct"],6 if c=="idle" else 3),r["above_one"]]
                   for r in current])
            body+=["### "+window[w]+" · Concentration and funding",""]
            body+=table(["Costs","Budget ending cash","No best sale","Sales left","No best positive month","Sales left","Drawdown"],
                  [[row_label(r),dollars(r["budget_end"],False,places),unit(r["no_sale_net"]),r["no_sale_n"],unit(r["no_month_net"]),
                    r["no_month_n"],dollars(r["draw"],False,places)] for r in current])
    body+=["## Month-by-month change on $3,100 purchases","",
           "The month-return column uses the opening settled balance at standard costs. Its $400 comparison uses 1% of the initial $40,000. "
           "An open purchase is tracked at its cost. A settled result cannot show the largest intratrade loss.",""]
    for w in WINDOWS:
        body+=["### "+window[w],""]
        selected=[r for r in calendar if r["window"]==w and r["case"]=="scaled"]
        index={(r["month"],r["rate"]):r for r in selected}
        body+=table(["UTC month","Sales","Zero","Lower","Standard","Higher","Standard return","Standard vs $400"],
            [[m,index[m,"standard"]["n"]]+[dollars(index[m,r]["net"]) for r in RATES]+
             [pc(index[m,"standard"]["percent"],2),dollars(index[m,"standard"]["net"]-400*Q)]
             for m in sorted({r["month"] for r in selected})])
    body+=["## Maximum additional price cost per side","",
           "Each figure gives extra basis points on top of the original rate, with fixed fees unchanged. One basis point is 0.01 percentage point. "
           "The next 0.01 basis point erases the positive result. The sale and month challenges remove the largest positive contribution at the tested rate. "
           "A calendar of entirely losing months keeps every loss. The separate highest-month column in the [account file](Accounts.csv) follows the older convention of dropping even the least negative month.",""]
    show=lambda v:"—" if v is None else f"{v/100:.2f}"
    for w in WINDOWS:
        current=[m for m in limits if m["window"]==w]
        x={(v["case"],v["rate"],v["mode"]):v["extra_q"] for v in current}
        check(all(x["small",r,z]==x["idle",r,z] for r in RATES for z in ("all","sale","month")),"tiny ticket margins")
        body+=["### "+window[w]+" · Extra basis points",""]
        body+=table(["Costs","62¢ all","62¢ no best sale","62¢ no best month","$3,100 all","$3,100 no best sale","$3,100 no best month"],
                  [[label[r]]+[show(x[c,r,z]) for c in ("small","scaled") for z in ("all","sale","month")] for r in RATES])
    body+=["The two 62¢ accounts have identical price margins because the original purchase size and dates stay fixed. "
           "Full funding, first blocked decisions and the neighboring gain and loss checks are recorded separately in [the threshold evidence](Tolerance.json).",""]
    return {"Months.svg":render(months),"Tables.md":"\n".join(body).encode("utf-8"),"Accounts.csv":csv_body(table_rows),
            "Monthly.csv":csv_body(calendar),"Slippage.csv":csv_body(limits)}


def bind():
    files={x:sha(ROOT/x) for x in ("display.py","tape.py","Receipt.json","Agreement.json","crosscheck/Agreement.json","challenge/Comparison.json")}
    for f,h in load(ROOT/"Receipt.json")["sha256"].items():
        check(sha(ROOT/f)==h,"display receipt")
    check(load(ROOT/"Agreement.json")["differences_outside_tolerance"]==load(ROOT/"crosscheck/Agreement.json")["differences"]
          ==load(ROOT/"challenge/Comparison.json")["disagreements"]==0,"independent checks")
    dest=ROOT/"DisplaySeal.json"
    if sys.argv[1:]==["seal"] and not dest.exists():
        record(dest.name,dict(utc=datetime.now(UTC).isoformat(),sha256=files))
    check(load(dest)["sha256"]==files,"display inputs")


if __name__=="__main__":
    check(sys.argv[1:] in (["seal"],["run"]),"seal or run")
    bind()
    if sys.argv[1]=="run":
        result={n:record(n,b) for n,b in present().items()}
        print(record("Publication.json",dict(seal=sha(ROOT/"DisplaySeal.json"),sha256=result)))
