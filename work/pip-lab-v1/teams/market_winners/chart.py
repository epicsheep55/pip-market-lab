"""Create a chart solely from the verified aggregate spending statistics."""
from html import escape
import json
from pathlib import Path

root=Path(__file__).resolve().parent
report=json.loads((root/'Summary.json').read_bytes())
stats=report['cases']['VW/base/top']['spend_126']
ink='#162D3A'
muted='#476274'
teal='#006E66'
amber='#DA9040'
grey='#D0DCE1'
svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 548" width="1200" height="548" role="img" aria-labelledby="t d">',
     '<title id="t">Can the prior winners pay $4,000 for five years?</title>',
     '<desc id="d">Of accounts wholly within 2000 through October 2026, none of 137 made all 60 payments. Across full history 566 of 1013 made all payments and 233 kept the starting savings balance.</desc>',
     '<rect width="1200" height="548" fill="#F8FAFA"/>']
def text(x,y,s,size=17,weight=400,color=ink,anchor='start'):
    svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-family="Arial, sans-serif" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(s))}</text>')
def box(x,y,w,h,color):
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')
text(37,47,'Could prior stock winners pay $4,000 a month for five years?',31,700)
text(38,79,'Each account reinvested $40,000 for 10½ years before trying to make 60 payments. The result depended on the dates.',18,400,muted)
for x,name,color in [(38,'Paid all 60 and kept savings',teal),(387,'Paid all 60 and used savings',amber),(755,'Missed one or more payments',grey)]:
    box(x,107,17,17,color)
    text(x+27,122,name,17,600)
box(38,145,1124,1,'#C1D0D4')
text(38,174,'Entire period',16,700,muted)
text(220,174,'Share of starts',16,700,muted)
for x,name in [(873,'Paid all'),(1020,'Also kept'),(1159,'Median paid')]:
    text(x,174,name,16,700,muted,'end')
for index,(caption,case) in enumerate([('1927–1949','1927-1949'),('1950–1974','1950-1974'),
                            ('1975–1999','1975-1999'),('2000–Oct 2026','2000-2026'),('All dates',None)]):
    values=stats['groups'][case] if case else stats
    y=211+48*index+(17 if case is None else 0)
    label_color=teal if case is None else ink
    if case is None:
        box(38,y-36,1124,1,'#C1D0D4')
    n,full,kept=values['n'],values['all_paid'],values['all_keep']
    text(38,y+5,caption,18,700,label_color)
    x=220
    for amount,color in [(kept,teal),(full-kept,amber),(n-full,grey)]:
        w=520*amount/n
        box(x,y-15,w,25,color)
        x+=w
    for x,val in [(873,f'{full} / {n:,}'),(1020,kept),(1159,f"{values['median_paid']} / 60")]:
        text(x,y+5,val,18,700,label_color,'end')
box(38,451,1124,1,'#C1D0D4')
text(38,479,'Kept savings means ending with at least the balance held just before payments began. All dates include periods across eras.',16,400,muted)
text(38,504,'Adjacent starts share 185 months. Each payment required $44,000 beforehand. Later investment losses could reduce principal.',16,400,muted)
text(38,529,'Source  ·  Kenneth R. French, US momentum portfolios. Highest value-weighted group. Base cost assumptions, before tax.',15,400,muted)
svg.append('</svg>')
(root/'Payments.svg').write_text('\n'.join(svg),encoding='utf8')
