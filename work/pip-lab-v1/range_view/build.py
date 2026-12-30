"""One local, self-contained review. No access to runtime or network."""
import base64
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

D=Path(__file__).resolve().parent
LAB=D.parent
ROOT=LAB.parents[1]
OUT=ROOT/'outputs/Pip-Day'
FONTDIR=LAB.parent/'pip-marks/dashboard/web'
FONT='8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e'
COPY='638bcd49dc65d44e9b7c427147ace7929dce7f1b51ea36c841c00c1fd500df21'
ATTR='manrope-LICENSE.txt'
FILE='Strategies.html'
WIN={'continuous':(2024*12+3,32),'first':(2024*12+3,16),'second':(2025*12+7,16)}
COSTS=('standard','existing','free','stress')
RULES=('recovery','continuation')
FIELDS='status closing net bought sold wins stops fees deposits principal sales without_best without_best_gross funding_gates closed_drawdown'.split()
def must(ok):
    if not ok: raise ValueError('source or display disagreement')
def digest(blob):return sha256(blob).hexdigest()
def get(f,h=None):
    must(f==f.resolve() and f.is_relative_to(ROOT) and f.is_file() and not f.is_symlink() and 0<f.stat().st_size<35000000)
    b=f.read_bytes()
    if h is not None:must(digest(b)==h and re.fullmatch('[0-9a-f]{64}',h))
    return b
def text(f):return get(D/f).decode('utf8')
def write(f,b):
    must(f==f.resolve() and not f.is_symlink() and f.parent.resolve()==f.parent and f.is_relative_to(ROOT))
    if not f.exists():
        with f.open('xb')as stream:stream.write(b)
    must(get(f)==b)
def numerics(o):
    if o is None or type(o)in(str,bool):return
    if type(o)is int:must(abs(o)<=2**53-1);return
    if type(o)in(list,dict):
        for z in (o.values()if type(o)is dict else o):numerics(z)
        return
    must(False)
def read(path,h):
    def unique(pairs):
        v=dict(pairs)
        must(len(v)==len(pairs))
        return v
    return json.loads(get(path,h),object_pairs_hook=unique)
def monthly(row,offset,n):
    sums=[0]*n
    bought=sold=0
    for t in row['trades']:
        bought+=1
        if t['exit']is None:
            must(t['net'] is None)
            continue
        sold+=1
        d=datetime.fromtimestamp(t['exit'],timezone.utc)
        i=d.year*12+d.month-1-offset
        must(0<=i<n and t['exit']>t['entry'] and type(t['net']) is int)
        sums[i]+=t['net']
    must((bought,sold)==(row['bought'],row['sold']))
    if row['status']!='resolved':
        must(row['status']=='unresolved' and row['net']is None and row['closing']is None and bought==sold+1)
        return None
    must(bought==sold and sum(sums)==row['net']==row['closing']-800000000000)
    must(row['sales']-row['principal']-row['fees']-row['deposits']==row['net'])
    return sums
def create(ledger,sensitivity):
    raw=read(LAB/'teams/solana_range/Results.json',ledger)
    checks=read(LAB/'settled_months/Comparison.json',sensitivity)
    must(checks['ledger']==ledger and checks['source']==raw['input'] and checks['method']==raw['seal'])
    must(raw['initial']==800000000000 and raw['scale']==100000000000)
    payload={k:raw[k]for k in ('initial','scale','inventory','checks')}
    payload.update(ledger=ledger,sensitivity=sensitivity,cases={})
    for name,(offset,n)in WIN.items():
        for cost in COSTS:
            base=name+'/'+cost
            supp=checks['cases'][base] if cost in ('standard','stress')else None
            cell=dict(monthly=supp,holds={})
            for rule in RULES:
                r=raw['accounts'][base+'/'+rule+'/all']
                series=monthly(r,offset,n)
                cell[rule]={k:r[k] for k in FIELDS}
                cell[rule]['months']=series
            if supp is not None:
                available=all(cell[rule]['months'] is not None and not cell[rule]['funding_gates']['missing_fill'] for rule in RULES)
                must(supp['available'] is available)
                if available:
                    for rule in RULES:
                        must(supp[rule]['months']==cell[rule]['months'] and supp[rule]['actual']==cell[rule]['net'])
                    must(supp['difference']['months']==[a-b for a,b in zip(cell['recovery']['months'],cell['continuation']['months'],strict=True)])
            for sym in ('JUP','PYTH','RAY'):
                ref=raw['passives'][base+'/'+sym+'USDT']
                cell['holds'][sym]={k:ref[k]for k in ('status','closing','net')}
            payload['cases'][base]=cell
    numerics(payload)
    return payload
def page(ledger,sensitivity):
    src=text('page.html')
    data=json.dumps(create(ledger,sensitivity),allow_nan=False,ensure_ascii=True,sort_keys=True,separators=(',',':'))
    must(all(c not in data for c in ('<','>','&','@@')))
    font=base64.b64encode(get(FONTDIR/'manrope.woff2',FONT)).decode('ascii')
    for key,body in [('STYLE',text('page.css')),('FONT',font),('DATA',data),('SCRIPT',text('page.js'))]:
        token='@@'+key+'@@'
        must(src.count(token)==1)
        src=src.replace(token,body)
    must('@@'not in src and len(src)<1200000)
    return src.encode('utf8')
def run(action,ledger,sensitivity,pin=None):
    must(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    doc=page(ledger,sensitivity)
    out=digest(doc)
    preview=D/('proof-'+out[:12])
    license=get(FONTDIR/ATTR,COPY)
    must(preview==preview.resolve() and OUT==OUT.resolve())
    if action=='stage':
        must(pin is None)
        preview.mkdir(exist_ok=True)
        write(preview/ATTR,license)
        write(preview/FILE,doc)
    else:
        must(action in ('publish','check')and pin==out and get(preview/FILE)==doc and get(preview/ATTR)==license)
        if action=='publish':
            OUT.mkdir(exist_ok=True)
            write(OUT/ATTR,license);write(OUT/FILE,doc)
        must(get(OUT/ATTR)==license and get(OUT/FILE)==doc)
    print(action,out,FILE)
if __name__=='__main__':run(*sys.argv[1:])
