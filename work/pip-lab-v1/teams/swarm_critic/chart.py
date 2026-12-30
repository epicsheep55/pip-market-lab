"""Static SVG from verified analytical cells. Local files only."""
import pathlib,sys,csv,io,xml.etree.ElementTree as etree
from html import escape
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from study import digest,HERE,save,check
b=(HERE/'Exact.csv').read_bytes()
check(digest(b)=='b2ebc410059c2b76e6307f13348da9821c55cf6e4403e490c47ee1ee4100f96d','primary')
r=[row for row in csv.DictReader(io.StringIO(b.decode()))if row['planted']=='0'and row['cost']=='40']
check(len(r)==5,'coverage')
s=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 508" width="860" height="508" role="img" aria-labelledby="title desc">',
   '<title id="title">When the best chart is just luck</title>',
   '<desc id="desc">Synthetic test of one to ten thousand distinct assets with no edge. The strongest past average rises from minus 40 to 36.11 basis points. The forward mean stays at minus 40 basis points.</desc>',
   '<rect width="860" height="508" rx="18" fill="#0e171e"/>',
   '<g font-family="Segoe UI, Arial, sans-serif" font-variant-numeric="tabular-nums">']
fg='#eff6fb';muted='#b0c1ce';gold='#fed48b';blue='#8bd1ff'
def text(x,y,t,sz=16,c=fg,w=500,align='start'):
    s.append(f'<text x="{x}" y="{y}" fill="{c}" font-size="{sz}" font-weight="{w}" text-anchor="{align}">{escape(t)}</text>')
def line(x,x2,y,color='#2c3f4c',width=1):
    s.append(f'<path d="M{x} {y} H{x2}" fill="none" stroke="{color}" stroke-width="{width}"/>')
text(29,34,'PIP    /    SYNTHETIC CHECK',13,gold,700)
text(831,34,'No predictive signal',15,muted,500,'end')
text(29,75,'When the best chart is just luck',30,fg,700)
text(30,103,'Expected net per observation in basis points, with the same 40 bp charge each time.',17,muted)
line(32,59,134,gold,4);text(68,140,'Best past 100 observations',16,gold,600)
line(335,362,134,blue,4);text(371,140,'Same asset, next 100 observations',16,blue,600)
def y(x):return round(287-x*2.42,3)
def x(i):return 130+162*i
for t in (-40,-20,0,20,40):
    line(90,809,y(t),'#59778a'if not t else '#2c3f4c',1.5 if not t else 1)
    text(69,y(t)+5,('+'if t>0 else '')+str(t).replace('-','−'),14,muted,500,'end')
a=[(x(i),y(float(v['apparent_mean'])))for i,v in enumerate(r)]
d=' '.join(str(k)+','+str(v)for k,v in a)
s.extend([f'<polygon points="{d} {x(4)},{y(-40)}" fill="{gold}" opacity=".055"/>',
           f'<polyline points="{d}" stroke="{gold}" stroke-width="3" stroke-linejoin="round" fill="none"/>'])
line(x(0),x(4),y(-40),blue,3)
for i,q in enumerate(r):
    check(abs(float(q['honest_mean'])+40)<1e-9,'holdout')
    v=float(q['apparent_mean'])
    s.append(f'<circle cx="{x(i)}" cy="{y(v)}" r="6" fill="{gold}"/>')
    s.append(f'<circle cx="{x(i)}" cy="{y(-40)}" r="{3 if i==0 else 5}" fill="{blue}"/>')
    text(x(i),y(v)-15,f'{v:+.2f}'.replace('-','−'),17,gold,700,'middle')
    text(x(i),424,f"{int(q['n']):,}",16,fg,600,'middle')
text(768,y(-40)-15,'−40.00',17,blue,700,'end')
text(453,451,'Distinct candidates searched',15,muted,500,'middle')
line(30,830,467)
text(30,491,'An identical listing adds no new history. These numbers describe invented data only.',15,muted)
s.append('</g></svg>')
raw=('\n'.join(s)+'\n').encode()
etree.fromstring(raw)
print(save('Chart.svg',raw))
