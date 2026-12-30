"""Draw only verified aggregate statistics. Render the SVG at native resolution."""
from html import escape
from pathlib import Path
import json
folder=Path(__file__).resolve().parent
spending=json.loads((folder/'Spending.json').read_bytes())
data=spending['180/120/all/value/base']
n,full,keep,unharmed=[data[k] for k in ['n','full','retained','unimpaired']]
assert n==38 and full==24 and keep==16 and unharmed==5
ink='#122C3E'
grey='#405D71'
teal='#086D61'
blue='#417A99'
amber='#CF7D21'
light='#BFCED6'
pale='#E5EDEE'
svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 648" width="1280" height="648" role="img" aria-labelledby="title desc">',
     '<title id="title">What happened to the savings?</title>',
     '<desc id="desc">Of 38 starts, 14 missed a payment. Eight paid all 120 and drew down savings. Eleven paid all and recovered after a dip. Five paid all and stayed above the saved balance every month-end.</desc>',
     '<rect width="1280" height="648" fill="#FAFBF8"/>']
def text(x,y,s,size=18,weight=400,color=ink,anchor='start'):
    svg.append(f'<text x="{x}" y="{y}" fill="{color}" font-family="Arial, sans-serif" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(s))}</text>')
def rect(x,y,w,h,c,r=0):
    svg.append(f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="{h}" rx="{r}" fill="{c}"/>')
text(46,44,'US COMPANIES     /     HIGH PROFITABILITY AND HIGH BOOK-TO-MARKET',16,700,teal)
text(46,94,'Only 5 of 38 starts kept savings intact throughout',39,700)
text(46,130,'Each account invested $40,000 for 15 years, then tried to pay $4,000 a month for 10 years.',23,400,grey)
legend=[(unharmed,teal,'Kept savings','at every month-end'),(keep-unharmed,blue,'Recovered by the end','after a dip below savings'),
        (full-keep,amber,'Used up some savings','to cover every payment'),(n-full,light,'Missed at least','one payment')]
position=0
for i,(amount,c,line1,line2) in enumerate(legend):
    for _ in range(amount):
        rect(46+position*31.4,163,26.5,44,c,3)
        position+=1
    x=46+300*i
    rect(x,236,16,16,c,2)
    text(x+25,255,f'{amount}',31,700)
    text(x,286,line1,20,700)
    text(x,312,line2,19,400,grey)
rect(46,341,1188,1,'#C6D1D3')
text(46,381,'How much could each account have paid?',27,700)
text(46,413,'Median monthly ceiling with hindsight, subject to keeping $40,000 after each payment and at each month-end.',19,400,grey)
scale=.1
x0=430
for y,label,k,c in [(460,'Allowed to spend savings','spend_capacity',amber),(511,'Required to restore savings','capacity',teal)]:
    x=x0+scale*data[k]
    text(46,y+6,label,21,600)
    rect(x0,y-13,680,25,pale,2)
    rect(x0,y-13,x-x0,25,c,2)
    text(1140,y+7,'$'+format(data[k],',.0f'),22,700,ink)
x=x0+scale*4000
rect(x-1,437,2.5,97,ink)
text(x,555,'$4,000 target',17,700,ink,'middle')
rect(46,574,1188,1,'#C6D1D3')
text(46,603,'January starts from 1964 to 2001 overlap. Markers are grouped by result. Savings are measured just before withdrawals.',17,400,grey)
text(46,629,'Source  ·  Kenneth R. French research portfolios. Assumed base costs, before taxes and exchange costs. No actual payments.',17,400,grey)
svg.append('</svg>')
(folder/'Savings.svg').write_text('\n'.join(svg),encoding='utf8')
