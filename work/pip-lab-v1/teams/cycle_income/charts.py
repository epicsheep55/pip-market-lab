"""Two local, offline SVGs derived from the recorded post-cost data."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HOME,read,sha,save,require,interpreter,GOAL
from compile_study import fetch
import json,calendar,math
from html import escape

PIN="731adf7cbf7bbc35389c10e83a883bea2bbe209b8ab7cf67045f03037ddc0c53"
BG="#091217";FG="#F0F8FB";MUTED="#ABC2CD";SURFACE="#112029";GRID="#29404A";BASE="#4A626E"
MINT="#71EFC0";BLUE="#A5C8FF";WARN="#FFD08D";RED="#FFACB3";LIGHT="#B6D2DA";SHADE="#173837"
W=1100
def text(x,y,s,size=17,fill=FG,weight=500,align="start",**extra):
    ext=" ".join(f'{k}="{v}"'for k,v in extra.items())
    return (f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{align}" {ext}>{escape(s)}</text>')
def rect(x,y,w,h,c,r=0,extra=""):
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{r}" fill="{c}" {extra}/>'
def line(x0,y0,x1,y1,color=GRID,width=1,extra=""):
    return f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{color}" stroke-width="{width}" {extra}/>'
def dot(x,y,c,r=3,extra=""):
    return f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{c}" {extra}/>'
def bill(m,cents=False):
    return ('−' if m<0 else '')+'$'+format(abs(m)/10**6,",.2f"if cents else",.0f")
def frame(h,title,hint,sub):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" aria-labelledby="title desc">',
      f'<title id="title">{escape(title)}</title><desc id="desc">{escape(hint)}</desc>',
      '<g font-family="Segoe UI,Arial,sans-serif" style="font-variant-numeric:tabular-nums">',
      rect(0,0,W,h,BG,18),text(35,37,"PIP   /   MARKET CYCLES",15,MINT,700),
      text(1066,37,"Historical simulation    ·    USD    ·    0.20% per side",15,MUTED,600,"end"),
      text(34,88,title,34,FG,700),text(35,122,sub,19,MUTED)]
def pack(lines):
    return ("\n".join(lines+["</g></svg>"])+"\n").encode('utf8')

def annual(mat):
    from portfolio import FRESH
    periods=list(FRESH)
    top="When could $40,000 earn $48,000 in a year?"
    hint=("No twelve-month start reached the target for the weekly strategy. A passive three-coin basket reached it in ten overlapping starts from March through December 2020. Later starts all fell short.")
    output=frame(874,top,hint,"72 fresh starts, one per month. Adjacent years of returns share 11 of their 12 months.")
    X=lambda i:102+13.3*i
    for case,color,y0,label,lo,hi,grid in [
        ("keep",MINT,148,"Weekly rotation", -10000,55000,[-5000,0,15000,30000,48000]),
        ("hold",BLUE,478,"Buy and hold BTC, ETH and BNB",-18000,185000,[0,48000,100000,150000])]:
        values=[mat[p,20,case]["net"]for p in periods]
        Y=lambda price:y0+256-(price-lo)*192/(hi-lo)
        ix=max(range(72),key=lambda i:values[i])
        wins=[i for i,v in enumerate(values)if v>=48000*10**6]
        output.extend([rect(26,y0,1048,312,SURFACE,16),text(46,y0+36,label,22,FG,700),
           text(1049,y0+36,f"{len(wins)} of 72 met the target",18,color,700,"end")])
        group=[f'<g id="series-{case}">']
        if wins:
            for i in wins:group.append(rect(X(i)-6.65,Y(hi),13.3,192,SHADE))
        for year in range(7):
            left=X(year*12)-6.65
            group.append(line(left,Y(hi),left,Y(lo),GRID))
            if year<6:
                center=X(year*12+5.5)
                group.append(text(center,y0+289,str(2020+year),16,MUTED,600,"middle"))
        for level in grid:
            y=Y(level)
            g=("$0"if level==0 else ("−"if level<0 else "")+"$"+str(abs(level)//1000)+"k")
            group.extend([line(X(0)-6.65,y,X(71)+6.65,y,WARN if level==48000 else BASE if not level else GRID,1.4 if not level or level==48000 else 1,
                   'stroke-dasharray="7 5"'if level==48000 else''),
                text(X(0)-13,y+4,g,13,WARN if level==48000 else MUTED,600,"end")])
        xy=[(X(i),Y(v/10**6)) for i,v in enumerate(values)]
        d=" ".join(f"{x:.2f},{y:.2f}"for x,y in xy)
        group.append(f'<polyline fill="none" points="{d}" stroke="{color}" stroke-width="2.75" stroke-linejoin="round"/>')
        for i,(x,y)in enumerate(xy):
            group.append(dot(x,y,WARN if i in wins else color,2.8 if i!=ix else 5,
                   f'data-i="{i}" data-period="{periods[i]}" data-net="{values[i]}"'))
        x,y=xy[ix]; end=x+165
        group.extend([line(x+6,y,end,y,color,1.35),
            text(end+10,y+5,f"Best year   {bill(values[ix])}",16,color,700)])
        tag="May 2020–April 2021"
        group.append(text(end+10,y+27,tag,14,MUTED))
        group.append('</g>')
        output.extend(group)
    output.extend([line(40,817,75,817,WARN,2,'stroke-dasharray="7 5"'),
        text(87,823,"$48,000 target",16,WARN,600),
        text(1053,823,"Each point is the net gain from that start month. Vertical scales differ.",16,MUTED,500,"end"),
        text(40,854,"Every qualifying passive window included December 2020 through February 2021. None included monthly withdrawals.",16,FG)])
    return pack(output)

def payments(months):
    heading="How often could a full $4,000 come out?"
    note="Two independent simulations over 83 months. The weekly rule paid five full months. Selling passive holdings for a withdrawal paid three. December 2026 is outside the study."
    output=frame(934,heading,note,"One $40,000 start per rule. Each cell shows that month’s simulated payout, rounded to the nearest dollar.")
    X=lambda i:121+67*i
    for key,y0,title in [("pay",146,"Weekly rotation with withdrawals"),("draw",512,"Selling part of the passive basket")]:
        series=months["full",20,key]
        total=sum(int(x["paid"])for x in series)
        hits=sum(int(x["paid"])==GOAL for x in series)
        output.extend([rect(26,y0,1048,350,SURFACE,16),text(46,y0+34,title,21,FG,700),
            text(1052,y0+34,f"{hits} full months    ·    {bill(total,True)} paid",17,MINT,700,"end")])
        output.append('<g id="payments-'+key+'">')
        for i in range(12):
            output.append(text(X(i)+31,y0+68,calendar.month_abbr[i+1],15,MUTED,600,"middle"))
        output.append(text(1049,y0+68,"Year total",14,MUTED,600,"end"))
        for year in range(7):
            y=y0+80+37*year
            output.append(text(47,y+22,str(2020+year),16,FG,700))
            yearly=0
            for i in range(12):
                j=year*12+i
                x=X(i)
                if j==83:
                    output.extend([rect(x,y,62,31,BG,5),text(x+31,y+20,"n/a",13,MUTED,500,"middle")])
                    continue
                entry=series[j]
                require(entry["month"]==f"{year+2020}-{i+1:02}","monthly order")
                amount=int(entry["paid"]);yearly+=amount
                background=MINT if amount==GOAL else "#2D4765"if amount>0 else "#1C313D"
                fg=BG if amount==GOAL else FG if amount else MUTED
                label=bill(amount)if amount else "·"
                output.extend([rect(x,y,62,31,background,5,f'data-i="{j}" data-paid="{amount}"'),
                     text(x+31,y+20,label,13 if amount else 17,fg,700 if amount else 500,"middle")])
            output.append(text(1049,y+22,bill(yearly),15,FG,700,"end"))
        output.append('</g>')
    for x,c,t in [(38,MINT,"Full $4,000"),(181,"#2D4765","Partial payment"),(358,"#1C313D","Zero")]:
        output.extend([rect(x,884,17,17,c,4),text(x+25,899,t,15,MUTED,600)])
    output.append(text(1055,899,"Withdrawals reduce future purchases. Principal can fall after a payment.",15,MUTED,500,"end"))
    return pack(output)

def main(create):
    _,mat,history=fetch()
    compiled=json.loads(read(HOME/"Compiled.json",PIN))
    for p,d in compiled["outputs"].items():read(HOME/p,d)
    records={"Annual.svg":annual(mat),"Payments.svg":payments(history)}
    spec={"python":sha(read(HOME/"charts.py")),"compiled":PIN,"outputs":{n:save(n,b,create)for n,b in records.items()}}
    print(save("Figures.json",spec,create))
if __name__=="__main__":
    interpreter()
    require(sys.argv[1]in("build","check"),"explicit action")
    main(sys.argv[1]=="build")
