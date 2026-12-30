"""Make a local, self-contained vector chart of the prespecified primary result."""
import csv, io, hashlib, math
from pathlib import Path
from xml.sax.saxutils import escape
from xml.etree.ElementTree import fromstring

root=Path(__file__).resolve().parent
raw=(root/'Months.csv').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='33c40b98d5866ef083842b33ed0b0b188d82dd6d8f6bb1737139a16b5d3e6ddc'
records=[r for r in csv.DictReader(io.StringIO(raw.decode())) if
         (r['strategy'],r['start'],r['cost'])==('fixed_ai','2016-01','standard')]
paths={k:[r for r in records if r['mode']==k] for k in ['retain','delayed','immediate']}
active=[r for r in paths['delayed'] if int(r['eligible'])]
assert all(len(path)==126 for path in paths.values()) and len(active)==30
assert all(float(r['paid'])==4000 for r in active)
gains=[float(r['gain']) for r in active]
assert sum(g>=4000 for g in gains)==13 and sum(g<0 for g in gains)==9
assert round(math.fsum(gains),2)==103308.81
navy,teal,rust,dark,gray,line='#26498A','#007970','#B44E2C','#142636','#536777','#DCE3E7'
out=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1140 854" width="1140" height="854" role="img" aria-labelledby="title description">',
     '<title id="title">Comparing three withdrawal schedules from a $40,000 start</title>',
     '<desc id="description">The delayed strategy reached $160,000 after eight years. It then paid $4,000 for thirty months. Thirteen of those months earned at least $4,000, eight earned less and nine lost money.</desc>',
     '<rect width="1140" height="854" fill="#FCFDFC"/>',
     '<g font-family="Arial, sans-serif" fill="#142636">']

def label(x,y,s,size=16,color=dark,bold=400,anchor='start'):
    out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{color}" font-weight="{bold}" text-anchor="{anchor}">{escape(s)}</text>')

def rule(x1,y1,x2,y2,color=line,width=1,dash=''):
    out.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="{width}" stroke-dasharray="{dash or "none"}"/>')

label(46,38,'PIP   /   SIMULATED WITHDRAWALS                                       JAN 2016 – JUN 2026',15,teal,700)
label(45,88,'Eight years of growth before the first $4,000 payment',36,dark,700)
label(47,124,'$40,000 start  •  80% SPY, 10% NVIDIA, 10% Alphabet Class A  •  Monthly targets, standard costs',19,gray)
label(46,178,'Remaining balance after payments',23,dark,700)
label(46,204,'Each line starts with its own $40,000. The shaded period begins after the $160,000 trigger.',16,gray)
x=lambda t:116+800*t/126
y=lambda v:448-220*v/320000
out.append(f'<rect x="{x(96)}" y="220" width="{x(126)-x(96)}" height="228" fill="#EAF5F2"/>')
for n in range(0,321,80):
    rule(x(0),y(n*1000),x(126),y(n*1000),gray if n==160 else line,1,'4 4' if n==160 else '')
    label(100,y(n*1000)+5,f'$%dk'%n if n else '$0',15,gray,400,'end')
for i in range(0,121,24):
    label(x(i),473,str(2016+i//12),15,gray,400,'middle')
rule(x(96),220,x(96),448,teal,1.5,'3 4')
label(x(96)-12,246,'First draw',16,teal,700,'end')
label(x(96)-12,266,'Jan 2024',15,teal,400,'end')
for key,color,name in [('retain',navy,'Keep invested'),('immediate',rust,'Draw immediately'),('delayed',teal,'Wait for $160k')]:
    path=paths[key]
    series=[40000]+[float(r['closing']) for r in path]
    pts=' '.join(f'{x(i):.2f},{y(v):.2f}' for i,v in enumerate(series))
    out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><title>{name}</title></polyline>')
    stop=y(series[-1])
    out.append(f'<circle cx="{x(126)}" cy="{stop}" r="4" fill="{color}"/>')
    label(935,stop-4,name,16,color,700)
    label(935,stop+20,f'${series[-1]:,.0f}',20,color,700)
rule(46,499,1094,499)
label(46,537,'Thirty payments, thirteen months that earned enough',24,dark,700)
label(46,566,'Monthly gains after costs totaled $103,309. The account paid out $120,000, using $16,691 of earlier gains.',17,gray)
xbar=lambda i:116+800*i/30
ybar=lambda v:702-v*.006
for n in (-10000,0,10000):
    rule(116,ybar(n),916,ybar(n),line if n else gray)
    label(100,ybar(n)+5,('−' if n<0 else '')+('$10k' if n else '$0'),15,gray,400,'end')
for i,g in enumerate(gains):
    center=xbar(i+.5)
    color=rust if g<0 else teal if g>=4000 else '#7799AF'
    text=active[i]['month']+'  •  '+format(g,',.2f')+' USD after costs'
    out.append(f'<rect x="{center-10:.2f}" y="{min(ybar(0),ybar(g)):.2f}" width="20" height="{abs(g)*.006:.2f}" fill="{color}"><title>{text}</title></rect>')
for i,labeltext in enumerate(('Jan 2024','Jul 2024','Jan 2025','Jul 2025','Jan 2026')):
    label(xbar(6*i+.5),789,labeltext,15,gray,400,'middle')
rule(116,ybar(4000),916,ybar(4000),dark,1.8,'5 4')
label(935,ybar(4000)-3,'$4,000',20,dark,700)
label(935,ybar(4000)+18,'monthly draw',16,gray)
label(46,831,'Illustrative historical model. Adjusted fractional holdings, estimated exit costs, no tax or FX. No guarantee of future income.',15,gray)
out.extend(['</g>','</svg>'])
svg=('\n'.join(out)+'\n').encode()
assert len(fromstring(svg).findall('.//{*}polyline'))==3
assert len(fromstring(svg).findall('.//{*}rect/{*}title'))==30
target=root/'Payouts.svg'
if not target.exists():
    target.write_bytes(svg)
assert target.read_bytes()==svg
print(hashlib.sha256(svg).hexdigest())
