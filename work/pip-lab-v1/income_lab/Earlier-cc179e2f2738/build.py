"""Build a local offline explanation. Compare all output bytes before release."""
import sys, hashlib, re, os, base64, html, json
from pathlib import Path
here=Path(__file__).resolve().parent
lab=here.parent
pub=lab.parents[1]/'outputs/Pip-Strategies'
font=lab/'combined_scan/rev2/scratch/dashboard/web'
files={}
def must(t,key):
    if not t:raise ValueError(key)
def h(b):
    return hashlib.sha256(b).hexdigest()
def read(p):
    must(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(lab),'input')
    b=p.read_bytes()
    files[p.relative_to(lab).as_posix()]=h(b)
    return b
def src(p):
    return read(here/p).decode().replace('\r\n','\n')
def b64(b):
    return base64.b64encode(b).decode('ascii')
def save(p,b):
    must(p.parent==here or p==pub/'Income.html','output')
    must(not p.is_symlink(),'link')
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    must(p.read_bytes()==b,'changed '+p.name)
def trials():
    folder=lab/'teams/scale_question'
    def source(name,expected):
        b=read(folder/name)
        must(h(b)==expected,name)
        return json.loads(b)
    a=source('Accounts.json','f6945afd4d8afbb888bc1185d42b277cb4a8dd29e5e44174c24efc61756bc2fa')
    m=source('Monthly.json','1bf6634e2c832e91fde248e1f1adc138be5a24d764b5ac5fd263780ad3c2b171')
    cases={}
    for p in ('validation','later'):
        for c in ('standard','lower','higher','free'):
            def case(rows,kind):
                return [v for v in rows if v['case']==kind and v['rate']==c and v['window']==p]
            x,=case(a,'scaled')
            low,=case(a,'idle')
            rows=sorted(case(m,'scaled'),key=lambda v:v['month'])
            must(x['start']==low['start']==40000000000 and x['principal']==3100000000 and low['principal']==620000,'stakes')
            must(x['n']==low['n']==124==sum(v['n'] for v in rows) and len(rows)==6,'count')
            must(x['first_block'] is low['first_block'] is None,'budget')
            must(x['net']==sum(v['net'] for v in rows)==x['budget_end']-x['start']==x['credits']-x['debits'],'net')
            must(x['no_sale_net']==x['net']-x['best_sale'] and x['no_month_net']==x['net']-max(v['net'] for v in rows),'without best')
            must(low['net']==low['budget_end']-low['start'] and x['above_fixed']==sum(v['net']>400000000 for v in rows),'gain')
            must(x['negative_months']==sum(v['net']<0 for v in rows),'loss')
            cases[p+'/'+c]={k:x[k]for k in ('net','negative_months','above_fixed','sol','no_sale_net','no_month_net')}
            cases[p+'/'+c].update(idle=low['net'],months=[v['net']for v in rows])
    return cases

def make(at):
    def link(d):
        return os.path.relpath(d,at).replace(os.sep,'/')+'/'
    p=link(lab)
    def ref(f,name):
        read(lab/f)
        return '<a href="'+p+f+'">'+name+' ↗</a>'
    source=src('page.src')
    js='\n\'use strict\';\nconst sampleRecords='+json.dumps(trials(),sort_keys=True,separators=(',',':'))+';\n'+'\n'.join(src(n+'.js') for n in ['arithmetic','views','input','trial'])
    read(here/'build.py')
    must('</script' not in js.lower(),'script')
    read_keys={'teams/adaptive_stability/README.md':'f0d7302fa6968f6e8790e3ee17c7c38d02a98e3ceca48c143de8d4b778b7ab1d',
        'teams/income_check/Release.json':'975c7b070a261e4ef9049df0cc83caf35a089627ad9f46cf75081d680d8541ce'}
    for fn,sig in read_keys.items():must(h(read(lab/fn))==sig,fn)
    notes='<p>In the later six months of one $8 simulation, 124 sales lost 64¢ at standard costs. At lower assumed charges they gained 21¢. Leave out one coin, TAO, and even that cheaper version lost 18¢. All six months lost money at standard costs. '+ref('teams/adaptive_stability/README.md','Monthly results')+'</p>'
    notes+='<p>These trades used 62¢ orders on archived prices. That was below the 5 USDT minimum in the December spot checks. We have no proof that Pip can earn a dependable monthly return, or that larger trades would get the same prices. '+ref('teams/price_room/README.md','Cost checks')+'</p>'
    research='For comparison, Morningstar’s December 2025 research estimated a 3.9% initial withdrawal for a diversified 30-year example. It assumed inflation-adjusted amounts and a 90% modeled chance of funds remaining. Principal could shrink. That study did not evaluate a trading bot. '+ref('teams/income_check/README.md','Source and limits')
    tags=dict(JS=js,CSS=src('style.css')+'\n'+src('trial.css'),HASH=b64(hashlib.sha256(js.encode()).digest()),PUB=link(pub),LAB=p,
        LICENSE=html.escape(read(font/'manrope-LICENSE.txt').decode()),FONT=b64(read(font/'manrope.woff2')),EVIDENCE=notes,RESEARCH=research)
    must(set(tags)==set(re.findall('@@([A-Z]+)@@',source)),'tags')
    out=re.sub('@@([A-Z]+)@@',lambda m:tags[m[1]],source)
    links=[]
    for href in re.findall('<a [^>]*?href="([^"]+)"',out):
        target=(at/href).resolve()
        must(target.is_file() and (target.is_relative_to(pub) or target.is_relative_to(lab)),href)
        if target.is_relative_to(lab):read(target)
        links.append(target)
    must(len(links)>=11 and not '@@' in out,'links')
    return out.encode(),links
if __name__=='__main__':
    must(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'runtime')
    task=sys.argv[1]
    must(task in ('stage','release','check'),'action')
    b,links=make(here)
    key=h(b)
    out=here/('Plan-'+key[:12]+'.html')
    receipt=here/('Inputs-'+key[:12]+'.json')
    record=(json.dumps({'stage':key,'inputs':files},sort_keys=True,indent=2)+'\n').encode()
    if task=='stage':
        save(out,b);save(receipt,record)
    else:
        must(sys.argv[2]==key and out.read_bytes()==b and receipt.read_bytes()==record,'stage')
        dest,targets=make(pub)
        clean=lambda b:re.sub(b'href="[^"]+"',b'href="checked"',b)
        must(clean(dest)==clean(b) and links==targets,'changed')
        out=pub/'Income.html'
        if task=='release':save(out,dest)
        must(out.read_bytes()==dest,'release')
        b=dest
    print(out.name,h(b),len(b),len(links))
