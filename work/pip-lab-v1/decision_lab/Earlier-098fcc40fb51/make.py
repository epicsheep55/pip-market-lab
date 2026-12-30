"""Static research view. All writes are create-only under this study or the approved offline output."""
import sys, os, base64, html, json, hashlib, re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from merge import *
from selection import selection

FONT='combined_scan/rev2/scratch/dashboard/web'
def fixed(p,b):
    require(p.resolve().is_relative_to(HERE) or p.parent==PUBLIC and p.name=='Decisions.html','wrong output')
    require(not p.is_symlink(),'unsafe output')
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    require(p.read_bytes()==b,'output differs '+p.name)
def b64(b):
    return base64.b64encode(b).decode('ascii')
def local(name):
    return data('decision_lab',name).decode('utf8').replace('\r\n','\n')
def block(vals):
    return json.dumps(vals,ensure_ascii=True,separators=(',',':'),sort_keys=True).replace('<','\\u003c')
def make(mode,where):
    require(mode in ('review','full','example') and where in (HERE,PUBLIC),'mode')
    final=mode=='full'
    pools=archived()
    vals={'long':longer(),'pool':pools,'conversions':conversions(pools),'rounds':None,'filters':selection()}
    if mode=='example':
        require(where==HERE,'test source confined')
        from example import sample
        vals['rounds']=sample()
    if final:
        from measured import six
        vals['rounds']=six()
    def prefix(p):
        return os.path.relpath(p,where).replace(os.sep,'/')+'/'
    pb=prefix(PUBLIC)
    def links(items):
        s=[]
        for name,ref in items:
            p=LAB/ref
            if not final and not p.is_file():
                continue
            require(p.is_file() and p.resolve().is_relative_to(LAB),'reference '+ref)
            digest=sha(p.read_bytes())
            require(SOURCES.get(ref,digest)==digest,'input changed')
            SOURCES[ref]=digest
            s.append('<a href="'+prefix(p.parent)+p.name+'">'+html.escape(name)+' ↗</a>')
        return ' '.join(s)
    refs={'POOLREFS':[('First six','teams/creative_pools/README.md'),('Later entries','teams/pools_later/README.md'),('Cost limits','teams/reverse_costs/README.md')],
           'LONGREFS':[('Three positions','three_places/README.md'),('Reentry','teams/creative_patience/README.md'),('Relative strength','teams/relative_cash/README.md')],
           'FILTERREFS':[('Common comparison','decision_lab/Selection.md'),('Turnover','teams/turnover_question/README.md'),('Stronger weeks','teams/week_reference/README.md'),('Last five','teams/five_memory/README.md'),('Hindsight','teams/skip_ceiling/README.md')],
           'SHORTREFS':[('Precommitted rules','next_six/Plan.md'),('Six windows','next_six/README.md'),('Independent replay','teams/next_six_verify/Review.md')],
           'REFS':[('Study question','decision_lab/Plan.md'),('Original Bee highs','teams/bee_peaks/README.md'),('Comparing the projects','agentic_review/README.md'),('Pool data and license','pump_sample/README.md'),('Original checks','teams/creative_pools/verify/Review.md'),('Conversion check','teams/reverse_costs/independent/README.md')]}
    tags={k:links(v) for k,v in refs.items()}
    js="\n'use strict';\nconst D="+block(vals)+";\n"+"\n".join(local(f+'.js')for f in ['pools','hold','rounds']+(['results'] if mode in ('full','example') else [])+['filters','nav'])
    require('</script' not in js.lower(),'injection')
    tags.update(CSS=local('style.css')+'\n'+local('range.css')+'\n'+local('filters.css'),JS=js,P=pb,FONT=b64(data(FONT,'manrope.woff2')),
        HASH=b64(hashlib.sha256(js.encode()).digest()),LICENSE=html.escape(data(FONT,'manrope-LICENSE.txt').decode()).replace('\r\n','\n'))
    source=local('page.src')
    require(set(re.findall('@@([A-Z]+)@@',source))==set(tags),'tags')
    out=re.sub('@@([A-Z]+)@@',lambda m:tags[m[1]],source)
    if mode=='example':
        out=out.replace('Pip · The $8 decision lab','Synthetic layout check').replace('Can $8 grow after costs?','Layout test · Example data').replace('28 Dec 2026 · Six 20-minute windows · UTC','Synthetic · No observed market prices')
    require('@@'not in out and len(out)<500_000,'template')
    for link in re.findall('<a href="([^"]+)"',out):
        if link.startswith('#'):continue
        p=(where/link.split('#')[0]).resolve()
        require(p.is_file() and (p.is_relative_to(PUBLIC) or p.is_relative_to(LAB) or p==ROOT/'outputs/Pip-Checks/Start.html'),link)
    return out.encode()

def main():
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'isolated Python 3.12')
    cmd=sys.argv[1]
    require(cmd in ('review','example','full','release','check'),'action')
    mode=cmd if cmd in ('review','example') else 'full'
    first=make(mode,HERE)
    short=sha(first)[:12]
    filename='Lab-'+short+'.html'
    receipt={'mode':mode,'page':sha(first),'inputs':dict(sorted(SOURCES.items())),
      'builder':{f:sha((HERE/f).read_bytes()) for f in ['make.py','readouts.py','merge.py','selection.py']+(['measured.py'] if mode=='full' else ['measured.py','example.py'] if mode=='example' else [])}}
    if cmd in ('review','full','example'):
        fixed(HERE/filename,first)
        fixed(HERE/('Inputs-'+short+'.json'),(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode())
        print(filename,sha(first),len(first))
        return
    require(sys.argv[2]==sha(first) and mode=='full','unreviewed')
    require((HERE/filename).read_bytes()==first and json.loads((HERE/('Inputs-'+short+'.json')).read_bytes())==receipt,'stage changed')
    pub=make(mode,PUBLIC)
    def norm(b):
        return re.sub(b'href="(?!#)[^"]+"',b'href="checked"',b)
    require(norm(first)==norm(pub),'only paths may change')
    hrefs=lambda b,p:[(p/x.decode().split('#')[0]).resolve()for x in re.findall(b'href="(?!#)([^"]+)"',b)]
    require(hrefs(first,HERE)==hrefs(pub,PUBLIC),'changed links')
    if cmd=='release':fixed(PUBLIC/'Decisions.html',pub)
    require((PUBLIC/'Decisions.html').read_bytes()==pub,'release mismatch')
    print(sha(pub),len(pub),len(SOURCES))
if __name__=='__main__':main()
