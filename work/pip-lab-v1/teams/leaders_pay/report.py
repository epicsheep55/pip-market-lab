"""Summarize sealed results only. No further simulations or revised rules."""
import csv
import hashlib
from html import escape
import io
from itertools import product
import json
from pathlib import Path
import sys
from xml.etree.ElementTree import fromstring

HOME = Path(__file__).resolve().parent
RESULTS = HOME/"results"
sha = lambda raw:hashlib.sha256(raw).hexdigest()
raw = (RESULTS/"Evidence.json").read_bytes()
assert sha(raw)=="9684a8994fe4071bab5dbf4997cf64f36c90bb3d6bf35e822877c8e9e4a32cea"
evidence = json.loads(raw)
for key,meta in evidence["files"].items():
    assert sha((RESULTS/(key+".csv")).read_bytes())==meta["sha256"]


def read(name):
    with (RESULTS/(name+".csv")).open(newline="",encoding="ascii") as f:
        return list(csv.DictReader(f))


def write(path,data):
    assert path.resolve()==path and path.parent==HOME
    if isinstance(data,list):
        buf = io.StringIO()
        w = csv.DictWriter(buf,list(data[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(data)
        data = buf.getvalue()
    b = data.encode("utf-8")
    if not path.exists():
        with path.open("xb") as f:
            f.write(b)
    assert path.read_bytes()==b
    print(path.name,sha(b))


def select(rows,**f):
    return [r for r in rows if all(r[k]==v for k,v in f.items())]


def calculate():
    completed,refused = read("Cohorts"),read("Failures")
    all_rows = completed+refused
    counts = []
    for st,cost,mode in product(("drift","drift_no_best","qqq"),("standard","stress"),("lock","soft","float")):
        options = dict(strategy=st,cost=cost,policy=mode)
        a = select(all_rows,**options)
        b = [r for r in a if r["gain12_active"]]
        qualified = [r for r in b if float(r["paid12_active"])==48000.]
        adverse = [r for r in b if float(r["paid12_active"])<48000. or float(r["gain12_active"])<48000.]
        full = [r for r in b if "refusal" not in r and int(r["active"])==int(r["full"])]
        covered = [r for r in full if float(r["active_gain"])>=float(r["paid"])]
        early = min(adverse,key=lambda r:(r["trigger"],r["start"]))
        worst = min(b,key=lambda r:float(r["gain12_active"]))
        keep = select(completed,strategy=st,cost=cost,policy="retain")
        assert len(a)==len(keep)==len({r["start"] for r in a})==115
        assert sum(bool(r["month16"]) for r in keep)==111
        fields = ("start","trigger","trigger_value","paid12_active","gain12_active")
        counts.append(dict(**options,attempted=len(a),blocked=sum("refusal" in r for r in a),
                           fresh_12_hit=sum(float(r["month12"])>=88000 for r in keep),
                           fresh_16_hit=sum(float(r["month16"] or 0)>=104000 for r in keep),
                           crossed=sum(bool(r["trigger"]) for r in a),any_bill=sum(int(r["active"])>0 for r in a),
                           twelve_bills=len(b),crossing_dates=len({r["trigger"] for r in b}),
                           full_first_year=len(qualified),earned_48k=sum(float(r["gain12_active"])>=48000 for r in b),
                           both_first_year=len(b)-len(adverse),paid_all_eligible_from_12=len(full),
                           paid_all_and_earned_outlay=len(covered),
                           qualifying_starts="+".join(r["start"] for r in covered),
                           qualifying_crossings="+".join(sorted({r["trigger"] for r in covered})),
                           **{"earliest_adverse_"+k:early[k] for k in fields},**{"worst_"+k:worst[k] for k in fields}))
    write(HOME/"Timing.csv",counts)
    months = select(read("Months"),strategy="drift",cost="standard",scenario="normal",start="2016-01")
    ref = {k:select(months,policy=k) for k in ("retain","lock_keep","lock","soft","float","eight")}
    assert all(len(rows)==126 for rows in ref.values())
    data = []
    for i,r in enumerate(ref["lock"]):
        assert all(other[i]["month"]==r["month"] for other in ref.values())
        money = lambda value: format(float(value),".2f")
        data.append(dict(month=r["month"],opening=money(r["opening"]),fees=money(r["fees"]),
                         after_cost_gain=money(r["gain"]),due="4000.00" if int(r["active"]) else "",
                         pay_date=r["bill_date"],requested=money(r["request"]),paid=money(r["paid"]),
                         missed=money(r["bill_short"]),ending=money(r["closing"]),
                         protected_in_ending=money(r["protected"]),free_cash=money(r["free"]),
                         cumulative_paid=money(r["total_paid"]),cumulative_realized=money(r["realized"]),
                         open_gain=money(r["open_gain"]),exit_reserve=money(r["exit_fee"]),
                         drawdown_to_date_pct=format(100*float(r["drawdown"]),".2f"),
                         **{mode+"_ending":money(rows[i]["closing"]) for mode,rows in ref.items() if mode!="lock"},
                         **{mode+"_paid":money(ref[mode][i]["paid"]) for mode in ("soft","float","eight")}))
    write(HOME/"Statement.csv",data)
    return ref


def graphic(ref):
    active = {k:rows[56:] for k,rows in ref.items()}
    lock = active["lock"]
    assert len(lock)==70 and lock[33]["month"]=="2023-06"
    assert not any(float(r["paid"]) for r in lock[33:])
    ink,gray,line,teal,blue,rust,gold = "#132D35","#48606B","#D9E3E4","#087361","#30569B","#A33F29","#AD6410"
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="830" viewBox="0 0 1180 830" role="img" aria-labelledby="title desc">',
           '<title id="title">Five annual stock leaders after the first $160,000 month end</title>',
           '<desc id="desc">The cash lock left $80,000 intact, but paid just 22 full and 11 partial bills. From June 2023 onward all 37 remaining bills were missed. The threshold without a lock allowed losses below $80,000.</desc>',
           '<rect width="1180" height="830" fill="#FAFCFB"/>',
           '<g font-family="Arial, sans-serif">']
    def text(x,y,s,size=16,fill=ink,bold=400,anchor="start"):
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}" fill="{fill}">{escape(s)}</text>')
    def rule(x,y,x2,y2,c=line,width=1,dash="none"):
        out.append(f'<line x1="{x:.2f}" x2="{x2:.2f}" y1="{y:.2f}" y2="{y2:.2f}" stroke="{c}" stroke-width="{width}" stroke-dasharray="{dash}"/>')
    def tile(x,y,w,h,color,title=""):
        out.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{color}">'+
                   (f'<title>{escape(title)}</title>' if title else '')+'</rect>')
    x = lambda i:105+i*12.8
    y = lambda amount:406-0.00152*(amount-60000)
    text(44,38,"PIP    /    FIVE ANNUAL LEADERS      •      JAN 2016 – JUN 2026",15,teal,700)
    text(44,86,"The cash reserve lasted. The payments stopped.",38,ink,700)
    text(44,120,"$40,000 grew to $168,920 by August 2020. Both paths began requesting $4,000 the following month.",19,gray)
    text(44,163,"Remaining account value after costs and spending",21,ink,700)
    tile(x(33),175,x(70)-x(33),236,"#F0F4F3")
    for n in (80,120,160,200):
        rule(x(0),y(n*1000),x(70),y(n*1000),gray if n==80 else line,1,"6 4" if n==80 else "none")
        text(x(0)-10,y(n*1000)+5,f"${n}k",15,gray,400,"end")
    for k,c,who in (("soft",blue,"Payout cap"),("lock",teal,"Cash lock")):
        rr = active[k]
        marks = [float(rr[0]["opening"])]+[float(r["closing"]) for r in rr]
        assert min(marks)>=60000. and max(marks)<212000.
        points = " ".join(f"{x(i):.2f},{y(v):.2f}" for i,v in enumerate(marks))
        out.append(f'<polyline points="{points}" stroke="{c}" stroke-width="3.5" fill="none" stroke-linejoin="round"/>')
        text(x(70)+13,y(marks[-1])-4,who,17,c,700)
        text(x(70)+13,y(marks[-1])+19,f"${marks[-1]:,.0f}",17,c)
    for i,r in enumerate(lock):
        tip = r["month"]+"   •   Lock $"+format(float(r["closing"]),",.2f")+"   •   Cap $"+format(float(active["soft"][i]["closing"]),",.2f")
        tile(x(i),175,12.8,236,"transparent",tip)
    text(44,451,"Each square is a $4,000 bill",21,ink,700)
    for i,(label,c) in enumerate((("Full",teal),("Partial",gold),("Unpaid",rust))):
        tile(700+i*103,437,13,13,c)
        text(720+i*103,450,label,15,gray)
    for i,k in enumerate(("lock","soft")):
        top=472+i*33
        text(91,top+15,"Lock" if not i else "Cap",16,ink,700,"end")
        for j,r in enumerate(active[k]):
            paid=float(r["paid"])
            tile(x(j)+.8,top,11.2,19,teal if paid==4000 else gold if paid else rust,
                 f'{r["month"]}    ${paid:,.2f} paid    ${4000-paid:,.2f} unpaid')
        text(x(70)+13,top+15,"22 full" if not i else "38 full",16,ink,700)
    text(44,575,"Monthly gain after costs with $80,000 in cash",21,ink,700)
    yy=lambda v:690-v*.0065
    for v in (-8000,0,4000,12000):
        rule(x(0),yy(v),x(70),yy(v),gray if v in (0,4000) else line,1,"5 4" if v==4000 else "none")
        text(95,yy(v)+5,("−" if v<0 else "")+"$"+str(abs(v)//1000)+("k" if v else ""),15,gray,400,"end")
    for i,r in enumerate(lock):
        v=float(r["gain"])
        tile(x(i)+1,min(yy(v),yy(0)),10.8,abs(v)*.0065,teal if v>=4000 else rust if v<0 else "#799BA2",
             r["month"]+"    Net gain "+format(v,",.2f")+" USD")
    text(x(70)+13,yy(4000)+4,"$4,000",16,teal,700)
    text(x(36),630,"No payments from June 2023 onward",17,rust,700)
    text(x(36),654,"37 consecutive bills went unpaid.",16,gray)
    for i,month in ((0,"Sep 2020"),(12,"Sep 2021"),(24,"Sep 2022"),(36,"Sep 2023"),(48,"Sep 2024"),(60,"Sep 2025"),(70,"Jun 2026")):
        text(x(i),771,month,15,gray,400,"middle")
    text(44,810,"Illustrative historical results. Adjusted fractional holdings and modeled costs. Tax, currency conversion and execution remain unknown.",15,gray)
    out.extend(("</g>","</svg>"))
    payload="\n".join(out)+"\n"
    root=fromstring(payload)
    assert len(root.findall(".//{*}rect/{*}title"))==280
    write(HOME/"Bills.svg",payload)


if __name__=="__main__":
    assert sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and __debug__
    graphic(calculate())
