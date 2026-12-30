"""An accessible chart of the six existing settlement curves. No market observations or new rules."""
from pathlib import Path
from itertools import accumulate
from xml.etree import ElementTree as ET
from html import escape
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from local import HERE,read,sha,check,ts

PROOF='2c47b01df465b4a07ba00f9877d59919059ba9e21db4ab5a3fb4fd3ccd147c42'

def draw():
    files=json.loads(read(HERE/'Receipt.json',PROOF))['records']
    cal=json.loads(read(HERE/'Calendar.json',files['Calendar.json']))
    book=json.loads(read(HERE/'Results.json',files['Results.json']))
    times=[e[3] for e in cal['events']]
    a,b=ts('2026-08'),ts('2026-12')
    x=lambda h:108+816*(h-a)/(b-a)
    parts=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 790" role="img" aria-labelledby="title desc">',
           '<title id="title">Cumulative gains and losses after each sale</title>',
           '<desc id="desc">Standard charges left both sizes below cash after 83 sales. The scaled case peaked above $1,280 in September and ended $225.76 below cash.</desc>',
           '<rect width="1160" height="790" fill="#fff"/>',
           '<g font-family="Segoe UI,Arial,sans-serif" font-variant-numeric="tabular-nums">']
    def text(x,y,s,n=15,c='#26394e',weight=400,anchor='start'):
        parts.append(f'<text x="{x:.2f}" y="{y:.2f}" fill="{c}" font-weight="{weight}" font-size="{n}" text-anchor="{anchor}">{escape(s)}</text>')
    def line(x0,y0,x1,y1,c='#e0e6ec',w=1,dash=''):
        parts.append(f'<path d="M{x0:.2f} {y0:.2f}L{x1:.2f} {y1:.2f}" stroke="{c}" stroke-width="{w}" {dash}/>')
    text(32,42,'Each sale changes the account’s settled balance',29,'#162c43',700)
    text(32,74,'Cumulative gain or loss in US dollars  •  83 completed sales on the same four-month calendar  •  UTC, 2026',17)
    series={'standard':('#086657',3.4,''),'lower':('#3757bf',2.3,'stroke-dasharray="7 4"'),
            'higher':('#b54c1c',2.3,'stroke-dasharray="3 3"')}
    for i,(label,(color,weight,dash)) in enumerate(series.items()):
        left=32+i*205
        line(left,106,left+36,106,color,weight,dash)
        text(left+46,111,label.title()+' costs',16,color,600)
    text(1090,111,'Zero line = idle cash',15,'#4c5a67',500,'end')
    for case,top,bottom,mx,mn,n,heading in [
        ('small',183,383,400_000,-1_600_000,5,'$8 starting balance   /   62¢ purchases'),
        ('scaled',485,685,2_000_000_000,-2_000_000_000,4,'$40,000 illustration   /   $3,100 purchases')]:
        y=lambda v:top+(bottom-top)*(mx-v)/(mx-mn)
        text(32,top-26,heading,20,'#162c43',650)
        text(963,top-26,'Final change',14,'#526679',600)
        for m,label in [(8,'August'),(9,'September'),(10,'October'),(11,'November'),(12,None)]:
            left=x(ts(f'2026-{m:02}'))
            line(left,top,left,bottom)
            if label:
                right=x(ts(f'2026-{m+1:02}'))
                text((left+right)/2,bottom+25,label,15,'#435467',400,'middle')
        for j in range(n+1):
            v=mn+(mx-mn)*j//n
            line(108,y(v),924,y(v),'#8398a8' if not v else '#e0e6ec',1.5 if not v else 1)
            amount=f'{abs(v)/1e6:,.2f}' if case=='small' else f'{abs(v)/1e6:,.0f}'
            text(95,y(v)+5,('−' if v<0 else '')+amount,14,'#435467',400,'end')
        labels=[]
        for rate,(color,w,dash) in series.items():
            rec=book[case+'|'+rate]
            check(rec['account']['budget_end'] is not None)
            path=[f'M108 {y(0):.2f}']
            for t,v in zip(times,accumulate(rec['changes']),strict=True):
                check(top<=y(v)<=bottom)
                path.append(f'H{x(t):.2f}V{y(v):.2f}')
            check(v==rec['account']['net'])
            path.append('H924')
            parts.append(f'<path d="{" ".join(path)}" stroke="{color}" stroke-width="{w}" fill="none" stroke-linejoin="round" {dash}/>')
            parts.append(f'<circle cx="924" cy="{y(v):.2f}" r="4" fill="{color}"/>')
            amount=f'{abs(v)/1e6:.6f}' if case=='small' else f'{abs(v)/1e6:,.2f}'
            text(963,y(v)+5,('−' if v<0 else '+')+'$'+amount,16,color,650)
            labels.append(y(v))
        check(min(sorted(labels)[i+1]-sorted(labels)[i] for i in range(2))>20)
    text(32,749,'Historical price illustration only. Each line shows settled sales, with no withdrawal or mark on an open holding.',15)
    text(32,772,'Larger orders use hypothetical limits. Neither ticket has executable order-book evidence.',15)
    parts.append('</g></svg>')
    output=('\n'.join(parts)+'\n').encode()
    ET.fromstring(output)
    return output

if __name__=='__main__':
    svg=draw()
    out=HERE/'Settlements.svg'
    if not out.exists():
        with out.open('xb') as f:
            f.write(svg)
    check(read(out)==svg)
    print(sha(svg))
