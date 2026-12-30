"""Turn the matched ledger into a single read-only chart."""
import sys,html
from pathlib import Path
from xml.etree import ElementTree
from decimal import Decimal,ROUND_HALF_UP
sys.path.insert(0,str(Path(__file__).resolve().parent))
from reportdata import calculate
from replay import emit
BG='#0c141f';EDGE='#2a394a';PANEL='#121f2d';MUTED='#adc0d1';WHITE='#f1f6fb'
TEAL='#72e9c0';PERI='#a4bbff';GOLD='#ffc88b'
def usd(x):
    return '$'+format((Decimal(x)/10**6).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP),',.2f')
def draw():
    a,_=calculate()
    g=[r for r in a if r['case']=='later/20/liquid']
    pay=[r for r in a if r['case']=='later/20/pay']
    assert len(g)==len(pay)==35 and g[11]['month']=='2024-12'
    q=g[11];z=pay[-1];paid=sum(r['paid']for r in pay)
    out=['<svg xmlns="http://www.w3.org/2000/svg" width="1216" height="858" viewBox="0 0 1216 858" role="img" aria-labelledby="title desc">',
         '<title id="title">Pip · How one strong month changed the picture</title>',
         '<desc id="desc">In December 2024 the simulation recognized '+usd(q['realized'])+' of profit. '+usd(q['opening_unrealized'])+' was already in the value of open positions. Reinvesting ended November 2026 at '+usd(g[-1]['end_cash'])+'. Separate simulation payments totaled '+usd(paid)+' and left '+usd(z['end_cash'])+'.</desc>',
         '<g font-family="Segoe UI, Arial, sans-serif">']
    def box(x,y,w,h,fill,r=0):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" rx="{r}"/>')
    def t(x,y,s,size=15,c=MUTED,wt=400,anchor='start'):
        out.append(f'<text x="{x}" y="{y}" fill="{c}" font-size="{size}" font-weight="{wt}" text-anchor="{anchor}">{html.escape(s)}</text>')
    def line(x,y,X,Y,c=EDGE,w=1,dash='none'):
        out.append(f'<line x1="{x}" y1="{y}" x2="{X}" y2="{Y}" stroke="{c}" stroke-width="{w}" stroke-dasharray="{dash}"/>')
    box(0,0,1216,858,BG)
    t(44,43,'PIP    /    RESEARCH     •     WEEKLY MOMENTUM',14,TEAL,700)
    t(1170,43,'SIMULATION     /     JAN 2024 – NOV 2026',14,MUTED,600,'end')
    t(44,94,'How one strong month changed the picture',37,WHITE,700)
    t(44,127,'Two separate $40,000 starts. Both use the same weekly choices and an assumed 0.20% cost each way.',18)
    box(40,157,710,370,PANEL,16)
    t(64,196,'Keep the gains invested',22,WHITE,650)
    t(64,224,'End-of-month balances, including cash',15)
    X=lambda k:137+k*16.6
    Y=lambda val:451-(val/1000000-36000)/16000*183
    for n in [36000,40000,44000,48000,52000]:
        y=Y(n*1000000)
        t(118,y+5,'$'+str(n//1000)+'k',14,MUTED,500,'end')
        line(X(0),y,X(35),y,MUTED if n==40000 else EDGE,1,'4 4'if n==40000 else 'none')
    labels=['Jan ’24','Dec ’24','Dec ’25','Nov ’26']
    for k,name in zip((1,12,24,35),labels):
        line(X(k),452,X(k),460)
        t(X(k),481,name,14,MUTED,400,'middle')
    line(X(12),261,X(12),451,EDGE,1,'3 4')
    for field,c,dash in [('end_value',PERI,'none'),('end_settled',TEAL,'7 4')]:
        v=[40000000000]+[r[field]for r in g]
        pts=' '.join(f'{X(k):.2f},{Y(n):.2f}'for k,n in enumerate(v))
        out.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="3" stroke-linejoin="round" stroke-dasharray="{dash}"/>')
    for k in (12,35):
        out.append(f'<circle cx="{X(k)}" cy="{Y(g[k-1]["end_settled"])}" r="5" fill="{TEAL}" stroke="{PANEL}" stroke-width="2"/>')
    t(X(12)-14,Y(g[11]['end_settled'])-12,usd(g[11]['end_settled']),15,WHITE,650,'end')
    t(X(35),Y(g[-1]['end_settled'])+24,usd(g[-1]['end_settled']),15,WHITE,650,'end')
    line(76,506,104,506,PERI,3)
    t(114,511,'Including open gains or losses',14)
    line(388,506,416,506,TEAL,3,'7 4')
    t(426,511,'Open purchases at cost',14)
    box(767,157,407,370,PANEL,16)
    t(791,196,'Inside December 2024',22,WHITE,650)
    t(791,224,'Reinvested account',15)
    t(791,264,'Profit on sales that closed in December',16)
    t(791,309,usd(q['realized']),39,WHITE,700)
    t(791,347,'Already reflected in November’s value',16)
    t(791,383,'− '+usd(q['opening_unrealized']),29,GOLD,650)
    line(791,408,1150,408)
    t(791,445,'Increase in total value in December',16)
    t(791,492,'+ '+usd(q['change_in_value']),34,TEAL,700)
    box(40,544,1134,247,PANEL,16)
    t(64,584,'Take up to $4,000 each month',22,WHITE,650)
    t(64,613,'Only cash supported by closed gains could leave. Later losses still reduced principal.',16)
    for j,r in enumerate(pay):
        x=65+j*18
        v=r['paid']/4000000000
        box(x,640,14,72,EDGE,3)
        if v:box(x,712-v*72,14,v*72,TEAL if v==1 else GOLD,3)
    for k,name in zip((0,11,23,34),labels):
        t(72+k*18,738,name,14,MUTED,400,'middle')
    t(64,769,f'{sum(r["paid"]==4000000000 for r in pay)} full payments',15,TEAL,650)
    t(227,769,f'{sum(0<r["paid"]<4000000000 for r in pay)} partial payments',15,GOLD,650)
    t(410,769,f'{sum(r["paid"]==0 for r in pay)} months with no payment',15,MUTED,600)
    line(744,640,744,768)
    t(777,652,'Total paid out',16)
    t(1144,652,usd(paid),22,WHITE,650,'end')
    t(777,700,'Left in the account',16)
    t(1144,700,usd(z['end_cash']),22,WHITE,650,'end')
    line(777,720,1144,720)
    t(777,758,'Combined profit',16)
    t(1144,758,usd(z['end_cash']+paid-40000000000),24,TEAL,650,'end')
    t(43,828,'PIP-222   /   Historical USDT spot prices · Simulated proceeds before taxes or withdrawal fees · No real orders',15)
    out.append('</g></svg>')
    b=('\n'.join(out)+'\n').encode('utf8')
    ElementTree.fromstring(b)
    return b
if __name__=='__main__':
    assert sys.argv[1]in ['save','check']
    print('December.svg',emit('December.svg',draw(),sys.argv[1]=='save'))
